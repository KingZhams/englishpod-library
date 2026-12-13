#!/usr/bin/env python3
"""Fetch daily BBC News articles across IELTS-friendly topics into web/news-feed.json.

Uses only Python 3 standard library so it runs in clean CI environments without pip install.
"""

from __future__ import annotations

import datetime
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

FEEDS = [
    ("https://feeds.bbci.co.uk/news/technology/rss.xml", "BBC · 科技前沿", "technology"),
    ("https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "BBC · 环境与科学", "science"),
    ("https://feeds.bbci.co.uk/news/health/rss.xml", "BBC · 健康与医学", "health"),
    ("https://feeds.bbci.co.uk/news/education/rss.xml", "BBC · 教育与社会", "education"),
    ("https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml", "BBC · 文化与艺术", "culture"),
    ("https://feeds.bbci.co.uk/news/world/rss.xml", "BBC · 世界视野", "world"),
]

EXCLUDED_URL_PARTS = ("/av/", "/live/", "/videos/", "/sounds/", "/iplayer/", "/sport/")

NOISE_PREFIXES = (
    "follow bbc",
    "sign up for",
    "related topics",
    "more on this story",
    "copyright",
    "image source",
    "image caption",
    "getty images",
    "read more:",
    "watch:",
    "listen to",
    "this video can not be played",
    "bbc is not responsible",
    "published",
    "share",
)

NOISE_SUBSTRINGS = (
    "bbc is not responsible for the content of external sites",
    "this video can not be played",
    "sign up for our morning newsletter",
    "getty images",
    "reuters/",
    "pa media",
)


def http_get(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-GB,en-US;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return raw.decode("utf-8", errors="replace")


def clean_text(s: str) -> str:
    txt = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def is_noise_paragraph(p: str) -> bool:
    if not p:
        return True
    low = p.lower().strip()
    if len(p.split()) < 6:
        return True
    if any(low.startswith(pref) for pref in NOISE_PREFIXES):
        return True
    if any(sub in low for sub in NOISE_SUBSTRINGS):
        return True
    if not re.search(r"[a-zA-Z]{2,}", p):
        return True
    return False


class ArticleTextParser(HTMLParser):
    """Fallback HTML parser extracting paragraphs inside <article> or text-block containers."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.in_article = 0
        self.text_block_depth = 0
        self.in_p = False
        self.in_skip = 0
        self.buf: list[str] = []
        self.text_block_paras: list[str] = []
        self.article_paras: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "article":
            self.in_article += 1
        elif t in ("script", "style", "noscript", "figure", "figcaption", "aside", "nav", "footer", "header"):
            self.in_skip += 1
        elif t == "div" and attr_map.get("data-component") == "text-block":
            self.text_block_depth += 1
        elif t == "p" and not self.in_skip and (self.in_article > 0 or self.text_block_depth > 0):
            self.in_p = True
            self.buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "p" and self.in_p:
            para = clean_text("".join(self.buf))
            self.in_p = False
            self.buf = []
            if para:
                if self.text_block_depth > 0:
                    self.text_block_paras.append(para)
                elif self.in_article > 0:
                    self.article_paras.append(para)
        elif t == "div" and self.text_block_depth > 0:
            self.text_block_depth -= 1
        elif t in ("script", "style", "noscript", "figure", "figcaption", "aside", "nav", "footer", "header"):
            if self.in_skip > 0:
                self.in_skip -= 1
        elif t == "article" and self.in_article > 0:
            self.in_article -= 1

    def handle_data(self, data: str) -> None:
        if self.in_p and not self.in_skip:
            self.buf.append(data)

    def handle_entityref(self, name: str) -> None:
        if self.in_p and not self.in_skip:
            self.buf.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self.in_p and not self.in_skip:
            self.buf.append(f"&#{name};")


def _collect_next_data_texts(node: Any, out: list[str]) -> None:
    if isinstance(node, dict):
        ntype = str(node.get("type") or "").lower()
        if ntype in ("text", "paragraph"):
            model = node.get("model")
            if isinstance(model, dict) and isinstance(model.get("text"), str):
                out.append(model["text"])
            elif isinstance(node.get("text"), str):
                out.append(node["text"])
            blocks = model.get("blocks") if isinstance(model, dict) else node.get("blocks")
            if isinstance(blocks, list):
                for b in blocks:
                    _collect_next_data_texts(b, out)
            return
        if ntype in ("image", "media", "video", "audio", "advertisement", "links", "related-topics", "social"):
            return
        for k, v in node.items():
            if k in ("navigation", "footer", "header", "mostRead", "relatedTopics", "recommendations"):
                continue
            _collect_next_data_texts(v, out)
    elif isinstance(node, list):
        for item in node:
            _collect_next_data_texts(item, out)


def extract_paragraphs_from_html(page_html: str) -> list[str]:
    paras: list[str] = []
    m = re.search(
        r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
        page_html,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if m:
        try:
            data = json.loads(m.group(1))
            raw_list: list[str] = []
            _collect_next_data_texts(data, raw_list)
            for item in raw_list:
                c = clean_text(item)
                if not is_noise_paragraph(c) and c not in paras:
                    paras.append(c)
        except Exception:
            paras = []

    if len(paras) < 3:
        parser = ArticleTextParser()
        try:
            parser.feed(page_html)
            parser.close()
        except Exception:
            pass
        cand_list = parser.text_block_paras if len(parser.text_block_paras) >= 3 else parser.article_paras
        fallback_paras: list[str] = []
        for item in cand_list:
            c = clean_text(item)
            if not is_noise_paragraph(c) and c not in fallback_paras:
                fallback_paras.append(c)
        if len(fallback_paras) > len(paras):
            paras = fallback_paras

    return paras


def trim_paragraphs_for_ielts(paras: list[str]) -> tuple[list[str], int]:
    """Keep complete paragraphs only: require >=3 paragraphs and >=160 words; trim >520 words down to 320-500."""
    if len(paras) < 3:
        return [], 0
    counts = [len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", p)) for p in paras]
    total = sum(counts)
    if total < 160:
        return [], total
    if total <= 520:
        return paras, total

    kept: list[str] = []
    acc = 0
    for p, wc in zip(paras, counts):
        if acc >= 320 and acc + wc > 500 and len(kept) >= 3:
            break
        kept.append(p)
        acc += wc
        if acc >= 460 and len(kept) >= 3:
            break
    if len(kept) < 3:
        kept = paras[:3]
        acc = sum(counts[:3])
    if acc < 160:
        return [], acc
    return kept, acc


def parse_rss_items(xml_text: str, topic_label: str, topic_id: str, limit: int = 10) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for item in root.findall(".//item"):
        title = clean_text(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        desc = clean_text(item.findtext("description") or "")
        pub_date = (item.findtext("pubDate") or "").strip()
        if not title or not link:
            continue
        low_link = link.lower()
        if any(bad in low_link for bad in EXCLUDED_URL_PARTS):
            continue
        if "bbc." not in low_link:
            continue
        clean_url = link.split("#")[0].split("?")[0]
        items.append(
            {
                "title": title,
                "url": clean_url,
                "summary": desc,
                "pubDate": pub_date,
                "pubTs": parse_pub_ts(pub_date),
                "tag": topic_label,
                "topic": topic_id,
            }
        )
    items.sort(key=lambda x: int(x.get("pubTs") or 0), reverse=True)
    return items[:limit]


def format_pub_date(pub_raw: str, fallback_date: str) -> str:
    if not pub_raw:
        return fallback_date
    try:
        dt = email_date_to_dt(pub_raw)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return fallback_date


def email_date_to_dt(pub_raw: str) -> datetime.datetime:
    from email.utils import parsedate_to_datetime

    dt = parsedate_to_datetime(pub_raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt.astimezone(datetime.timezone(datetime.timedelta(hours=8)))


def parse_pub_ts(pub_raw: str) -> int:
    if not pub_raw:
        return 0
    try:
        dt = email_date_to_dt(pub_raw)
        return int(dt.astimezone(datetime.timezone.utc).timestamp())
    except Exception:
        return 0


def make_article_id(url: str) -> str:
    return "bbc-" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def load_existing_articles(feed_path: str) -> list[dict[str, Any]]:
    if not os.path.isfile(feed_path):
        return []
    try:
        with open(feed_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        arts = data.get("articles")
        if isinstance(arts, list):
            return [a for a in arts if isinstance(a, dict) and a.get("title") and a.get("text")]
    except Exception:
        pass
    return []


def fetch_daily_feed(repo_root: str) -> dict[str, Any]:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_cn = now_utc.astimezone(datetime.timezone(datetime.timedelta(hours=8)))
    today_cn = now_cn.strftime("%Y-%m-%d")
    now_ts = int(now_utc.timestamp())

    topic_buckets: list[list[dict[str, Any]]] = []
    seen_urls: set[str] = set()
    for rss_url, topic_label, topic_id in FEEDS:
        try:
            xml_text = http_get(rss_url, timeout=18)
            raw_items = parse_rss_items(xml_text, topic_label, topic_id, limit=10)
            deduped = []
            for it in raw_items:
                if it["url"] not in seen_urls:
                    seen_urls.add(it["url"])
                    deduped.append(it)
            topic_buckets.append(deduped)
            print(f"[RSS] {topic_id}: {len(deduped)} candidate links", flush=True)
        except Exception as e:
            print(f"[RSS_WARN] {topic_id}: {e}", flush=True)
            topic_buckets.append([])

    # Round-robin across topics for balanced daily pool, prioritizing fresh articles first
    candidates: list[dict[str, Any]] = []
    max_len = max((len(b) for b in topic_buckets), default=0)
    for idx in range(max_len):
        for bucket in topic_buckets:
            if idx < len(bucket):
                candidates.append(bucket[idx])

    fresh_cutoff = now_ts - 36 * 3600
    fresh_candidates: list[dict[str, Any]] = []
    older_candidates: list[dict[str, Any]] = []
    for cand in candidates:
        pub_ts = int(cand.get("pubTs") or 0)
        art_day = format_pub_date(str(cand.get("pubDate") or ""), today_cn)
        if pub_ts >= fresh_cutoff or art_day == today_cn:
            fresh_candidates.append(cand)
        else:
            older_candidates.append(cand)
    ordered_candidates = fresh_candidates + older_candidates

    new_articles: list[dict[str, Any]] = []
    for cand in ordered_candidates:
        if len(new_articles) >= 10:
            break
        try:
            page_html = http_get(cand["url"], timeout=20)
            paras = extract_paragraphs_from_html(page_html)
            kept, wc = trim_paragraphs_for_ielts(paras)
            if not kept:
                print(f"[SKIP] {cand['url']} (paras={len(paras)}, wc={wc})", flush=True)
                continue
            art_date = format_pub_date(str(cand.get("pubDate") or ""), today_cn)
            art = {
                "id": make_article_id(cand["url"]),
                "title": cand["title"],
                "tag": cand["tag"],
                "topic": cand["topic"],
                "source": "BBC News",
                "url": cand["url"],
                "date": art_date,
                "pubTs": int(cand.get("pubTs") or 0),
                "words": wc,
                "summary": cand["summary"],
                "text": kept,
            }
            new_articles.append(art)
            print(f"[OK] {art['topic']} | {art['date']} | {wc}w | {art['title']}", flush=True)
        except Exception as e:
            print(f"[ARTICLE_WARN] {cand['url']}: {e}", flush=True)

    feed_path = os.path.join(repo_root, "web", "news-feed.json")
    existing = load_existing_articles(feed_path)

    merged: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for art in new_articles + existing:
        k = art.get("url") or art.get("id")
        if not k or k in seen_keys:
            continue
        seen_keys.add(k)
        merged.append(art)

    merged.sort(key=lambda a: (str(a.get("date") or ""), int(a.get("pubTs") or 0)), reverse=True)
    merged = merged[:24]

    if not merged:
        raise RuntimeError("No BBC News articles could be fetched or retained")

    payload = {
        "version": 1,
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": today_cn,
        "source": "BBC News",
        "count": len(merged),
        "freshCount": len(new_articles),
        "articles": merged,
    }
    os.makedirs(os.path.dirname(feed_path), exist_ok=True)
    with open(feed_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"SAVED {feed_path}: {len(merged)} articles (fresh={len(new_articles)})", flush=True)
    return payload


if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    try:
        fetch_daily_feed(root)
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        sys.exit(1)
