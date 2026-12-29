"""Build Microsoft Edge Neural TTS MP3 cache for KJ Desk (incremental).

Outputs normalized 24 kHz mono 32 kbps MP3 files keyed by 64-bit dual-FNV1a hash
plus a compact manifest.json so the frontend knows exactly which keys exist
without ever sending 404 requests.

Supports:
- us: single en-US-AvaMultilingualNeural; dialogue pairs Ava (F) + Andrew (M)
- gb: single en-GB-SoniaNeural; dialogue pairs Sonia (F) + Ryan (M)
- zh: zh-CN-XiaoxiaoNeural (cleaned concise Chinese meanings for blind listening)
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

VOICE_MAP = {
    "us": {
        "main": "en-US-AriaNeural",
        "main_fb": "en-US-JennyNeural",
        "pair": "en-US-GuyNeural",
        "pair_fb": "en-US-ChristopherNeural",
    },
    "gb": {
        "main": "en-GB-SoniaNeural",
        "main_fb": "en-GB-LibbyNeural",
        "pair": "en-GB-RyanNeural",
        "pair_fb": "en-GB-ThomasNeural",
    },
    "zh": {
        "main": "zh-CN-XiaoxiaoNeural",
        "main_fb": "zh-CN-XiaoyiNeural",
        "pair": "",
        "pair_fb": "",
    },
}

MIN_MP3_BYTES = 500
TEST_SENTENCES = [
    "I'll schedule a quick water break before we check the afternoon project.",
    "Let's grab coffee next week and catch up properly; it's been months.",
]

# ---------- Canonical text cleaning & hash (MUST stay 100% identical to JS) ----------

_RE_EN_PAREN_ZH = re.compile(r"[（(][^）)]*[\u4e00-\u9fa5][^）)]*[）)]")
_RE_ZH_CHARS = re.compile(r"[\u4e00-\u9fa5]+")
_RE_SPACES = re.compile(r"\s+")
_RE_ZH_PAREN = re.compile(r"[（(][^（）()]*[）)]")
_RE_ZH_BRACKET = re.compile(r"[【\[][^】\]]*[】\]]")
_RE_ZH_SYM = re.compile(r"[⚠️★☆✓✗→←•·|`~^*]+")


def clean_en_for_audio_key(raw: str) -> str:
    s = str(raw or "")
    s = _RE_EN_PAREN_ZH.sub(" ", s)
    s = _RE_ZH_CHARS.sub(" ", s)
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2018", "'").replace("\u2019", "'")
    s = _RE_SPACES.sub(" ", s).strip().lower()
    return s


def clean_zh_for_speech(raw: str) -> str:
    s = str(raw or "")
    for _ in range(2):
        s = _RE_ZH_PAREN.sub(" ", s)
        s = _RE_ZH_BRACKET.sub(" ", s)
    s = _RE_ZH_SYM.sub(" ", s)
    s = _RE_SPACES.sub(" ", s).strip()
    parts = re.split(r"[；;]", s)
    if parts and len(parts[0].strip()) >= 4:
        s = parts[0].strip()
    if len(s) > 38:
        head = s[:38]
        cut = -1
        for sep in ("，", "、", ","):
            pos = head.rfind(sep)
            if pos >= 6 and pos > cut:
                cut = pos
        s = (head[:cut] if cut >= 6 else head).strip()
    return s


def audio_hash64(s: str) -> str:
    h1 = 0x811C9DC5
    h2 = 0x050C5D1F
    for b in s.encode("utf-8"):
        h1 = ((h1 ^ b) * 0x01000193) & 0xFFFFFFFF
        h2 = ((h2 ^ ((b + 0x55) & 0xFF)) * 0x01000193) & 0xFFFFFFFF
    return f"{h1:08x}{h2:08x}"


def audio_cache_key(raw: str, lang: str) -> str:
    cleaned = clean_zh_for_speech(raw) if lang == "zh" else clean_en_for_audio_key(raw)
    return audio_hash64(cleaned) if cleaned else ""


# ---------- Spoken text preprocessing & dialogue turn splitting ----------

def _cap_like(match: re.Match, word: str) -> str:
    src = match.group(0)
    return word.capitalize() if src and src[0].isupper() else word


def normalize_en_for_tts(raw: str) -> str:
    t = str(raw or "")
    t = _RE_EN_PAREN_ZH.sub(" ", t)
    t = _RE_ZH_CHARS.sub(" ", t)
    t = t.replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("\u2018", "'").replace("\u2019", "'")
    t = re.sub(r"\r?\n+", ". ", t)
    for pat, repl in (
        (r"\bsmb\b", "somebody"),
        (r"\bsb\b", "somebody"),
        (r"\bsth\b", "something"),
        (r"\bsw\b", "somewhere"),
        (r"\bsp\b", "someplace"),
    ):
        t = re.sub(pat, lambda m, w=repl: _cap_like(m, w), t, flags=re.I)
    t = re.sub(r"\.{3,}|…", ", ", t)
    t = re.sub(r"\s*[—–]\s*", ", ", t)
    t = re.sub(r"\s*/\s*", ", or, ", t)
    t = re.sub(r"^[,.\s]+", "", t)
    t = _RE_SPACES.sub(" ", t).strip()
    return t


def split_dialogue_turns(raw: str) -> Optional[List[str]]:
    s = str(raw or "").strip()
    if not s or not (s.startswith("—") or s.startswith("–")):
        return None
    parts = [p.strip() for p in re.split(r"(?:^|\s+)[—–]\s*", s) if p.strip()]
    turns = []
    for p in parts:
        clean = normalize_en_for_tts(p)
        if clean and re.search(r"[A-Za-z]", clean):
            turns.append(clean)
    return turns if len(turns) >= 2 else None


# ---------- Source text collection ----------

def _add_en(en_map: Dict[str, str], raw: str) -> None:
    s = str(raw or "").strip()
    if not s or not re.search(r"[A-Za-z]", s):
        return
    k = audio_cache_key(s, "us")
    if not k:
        return
    prev = en_map.get(k)
    if prev is None:
        en_map[k] = s
    elif (s.startswith("—") or s.startswith("–")) and not (prev.startswith("—") or prev.startswith("–")):
        en_map[k] = s


def _add_zh(zh_map: Dict[str, str], raw: str) -> None:
    cleaned = clean_zh_for_speech(raw)
    if not cleaned:
        return
    k = audio_hash64(cleaned)
    if k not in zh_map:
        zh_map[k] = cleaned


def _extract_js_object(text: str, marker: str) -> Optional[dict]:
    idx = text.find(marker)
    if idx < 0:
        return None
    start = text.find("{", idx)
    if start < 0:
        return None
    depth = 0
    in_str = None
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ('"', "'"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start : i + 1])
                except Exception:
                    return None
    return None


def collect_texts(repo_root: pathlib.Path, index_override: Optional[pathlib.Path] = None) -> Tuple[Dict[str, str], Dict[str, str]]:
    en_map: Dict[str, str] = {}
    zh_map: Dict[str, str] = {}

    expr_path = repo_root / "expressions.json"
    if expr_path.exists():
        data = json.loads(expr_path.read_text(encoding="utf-8"))
        items = data.get("items", data) if isinstance(data, dict) else data
        for it in items or []:
            if not isinstance(it, dict):
                continue
            if it.get("en"):
                _add_en(en_map, it["en"])
            raw_ex = str(it.get("ex") or "")
            for ln in re.split(r"\r?\n+", raw_ex):
                _add_en(en_map, ln)
            if it.get("ex2"):
                _add_en(en_map, it["ex2"])
            if it.get("zh") or it.get("cn"):
                _add_zh(zh_map, it.get("zh") or it.get("cn"))

    ds_path = repo_root / "daily_sentences.json"
    if ds_path.exists():
        data = json.loads(ds_path.read_text(encoding="utf-8"))
        items = data.get("items", data) if isinstance(data, dict) else data
        for it in items or []:
            if isinstance(it, dict) and it.get("en"):
                _add_en(en_map, it["en"])

    idx_path = index_override if index_override else (repo_root / "web" / "index.html")
    if idx_path and idx_path.exists():
        html = idx_path.read_text(encoding="utf-8", errors="ignore")
        m_nat = re.search(r"const\s+NATIVE_DAILY_100\s*=\s*(\[.*?\]);", html, flags=re.S)
        if m_nat:
            try:
                nat_items = json.loads(m_nat.group(1))
                for it in nat_items:
                    if isinstance(it, dict) and it.get("en"):
                        _add_en(en_map, it["en"])
            except Exception as exc:
                print(f"[warn] failed to parse NATIVE_DAILY_100: {exc}", file=sys.stderr)

        for marker in ("const EP_CLOUD_CN =", "const EP_EX2_PATCH ="):
            obj = _extract_js_object(html, marker)
            if isinstance(obj, dict):
                for val in obj.values():
                    if not isinstance(val, dict):
                        continue
                    for f in ("ex", "ex2"):
                        if val.get(f):
                            _add_en(en_map, val[f])

    for s in TEST_SENTENCES:
        _add_en(en_map, s)

    return en_map, zh_map


# ---------- Synthesis with edge-tts + ffmpeg ----------

def _ffmpeg_normalize(in_path: pathlib.Path, out_path: pathlib.Path) -> None:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(in_path),
        "-ar", "24000", "-ac", "1", "-b:a", "32k",
        "-codec:a", "libmp3lame",
        str(out_path),
    ]
    subprocess.run(cmd, check=True)


def _ffmpeg_concat_dialogue(turn_paths: List[pathlib.Path], out_path: pathlib.Path) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    for p in turn_paths:
        cmd.extend(["-i", str(p)])
    n_turns = len(turn_paths)
    # Insert 320 ms silence between consecutive turns
    filters = []
    concat_inputs = []
    for i in range(n_turns):
        filters.append(f"[{i}:a]aformat=sample_rates=24000:channel_layouts=mono[a{i}]")
        concat_inputs.append(f"[a{i}]")
        if i < n_turns - 1:
            filters.append(f"anullsrc=r=24000:cl=mono:d=0.32[s{i}]")
            concat_inputs.append(f"[s{i}]")
    total_segs = len(concat_inputs)
    filters.append(f"{''.join(concat_inputs)}concat=n={total_segs}:v=0:a=1[outa]")
    cmd.extend([
        "-filter_complex", ";".join(filters),
        "-map", "[outa]",
        "-ar", "24000", "-ac", "1", "-b:a", "32k",
        "-codec:a", "libmp3lame",
        str(out_path),
    ])
    subprocess.run(cmd, check=True)


async def _edge_save(text: str, voice: str, dest: pathlib.Path) -> None:
    import edge_tts  # type: ignore

    comm = edge_tts.Communicate(text, voice)
    await asyncio.wait_for(comm.save(str(dest)), timeout=30)
    if not dest.exists() or dest.stat().st_size < 200:
        raise RuntimeError(f"edge-tts produced tiny/empty file for voice={voice}")


async def _synth_one(
    key: str,
    raw_text: str,
    lang: str,
    out_dir: pathlib.Path,
    tmp_dir: pathlib.Path,
    sem: asyncio.Semaphore,
    force: bool,
) -> str:
    final_path = out_dir / f"{key}.mp3"
    if not force and final_path.exists() and final_path.stat().st_size >= MIN_MP3_BYTES:
        return "skipped"

    vconf = VOICE_MAP[lang]
    turns = None if lang == "zh" else split_dialogue_turns(raw_text)
    single_text = raw_text if lang == "zh" else normalize_en_for_tts(raw_text)
    if not turns and not single_text:
        return "skipped"

    backoffs = (0.8, 2.5, 5.0)
    last_err: Optional[Exception] = None

    async with sem:
        for attempt in range(3):
            use_fb = attempt == 2
            main_v = vconf["main_fb"] if use_fb else vconf["main"]
            pair_v = vconf["pair_fb"] if use_fb else vconf["pair"]
            work_files: List[pathlib.Path] = []
            try:
                tmp_out = tmp_dir / f"{key}_out_{attempt}.mp3"
                work_files.append(tmp_out)
                if turns and pair_v:
                    turn_files: List[pathlib.Path] = []
                    for ti, ttxt in enumerate(turns):
                        v = main_v if ti % 2 == 0 else pair_v
                        tf = tmp_dir / f"{key}_t{ti}_{attempt}.mp3"
                        turn_files.append(tf)
                        work_files.append(tf)
                        await _edge_save(ttxt, v, tf)
                    await asyncio.to_thread(_ffmpeg_concat_dialogue, turn_files, tmp_out)
                else:
                    raw_mp3 = tmp_dir / f"{key}_raw_{attempt}.mp3"
                    work_files.append(raw_mp3)
                    await _edge_save(single_text, main_v, raw_mp3)
                    await asyncio.to_thread(_ffmpeg_normalize, raw_mp3, tmp_out)

                if not tmp_out.exists() or tmp_out.stat().st_size < MIN_MP3_BYTES:
                    raise RuntimeError("normalized mp3 too small")
                shutil.move(str(tmp_out), str(final_path))
                return "generated"
            except Exception as exc:
                last_err = exc
                if attempt < 2:
                    await asyncio.sleep(backoffs[attempt])
            finally:
                for wf in work_files:
                    try:
                        if wf.exists():
                            wf.unlink()
                    except OSError:
                        pass

    print(f"[fail] lang={lang} key={key} text={raw_text[:60]!r} err={last_err}", file=sys.stderr)
    return "failed"


def _write_manifest(out_dir: pathlib.Path, lang: str, valid_keys: set[str]) -> dict:
    removed = 0
    kept_keys: List[str] = []
    total_bytes = 0
    for fp in sorted(out_dir.glob("*.mp3")):
        k = fp.stem
        if k not in valid_keys or fp.stat().st_size < MIN_MP3_BYTES:
            try:
                fp.unlink()
                removed += 1
            except OSError:
                pass
            continue
        kept_keys.append(k)
        total_bytes += fp.stat().st_size

    vconf = VOICE_MAP[lang]
    manifest = {
        "v": 1,
        "lang": lang,
        "voice": vconf["main"],
        "pairVoice": vconf["pair"],
        "bitrate": "32k",
        "updatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(kept_keys),
        "totalMB": round(total_bytes / (1024 * 1024), 2),
        "keys": kept_keys,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, separators=(",", ":"), ensure_ascii=False),
        encoding="utf-8",
    )
    print(
        f"[manifest] lang={lang} count={len(kept_keys)} totalMB={manifest['totalMB']} removedOrphans={removed}"
    )
    return manifest


async def run_build(args: argparse.Namespace) -> int:
    repo_root = pathlib.Path(args.repo_root).resolve()
    out_dir = pathlib.Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    idx_override = pathlib.Path(args.index_html).resolve() if args.index_html else None

    en_map, zh_map = collect_texts(repo_root, idx_override)
    target_map = zh_map if args.lang == "zh" else en_map
    dialogue_cnt = sum(1 for v in target_map.values() if split_dialogue_turns(v)) if args.lang != "zh" else 0
    print(f"[collect] lang={args.lang} total={len(target_map)} dialogues={dialogue_cnt}")

    if args.dry_run:
        return 0

    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found on PATH")

    sem = asyncio.Semaphore(max(1, int(args.concurrency)))
    with tempfile.TemporaryDirectory(prefix=f"kj_tts_{args.lang}_") as td:
        tmp_dir = pathlib.Path(td)
        tasks = [
            _synth_one(k, v, args.lang, out_dir, tmp_dir, sem, args.force)
            for k, v in sorted(target_map.items())
        ]
        stats = {"generated": 0, "skipped": 0, "failed": 0}
        done = 0
        total = len(tasks)
        for coro in asyncio.as_completed(tasks):
            res = await coro
            stats[res] = stats.get(res, 0) + 1
            done += 1
            if done % 100 == 0 or done == total:
                print(
                    f"[progress] lang={args.lang} {done}/{total} "
                    f"gen={stats['generated']} skip={stats['skipped']} fail={stats['failed']}",
                    flush=True,
                )

    manifest = _write_manifest(out_dir, args.lang, set(target_map.keys()))
    if target_map and manifest["count"] < max(1, int(len(target_map) * 0.8)):
        print(
            f"[error] too few audio files generated: {manifest['count']} / {len(target_map)}",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Microsoft Edge Neural MP3 cache for KJ Desk")
    parser.add_argument("--lang", choices=["us", "gb", "zh"], required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--repo-root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    parser.add_argument("--index-html", default="")
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    return asyncio.run(run_build(args))


if __name__ == "__main__":
    raise SystemExit(main())
