"""工作台与表达库云端自动同步脚本。

供 GitHub Actions 在检测到表达库或工作台前端源文件变更时自动运行：
1. 数据同步：校验 daily_sentences.json 并调用 manage_lib.py 重建 expressions.js 与 expressions.csv；
2. 前端同步：当 web/index.html 变更时，自动同步到 web/app.bundle.txt 与 Android 内置资产，
   并更新 web/app-meta.json（含 sha256、blobSha、size、build）及 web/sw.js 缓存版本号。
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

WEB_INDEX_PATH = ROOT_DIR / "web" / "index.html"
WEB_BUNDLE_PATH = ROOT_DIR / "web" / "app.bundle.txt"
WEB_META_PATH = ROOT_DIR / "web" / "app-meta.json"
WEB_SW_PATH = ROOT_DIR / "web" / "sw.js"
ANDROID_INDEX_PATH = ROOT_DIR / "android-app" / "app" / "src" / "main" / "assets" / "index.html"

VERSION_RE = re.compile(r"(const\s+WEB_APP_VERSION\s*=\s*['\"])([^'\"]+)(['\"]\s*;)")
BUILD_RE = re.compile(r"(const\s+WEB_APP_BUILD\s*=\s*)(\d+)(\s*;)")
SW_CACHE_RE = re.compile(r"(const\s+CACHE_NAME\s*=\s*['\"])([^'\"]+)(['\"]\s*;)")


def now_cn_str():
    """返回北京时间（UTC+8）格式化时间字符串。"""
    tz_cn = datetime.timezone(datetime.timedelta(hours=8))
    return datetime.datetime.now(tz_cn).strftime("%Y-%m-%d %H:%M")


def now_utc_iso():
    """返回 ISO-8601 UTC 时间戳字符串。"""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def bump_semver_patch(version_str):
    """递增三段式语义版本号的末位补丁号；非标准格式则回退加 +1 后缀。"""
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


def sync_data():
    """校验每日一句与表达主库，并重建 expressions.js 与 expressions.csv。"""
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


def sync_web(notes=None):
    """同步 web/index.html 到 OTA bundle、Android 资产、app-meta.json 与 sw.js。"""
    if not WEB_INDEX_PATH.exists():
        raise FileNotFoundError(f"未找到前端入口文件：{WEB_INDEX_PATH}")

    # 统一按 LF 换行处理，保证 SHA-256 与 Git/CDN 返回字节完全一致
    html_text = WEB_INDEX_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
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

    # 若 bundle 与 meta 均已与 web/index.html 一致，则无需重复递增版本号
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
