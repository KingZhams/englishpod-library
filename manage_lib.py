import argparse
import csv
import datetime
import json
import os
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

LIB_DIR = Path(__file__).resolve().parent
JSON_PATH = LIB_DIR / "expressions.json"
JS_PATH = LIB_DIR / "expressions.js"
CSV_PATH = LIB_DIR / "expressions.csv"
DAILY_JSON_PATH = LIB_DIR / "daily_sentences.json"

PURGE_URLS = [
    "https://purge.jsdelivr.net/gh/KingZhams/englishpod-library@main/expressions.js",
    "https://purge.jsdelivr.net/gh/KingZhams/englishpod-library@main/expressions.json",
    "https://purge.jsdelivr.net/gh/KingZhams/englishpod-library@main/daily_sentences.json",
]

CATEGORIES = [
    {"id": "greet", "name": "寒暄请求"},
    {"id": "stance", "name": "观点立场"},
    {"id": "emotion", "name": "情绪喜恶"},
    {"id": "plan", "name": "计划决策"},
    {"id": "phrasal", "name": "高频动词短语"},
    {"id": "life", "name": "日常生活场景"},
    {"id": "work_health", "name": "职场与健康"},
]
CAT_NAME_MAP = {c["id"]: c["name"] for c in CATEGORIES}
CAT_ID_SET = set(CAT_NAME_MAP.keys())

REQUIRED_FIELDS = ("en", "zh", "ex", "zh_ex", "cat")


def load_lib():
    if not JSON_PATH.exists():
        raise FileNotFoundError(f"未找到主库文件：{JSON_PATH}")
    data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("expressions.json 格式无效：缺少 items 列表")
    if not isinstance(data.get("deleted"), list):
        data["deleted"] = []
    return data


def normalize_deleted(keys):
    seen = set()
    out = []
    for k in keys or []:
        nk = norm_en(k)
        if nk and nk not in seen:
            seen.add(nk)
            out.append(nk)
    return out


def load_daily():
    if not DAILY_JSON_PATH.exists():
        return {"updated": "", "count": 0, "items": []}
    data = json.loads(DAILY_JSON_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ValueError("daily_sentences.json 格式无效：缺少 items 列表")
    return data


def save_outputs(items, updated=None, deleted=None):
    if updated is None:
        updated = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    if deleted is None:
        deleted = load_lib().get("deleted", []) if JSON_PATH.exists() else []
    deleted = normalize_deleted(deleted)
    daily_data = load_daily()
    daily_items = daily_data.get("items", [])

    lib_obj = {
        "updated": updated,
        "count": len(items),
        "fields": list(REQUIRED_FIELDS),
        "categories": CATEGORIES,
        "dailyCount": len(daily_items),
        "deleted": deleted,
        "items": items,
        "daily": daily_items,
    }
    JSON_PATH.write_text(json.dumps(lib_obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    js_header = f"/* EnglishPod 表达库 · Antigravity 主库同步 {updated} · {len(items)} 表达 / {len(daily_items)} 每日一句 */\n"
    JS_PATH.write_text(
        js_header + "window.EP_LIBRARY = " + json.dumps(lib_obj, separators=(",", ":"), ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )

    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["分类", "英文表达", "中文意思", "例句", "例句中文翻译"])
        for it in items:
            cat_label = CAT_NAME_MAP.get(it.get("cat", ""), it.get("cat", ""))
            w.writerow([cat_label, it["en"], it["zh"], it["ex"], it["zh_ex"]])

    return lib_obj


def norm_en(s):
    return str(s or "").strip().lower()


def cmd_stats(_args):
    lib = load_lib()
    items = lib["items"]
    daily = load_daily().get("items", [])
    print(f"总条数：{len(items)}（每日一句：{len(daily)} 句）")
    print(f"更新时间：{lib.get('updated', '未知')}")
    counts = Counter(it.get("cat", "") for it in items)
    print("分类统计：")
    for c in CATEGORIES:
        print(f"  - {c['name']} ({c['id']}): {counts.get(c['id'], 0)} 条")
    unknown = sum(v for k, v in counts.items() if k not in CAT_ID_SET)
    if unknown:
        print(f"  - [异常未归类]: {unknown} 条")
    print("最近 5 条：")
    start_idx = max(0, len(items) - 5)
    for idx, it in enumerate(items[start_idx:], start_idx + 1):
        cat_label = CAT_NAME_MAP.get(it.get("cat", ""), "未分类")
        print(f"  [{idx}] [{cat_label}] {it['en']} — {it['zh']}")


def cmd_daily_stats(_args):
    daily_data = load_daily()
    items = daily_data["items"]
    print(f"每日一句总条数：{len(items)}")
    print(f"更新时间：{daily_data.get('updated', '未知')}")
    counts = Counter(str(it.get("scene", "未分组")).strip() or "未分组" for it in items)
    print("场景分布：")
    for sc, n in counts.most_common():
        print(f"  - {sc}: {n} 句")
    print("最近 3 句：")
    start_idx = max(0, len(items) - 3)
    for idx, it in enumerate(items[start_idx:], start_idx + 1):
        print(f"  [{idx}] [{it.get('scene','')}] {it['en'][:85]}...")


def validate_daily_entry(raw):
    if not isinstance(raw, dict):
        raise ValueError("每日一句条目必须是 JSON 对象")
    en = str(raw.get("en", "")).strip()
    cn = str(raw.get("cn", "")).strip()
    scene = str(raw.get("scene", "")).strip()
    uses = [str(u).strip() for u in (raw.get("uses") or []) if str(u).strip()]
    if not en or not cn or not scene:
        raise ValueError(f"每日一句必填字段 en / cn / scene 不能为空（en={en!r}）")
    if not uses:
        raise ValueError(f"每日一句 uses 不能为空（en={en!r}）")
    en_l = en.lower()
    for u in uses:
        if u.lower() not in en_l:
            raise ValueError(f"每日一句 uses 中的 {u!r} 未逐字出现在英文句中：{en!r}")
    return {"en": en, "cn": cn, "uses": uses, "scene": scene}


def cmd_daily_add(args):
    p = Path(args.json_file)
    if not p.exists():
        print(f"文件不存在：{p}", file=sys.stderr)
        sys.exit(1)
    loaded = json.loads(p.read_text(encoding="utf-8-sig"))
    entries = [loaded] if isinstance(loaded, dict) else (loaded if isinstance(loaded, list) else None)
    if entries is None:
        print("JSON 文件根元素必须是对象或数组", file=sys.stderr)
        sys.exit(1)

    validated = [validate_daily_entry(x) for x in entries]
    daily_data = load_daily()
    items = list(daily_data["items"])
    index_by_key = {norm_en(it["en"]): i for i, it in enumerate(items)}

    added, updated_list, skipped = [], [], []
    for entry in validated:
        key = norm_en(entry["en"])
        if key in index_by_key:
            pos = index_by_key[key]
            if args.update:
                items[pos] = entry
                updated_list.append(entry["en"][:40])
            else:
                skipped.append(entry["en"][:40])
        else:
            index_by_key[key] = len(items)
            items.append(entry)
            added.append(entry["en"][:40])

    if not added and not updated_list:
        print(f"每日一句无新增或更新（跳过重复 {len(skipped)} 句），当前共 {len(items)} 句。")
        return

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    DAILY_JSON_PATH.write_text(
        json.dumps({"updated": now_str, "count": len(items), "items": items}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    lib = load_lib()
    save_outputs(lib["items"], updated=now_str)
    print(f"每日一句写入完成：新增 {len(added)} 句，更新 {len(updated_list)} 句，跳过 {len(skipped)} 句；共 {len(items)} 句。")

    if args.push:
        summary = f"daily: +{len(added)} ~{len(updated_list)} ({len(items)} daily sentences)"
        cmd_push(argparse.Namespace(message=args.message or summary))


def cmd_search(args):
    lib = load_lib()
    q = args.query.strip().lower()
    if not q:
        print("请提供非空搜索词")
        sys.exit(1)
    hits = []
    for idx, it in enumerate(lib["items"], 1):
        cat_label = CAT_NAME_MAP.get(it.get("cat", ""), "")
        hay = "\n".join([str(it.get(k, "")) for k in ("en", "zh", "ex", "zh_ex", "cat")] + [cat_label]).lower()
        if q in hay:
            hits.append((idx, it))
    print(f"匹配到 {len(hits)} 条（关键词：{args.query}）：")
    for idx, it in hits:
        cat_label = CAT_NAME_MAP.get(it.get("cat", ""), "未分类")
        print(f"  [{idx}] [{cat_label}] {it['en']}\n      释义：{it['zh']}")


def validate_entry(raw, allow_empty_zh_ex=False):
    if not isinstance(raw, dict):
        raise ValueError("条目必须是 JSON 对象")
    cleaned = {}
    for k in REQUIRED_FIELDS:
        val = str(raw.get(k, "")).strip()
        if not val and not (allow_empty_zh_ex and k == "zh_ex"):
            raise ValueError(f"字段 '{k}' 不能为空（en={raw.get('en', '')!r}）")
        cleaned[k] = val
    if cleaned["cat"] not in CAT_ID_SET:
        raise ValueError(
            f"字段 'cat' 值 {cleaned['cat']!r} 无效，可选值：{sorted(CAT_ID_SET)}"
        )
    return cleaned


def cmd_add(args):
    entries = []
    if args.json_file:
        p = Path(args.json_file)
        if not p.exists():
            print(f"文件不存在：{p}", file=sys.stderr)
            sys.exit(1)
        loaded = json.loads(p.read_text(encoding="utf-8-sig"))
        if isinstance(loaded, dict):
            entries = [loaded]
        elif isinstance(loaded, list):
            entries = loaded
        else:
            print("JSON 文件根元素必须是对象或数组", file=sys.stderr)
            sys.exit(1)
    else:
        if not all([args.en, args.zh, args.ex, args.zh_ex, args.cat]):
            print("未传 --json-file 时，必须同时提供 --en --zh --ex --zh-ex --cat", file=sys.stderr)
            sys.exit(1)
        entries = [
            {
                "en": args.en,
                "zh": args.zh,
                "ex": args.ex,
                "zh_ex": args.zh_ex,
                "cat": args.cat,
            }
        ]

    validated = [validate_entry(x) for x in entries]

    lib = load_lib()
    items = list(lib["items"])
    deleted = normalize_deleted(lib.get("deleted", []))
    index_by_key = {norm_en(it["en"]): i for i, it in enumerate(items)}

    added = []
    updated_list = []
    skipped = []
    re_added_keys = set()

    for entry in validated:
        key = norm_en(entry["en"])
        re_added_keys.add(key)
        if key in index_by_key:
            pos = index_by_key[key]
            if args.update:
                items[pos] = entry
                updated_list.append(entry["en"])
            else:
                skipped.append(entry["en"])
        else:
            index_by_key[key] = len(items)
            items.append(entry)
            added.append(entry["en"])

    deleted_after = [k for k in deleted if k not in re_added_keys]
    if not added and not updated_list and deleted_after == deleted:
        print(f"无新增或更新（已跳过重复 {len(skipped)} 条：{', '.join(skipped)}），当前共 {len(items)} 条。")
        return

    lib_obj = save_outputs(items, deleted=deleted_after)
    print(
        f"写入完成：新增 {len(added)} 条，更新 {len(updated_list)} 条，跳过重复 {len(skipped)} 条；"
        f"当前总计 {lib_obj['count']} 条（更新时间：{lib_obj['updated']}）。"
    )
    if added:
        print("新增条目：" + " | ".join(added))
    if updated_list:
        print("更新条目：" + " | ".join(updated_list))
    if skipped:
        print("跳过重复：" + " | ".join(skipped))

    if args.push:
        summary = f"add: +{len(added)} ~{len(updated_list)} ({lib_obj['count']} total)"
        push_args = argparse.Namespace(message=args.message or summary)
        cmd_push(push_args)


def remove_by_keys(target_keys):
    """从主库中移除指定表达（大小写无关），同步记入 deleted 清单以屏蔽云端回流。"""
    lib = load_lib()
    items = list(lib["items"])
    deleted = normalize_deleted(lib.get("deleted", []))
    del_targets = set(normalize_deleted(target_keys))
    if not del_targets:
        return [], items, deleted

    kept = []
    removed = []
    for it in items:
        if norm_en(it.get("en", "")) in del_targets:
            removed.append(it["en"])
        else:
            kept.append(it)

    merged_deleted = normalize_deleted(deleted + list(del_targets))
    return removed, kept, merged_deleted


def cmd_remove(args):
    targets = list(args.en or [])
    if args.json_file:
        p = Path(args.json_file)
        if not p.exists():
            print(f"文件不存在：{p}", file=sys.stderr)
            sys.exit(1)
        loaded = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(loaded, list):
            print("删除 JSON 文件根元素必须是字符串数组", file=sys.stderr)
            sys.exit(1)
        targets.extend(str(x) for x in loaded)

    if not targets:
        print("请至少提供一个 --en 或 --json-file", file=sys.stderr)
        sys.exit(1)

    lib = load_lib()
    prev_deleted = normalize_deleted(lib.get("deleted", []))
    removed, kept, merged_deleted = remove_by_keys(targets)
    if not removed and merged_deleted == prev_deleted:
        print(f"未在主库中找到待删除表达，当前共 {len(kept)} 条。")
        return

    lib_obj = save_outputs(kept, deleted=merged_deleted)
    print(f"删除同步完成：从主库移除 {len(removed)} 条（{' | '.join(removed) if removed else '无命中条目，已更新屏蔽清单'}），当前共 {lib_obj['count']} 条。")
    if args.push:
        summary = f"remove: -{len(removed)} ({lib_obj['count']} total)"
        cmd_push(argparse.Namespace(message=args.message or summary))


def get_github_token_from_git():
    proc = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
    )
    for line in proc.stdout.splitlines():
        if line.startswith("password="):
            return line.split("=", 1)[1].strip()
    return ""


def fetch_gist_deleted_exprs(token):
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Antigravity-EP-Sync/1.0",
    }
    req = urllib.request.Request("https://api.github.com/gists?per_page=100", headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        gists = json.loads(resp.read().decode("utf-8"))
    target = None
    for g in gists:
        files = g.get("files") or {}
        desc = str(g.get("description") or "")
        if "[WuhouDeskJournalSync]" in desc or "wuhou-sync-state.json" in files:
            target = g
            break
    if not target:
        raise RuntimeError("未在当前 GitHub 账号下找到工作台同步 Gist（[WuhouDeskJournalSync]）")

    req2 = urllib.request.Request(f"https://api.github.com/gists/{target['id']}", headers=headers)
    with urllib.request.urlopen(req2, timeout=20) as resp2:
        detail = json.loads(resp2.read().decode("utf-8"))
    fobj = (detail.get("files") or {}).get("wuhou-sync-state.json")
    if not fobj:
        raise RuntimeError("同步 Gist 中缺少 wuhou-sync-state.json")
    pack = json.loads(fobj.get("content") or "{}")
    st = pack.get("state") or {}
    return normalize_deleted(st.get("deletedExprs", [])), detail.get("updated_at", "")


def cmd_sync_gist(args):
    token = get_github_token_from_git()
    if not token:
        print("未能从 git credential 获取 GitHub Token", file=sys.stderr)
        sys.exit(1)
    gist_deleted, updated_at = fetch_gist_deleted_exprs(token)
    lib = load_lib()
    prev_deleted = normalize_deleted(lib.get("deleted", []))
    removed, kept, merged_deleted = remove_by_keys(gist_deleted)
    print(f"Gist 删除清单（最新存档 {updated_at}）：共 {len(gist_deleted)} 条 -> {gist_deleted}")
    if not removed and merged_deleted == prev_deleted:
        print(f"主库已与 Gist 删除清单完全一致，无需变更（当前共 {len(kept)} 条）。")
        return

    lib_obj = save_outputs(kept, deleted=merged_deleted)
    print(f"已同步移除 {len(removed)} 条：{' | '.join(removed) if removed else '无主库残留'}；当前共 {lib_obj['count']} 条。")
    if args.push:
        summary = f"sync-deleted: -{len(removed)} ({lib_obj['count']} total)"
        cmd_push(argparse.Namespace(message=args.message or summary))


def cmd_build(_args):
    lib = load_lib()
    items = [validate_entry(it, allow_empty_zh_ex=True) for it in lib["items"]]
    lib_obj = save_outputs(items, deleted=lib.get("deleted", []))
    print(f"已重建 expressions.json / expressions.js / expressions.csv：共 {lib_obj['count']} 表达 / {lib_obj['dailyCount']} 每日一句（{lib_obj['updated']}）")


def run_git(cmd, env=None, timeout=30):
    proc = subprocess.run(
        ["git", *cmd],
        cwd=str(LIB_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    return proc


def purge_cdn():
    delays = (3, 6)
    for url in PURGE_URLS:
        last_err = None
        for attempt in range(1, 4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Antigravity-EP-Sync/1.0"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    body = resp.read().decode("utf-8", errors="replace").strip()
                    print(f"CDN 刷新 [{resp.status}] (第 {attempt} 次) {url} -> {body[:160]}")
                    last_err = None
                    break
            except Exception as e:
                last_err = e
                if attempt <= len(delays):
                    time.sleep(delays[attempt - 1])
        if last_err is not None:
            print(f"CDN 刷新失败（已重试 3 次）{url} -> {last_err}", file=sys.stderr)


def cmd_push(args):
    add_proc = run_git(["add", "expressions.json", "expressions.js", "expressions.csv", "daily_sentences.json", "index.html", "manage_lib.py", "README.md"])
    if add_proc.returncode != 0:
        print(f"git add 失败：{add_proc.stderr.strip()}", file=sys.stderr)
        sys.exit(add_proc.returncode)

    diff_proc = run_git(["diff", "--cached", "--quiet"])
    if diff_proc.returncode == 0:
        print("工作区已无待提交变更，尝试同步到远端并刷新 CDN…")
    else:
        msg = args.message or f"update: sync expressions ({datetime.datetime.now().strftime('%Y-%m-%d %H:%M')})"
        commit_proc = run_git(["commit", "-m", msg])
        if commit_proc.returncode != 0:
            print(f"git commit 失败：{commit_proc.stderr.strip() or commit_proc.stdout.strip()}", file=sys.stderr)
            sys.exit(commit_proc.returncode)
        print(f"已提交到本地仓库：{msg}")

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"

    delays = (3, 6)
    last_err = ""
    last_code = 1
    pushed = False
    for attempt in range(1, 4):
        try:
            push_proc = run_git(["push", "origin", "main"], env=env, timeout=30)
            if push_proc.returncode == 0:
                pushed = True
                break
            last_code = push_proc.returncode
            last_err = (push_proc.stderr or push_proc.stdout).strip()
        except subprocess.TimeoutExpired:
            last_code = 1
            last_err = "git push 单次超时（30s）"

        if attempt <= len(delays):
            wait_s = delays[attempt - 1]
            print(f"第 {attempt} 次推送未成功（{last_err[:120]}），{wait_s} 秒后自动重试…", file=sys.stderr)
            time.sleep(wait_s)

    if not pushed:
        print(f"git push 失败（已重试 3 次）：{last_err}", file=sys.stderr)
        sys.exit(last_code)

    print("GitHub 推送成功：origin/main 已更新。")
    purge_cdn()


def main():
    parser = argparse.ArgumentParser(description="EnglishPod 表达库本地主库与云端同步工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_stats = sub.add_parser("stats", help="查看统计与最新条目")
    p_stats.set_defaults(func=cmd_stats)

    p_dstats = sub.add_parser("daily-stats", help="查看每日一句数量与场景分布")
    p_dstats.set_defaults(func=cmd_daily_stats)

    p_dadd = sub.add_parser("daily-add", help="新增或更新每日一句")
    p_dadd.add_argument("--json-file", required=True, help="JSON 文件路径（对象或对象数组）")
    p_dadd.add_argument("--update", action="store_true", help="若英文句已存在则覆盖更新")
    p_dadd.add_argument("--push", action="store_true", help="写入后自动 commit + push + 刷新 CDN")
    p_dadd.add_argument("--message", "-m", help="自定义 commit message")
    p_dadd.set_defaults(func=cmd_daily_add)

    p_search = sub.add_parser("search", help="搜索与查重")
    p_search.add_argument("query", help="搜索关键词")
    p_search.set_defaults(func=cmd_search)

    p_add = sub.add_parser("add", help="新增或更新表达")
    p_add.add_argument("--json-file", help="JSON 文件路径（对象或对象数组）")
    p_add.add_argument("--en", help="英文表达")
    p_add.add_argument("--zh", help="中文释义")
    p_add.add_argument("--ex", help="英文例句（两条以换行分隔）")
    p_add.add_argument("--zh-ex", dest="zh_ex", help="例句中文翻译（两条以换行分隔）")
    p_add.add_argument("--cat", choices=sorted(CAT_ID_SET), help="功能分类 ID")
    p_add.add_argument("--update", action="store_true", help="若英文已存在则覆盖更新")
    p_add.add_argument("--push", action="store_true", help="写入后自动 commit + push + 刷新 CDN")
    p_add.add_argument("--message", "-m", help="自定义 commit message")
    p_add.set_defaults(func=cmd_add)

    p_remove = sub.add_parser("remove", help="从主库删除指定表达并记录屏蔽清单")
    p_remove.add_argument("--en", action="append", help="待删除的英文表达（可多次传入）")
    p_remove.add_argument("--json-file", help="包含待删除英文表达数组的 JSON 文件")
    p_remove.add_argument("--push", action="store_true", help="删除后自动 commit + push + 刷新 CDN")
    p_remove.add_argument("--message", "-m", help="自定义 commit message")
    p_remove.set_defaults(func=cmd_remove)

    p_sync_gist = sub.add_parser("sync-gist", help="读取工作台 Gist 中的 deletedExprs 并同步从主库移除")
    p_sync_gist.add_argument("--push", action="store_true", help="同步后自动 commit + push + 刷新 CDN")
    p_sync_gist.add_argument("--message", "-m", help="自定义 commit message")
    p_sync_gist.set_defaults(func=cmd_sync_gist)

    p_build = sub.add_parser("build", help="从 expressions.json 重建 expressions.js 与 expressions.csv")
    p_build.set_defaults(func=cmd_build)

    p_push = sub.add_parser("push", help="提交并推送到 GitHub，同时刷新 jsDelivr CDN")
    p_push.add_argument("--message", "-m", help="自定义 commit message")
    p_push.set_defaults(func=cmd_push)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
