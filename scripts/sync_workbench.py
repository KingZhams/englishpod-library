"""工作台与表达库云端自动同步脚本。

供 GitHub Actions 在检测到表达库、inbox 投递包或工作台前端文件变更时自动运行：
1. inbox 合并与数据同步：自动读取 inbox/*.json 新增表达或每日一句，查重并合并入主库，
   清理已处理投递文件，并调用 manage_lib.py 重建 expressions.js 与 expressions.csv；
2. 前端同步：把 web/custom.css 与 web/custom.js 内联注入 web/index.html，同步生成
   web/app.bundle.txt 与 Android 内置资产，并更新 web/app-meta.json 与 web/sw.js。
"""

import argparse
import datetime
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

import manage_lib  # noqa: E402

INBOX_DIR = ROOT_DIR / "inbox"
WEB_INDEX_PATH = ROOT_DIR / "web" / "index.html"
WEB_CUSTOM_CSS_PATH = ROOT_DIR / "web" / "custom.css"
WEB_CUSTOM_JS_PATH = ROOT_DIR / "web" / "custom.js"
WEB_BUNDLE_PATH = ROOT_DIR / "web" / "app.bundle.txt"
WEB_META_PATH = ROOT_DIR / "web" / "app-meta.json"
WEB_SW_PATH = ROOT_DIR / "web" / "sw.js"
ANDROID_INDEX_PATH = ROOT_DIR / "android-app" / "app" / "src" / "main" / "assets" / "index.html"

VERSION_RE = re.compile(r"(const\s+WEB_APP_VERSION\s*=\s*['\"])([^'\"]+)(['\"]\s*;)")
BUILD_RE = re.compile(r"(const\s+WEB_APP_BUILD\s*=\s*)(\d+)(\s*;)")
SW_CACHE_RE = re.compile(r"(const\s+CACHE_NAME\s*=\s*['\"])([^'\"]+)(['\"]\s*;)")
CUSTOM_CSS_BLOCK_RE = re.compile(r"<!-- CUSTOM_CSS_START -->.*?<!-- CUSTOM_CSS_END -->", re.DOTALL)
CUSTOM_JS_BLOCK_RE = re.compile(r"<!-- CUSTOM_JS_START -->.*?<!-- CUSTOM_JS_END -->", re.DOTALL)


def now_cn_str():
    """返回北京时间（UTC+8）格式化时间字符串。"""
    tz_cn = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(tz_cn).strftime("%Y-%m-%d %H:%M")


def now_utc_iso():
    """返回 ISO-8601 UTC 时间戳字符串。"""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def bump_semver_patch(version_str):
    """递增三段式语义版本号的末位补丁号；非标准格式则回退加 .1 后缀。"""
    parts = str(version_str or "").strip().split(".")
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f"{parts[0]}.{parts[1]}.{int(parts[2]) + 1}"
    return f"{version_str}.1" if version_str else "1.0.1"


def git_blob_sha(path):
    """计算文件对应的 Git blob SHA-1。"""
    proc = subprocess.run(
        ["git", "hash-object", str(path)],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def validate_workbench_html(html_text):
    """校验工作台 HTML 基本完整性，防止截断或损坏的提交覆盖线上包。"""
    raw_bytes = html_text.encode("utf-8")
    if len(raw_bytes) < 300_000:
        raise ValueError(f"web/index.html 体积异常（{len(raw_bytes)} 字节），已中止同步")
    head = html_text[:4096]
    if "<!doctype html>" not in head.lower():
        raise ValueError("web/index.html 缺少 <!DOCTYPE html> 声明，已中止同步")
    if not any(tag in html_text for tag in ("KJ Desk", "Folio Desk", "午后书桌")):
        raise ValueError("web/index.html 缺少工作台品牌标识，已中止同步")


def _parse_inbox_payload(raw_data):
    """把 inbox JSON 解析为 (kind_hint, update_flag, records)。"""
    if isinstance(raw_data, list):
        return None, False, raw_data
    if isinstance(raw_data, dict):
        if isinstance(raw_data.get("items"), list):
            return raw_data.get("type"), bool(raw_data.get("update")), raw_data["items"]
        return raw_data.get("type"), bool(raw_data.get("update")), [raw_data]
    raise ValueError("inbox JSON 必须是对象或对象数组")


def _is_daily_record(item, kind_hint):
    """判断一条 inbox 记录属于每日一句还是表达词条。"""
    if kind_hint == "daily":
        return True
    if kind_hint == "expressions":
        return False
    return isinstance(item, dict) and ("cn" in item or "scene" in item or "uses" in item)


def process_inbox():
    """读取并合并 inbox/*.json 到主库，处理完成后删除已合并的投递文件。"""
    if not INBOX_DIR.exists():
        return 0, 0

    inbox_files = sorted(p for p in INBOX_DIR.rglob("*.json") if p.is_file())
    if not inbox_files:
        return 0, 0

    lib = manage_lib.load_lib()
    expr_items = list(lib["items"])
    expr_index = {manage_lib.norm_en(it.get("en")): idx for idx, it in enumerate(expr_items)}
    deleted_set = set(manage_lib.normalize_deleted(lib.get("deleted", [])))

    daily_data = manage_lib.load_daily()
    daily_items = list(daily_data.get("items", []))
    daily_index = {manage_lib.norm_en(it.get("en")): idx for idx, it in enumerate(daily_items)}

    added_expr = 0
    added_daily = 0
    processed_files = []

    for fpath in inbox_files:
        raw_data = json.loads(fpath.read_text(encoding="utf-8"))
        kind_hint, allow_update, records = _parse_inbox_payload(raw_data)
        for rec in records:
            if _is_daily_record(rec, kind_hint):
                entry = manage_lib.validate_daily_entry(rec)
                key = manage_lib.norm_en(entry["en"])
                if key in daily_index:
                    if allow_update:
                        daily_items[daily_index[key]] = entry
                        added_daily += 1
                else:
                    daily_index[key] = len(daily_items)
                    daily_items.append(entry)
                    added_daily += 1
            else:
                entry = manage_lib.validate_entry(rec, allow_empty_zh_ex=True)
                key = manage_lib.norm_en(entry["en"])
                deleted_set.discard(key)
                if key in expr_index:
                    if allow_update:
                        expr_items[expr_index[key]] = entry
                        added_expr += 1
                else:
                    expr_index[key] = len(expr_items)
                    expr_items.append(entry)
                    added_expr += 1
        processed_files.append(fpath)

    if added_daily > 0:
        updated_daily = {
            "updated": now_cn_str(),
            "count": len(daily_items),
            "items": daily_items,
        }
        manage_lib.DAILY_JSON_PATH.write_text(
            json.dumps(updated_daily, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if added_expr > 0 or added_daily > 0:
        manage_lib.save_outputs(expr_items, updated=now_cn_str(), deleted=sorted(deleted_set))

    for fpath in processed_files:
        fpath.unlink()

    print(f"已处理 inbox 投递 {len(processed_files)} 个文件：新增/更新表达 {added_expr} 条、每日一句 {added_daily} 条。")
    return added_expr, added_daily


def sync_data():
    """处理 inbox 增量投递并重建 expressions.json / expressions.js / expressions.csv。"""
    process_inbox()
    daily_data = manage_lib.load_daily()
    daily_items = [manage_lib.validate_daily_entry(it) for it in daily_data.get("items", [])]
    if daily_items != daily_data.get("items", []) or daily_data.get("count") != len(daily_items):
        updated_daily = {
            "updated": now_cn_str(),
            "count": len(daily_items),
            "items": daily_items,
        }
        manage_lib.DAILY_JSON_PATH.write_text(
            json.dumps(updated_daily, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    manage_lib.cmd_build(argparse.Namespace())
    return True


def _strip_comment_only_banner(text):
    """若内容仅剩空白则视为空，否则保留原始文本。"""
    return text.strip()


def inject_custom_assets(html_text):
    """把 web/custom.css 与 web/custom.js 内联注入 web/index.html 的标记区域。"""
    css_code = ""
    if WEB_CUSTOM_CSS_PATH.exists():
        css_code = _strip_comment_only_banner(
            WEB_CUSTOM_CSS_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
        ).replace("</style", "<\\/style")

    js_code = ""
    if WEB_CUSTOM_JS_PATH.exists():
        js_code = _strip_comment_only_banner(
            WEB_CUSTOM_JS_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
        ).replace("</script", "<\\/script")

    css_block = f"<!-- CUSTOM_CSS_START --><style id=\"kj-custom-css\">{css_code}</style><!-- CUSTOM_CSS_END -->"
    js_block = f"<!-- CUSTOM_JS_START --><script id=\"kj-custom-js\">{js_code}</script><!-- CUSTOM_JS_END -->"

    if CUSTOM_CSS_BLOCK_RE.search(html_text):
        html_text = CUSTOM_CSS_BLOCK_RE.sub(lambda _: css_block, html_text, count=1)
    elif "</head>" in html_text:
        html_text = html_text.replace("</head>", css_block + "</head>", 1)

    if CUSTOM_JS_BLOCK_RE.search(html_text):
        html_text = CUSTOM_JS_BLOCK_RE.sub(lambda _: js_block, html_text, count=1)
    else:
        pos = html_text.rfind("</body>")
        if pos != -1:
            html_text = html_text[:pos] + js_block + html_text[pos:]

    return html_text


def sync_web(notes=None):
    """注入 custom.css/js 并同步 web/index.html 到 OTA bundle、Android 资产、app-meta.json 与 sw.js。"""
    if not WEB_INDEX_PATH.exists():
        raise FileNotFoundError(f"未找到前端入口文件：{WEB_INDEX_PATH}")

    html_text = WEB_INDEX_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    html_text = inject_custom_assets(html_text)
    validate_workbench_html(html_text)

    meta = {}
    if WEB_META_PATH.exists():
        meta = json.loads(WEB_META_PATH.read_text(encoding="utf-8"))

    meta_build = int(meta.get("build") or 0)
    meta_sha = str(meta.get("sha256") or "").strip().lower()
    meta_ver = str(meta.get("version") or "1.7.2").strip()

    ver_match = VERSION_RE.search(html_text)
    build_match = BUILD_RE.search(html_text)
    html_ver = ver_match.group(2) if ver_match else meta_ver
    html_build = int(build_match.group(2)) if build_match else meta_build

    bundle_bytes = WEB_BUNDLE_PATH.read_bytes() if WEB_BUNDLE_PATH.exists() else b""
    current_bytes = html_text.encode("utf-8")
    current_sha = hashlib.sha256(current_bytes).hexdigest()

    if current_bytes == bundle_bytes and current_sha == meta_sha and html_build == meta_build:
        print(f"工作台前端已是最新同步状态（v{meta_ver} build {meta_build}），跳过。")
        return False

    if html_build > meta_build:
        target_build = html_build
        target_ver = html_ver
    else:
        target_build = max(meta_build, html_build) + 1
        target_ver = bump_semver_patch(meta_ver if html_ver == meta_ver else html_ver)
        if ver_match:
            html_text = VERSION_RE.sub(rf"\g<1>{target_ver}\g<3>", html_text, count=1)
        if build_match:
            html_text = BUILD_RE.sub(rf"\g<1>{target_build}\g<3>", html_text, count=1)

    final_bytes = html_text.encode("utf-8")
    WEB_INDEX_PATH.write_bytes(final_bytes)
    WEB_BUNDLE_PATH.write_bytes(final_bytes)
    if ANDROID_INDEX_PATH.parent.exists():
        ANDROID_INDEX_PATH.write_bytes(final_bytes)

    final_sha = hashlib.sha256(final_bytes).hexdigest()
    final_blob_sha = git_blob_sha(WEB_BUNDLE_PATH)
    clean_notes = (notes or "").strip()
    if not clean_notes or clean_notes.startswith("chore(sync):"):
        clean_notes = f"v{target_ver}：云端自动同步工作台更新"

    new_meta = {
        "version": target_ver,
        "build": target_build,
        "file": "web/app.bundle.txt",
        "sha256": final_sha,
        "blobSha": final_blob_sha,
        "size": len(final_bytes),
        "notes": clean_notes,
        "updatedAt": now_utc_iso(),
    }
    WEB_META_PATH.write_text(
        json.dumps(new_meta, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if WEB_SW_PATH.exists():
        sw_text = WEB_SW_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
        new_sw_text = SW_CACHE_RE.sub(rf"\g<1>kj-desk-v{target_build}\g<3>", sw_text, count=1)
        WEB_SW_PATH.write_bytes(new_sw_text.encode("utf-8"))

    print(f"已完成工作台前端同步：v{target_ver}（build {target_build}，sha256={final_sha[:12]}…）")
    return True


def main():
    parser = argparse.ArgumentParser(description="工作台与表达库云端自动同步工具")
    parser.add_argument(
        "--mode",
        choices=("all", "data", "web"),
        default="all",
        help="同步范围：all / data / web",
    )
    parser.add_argument("--notes", default="", help="本次 OTA 更新说明")
    args = parser.parse_args()

    if args.mode in ("all", "data"):
        sync_data()
    if args.mode in ("all", "web"):
        sync_web(notes=args.notes)


if __name__ == "__main__":
    main()
