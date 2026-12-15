#!/usr/bin/env python3
"""Fetch IELTS-level open-access academic journal articles into web/news-feed.json.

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
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

TOPICS = [
    ("biology", "生物与生态"),
    ("psychology", "心理与认知"),
    ("tech", "科技与工程"),
    ("environment", "环境与气候"),
    ("history", "历史与社会"),
    ("health", "医疗与健康"),
]

# Each RSS/Atom feed URL belongs exclusively to a single IELTS academic topic
FEEDS: list[tuple[str, str, str, str]] = [
    ("https://www.smithsonianmag.com/rss/science-nature/", "Smithsonian Magazine", "生物与生态", "biology"),
    ("https://www.sciencedaily.com/rss/plants_animals.xml", "ScienceDaily", "生物与生态", "biology"),
    ("https://psyche.co/feed.rss", "Psyche", "心理与认知", "psychology"),
    ("https://aeon.co/feed.rss", "Aeon", "心理与认知", "psychology"),
    ("https://www.sciencedaily.com/rss/mind_brain.xml", "ScienceDaily", "心理与认知", "psychology"),
    ("https://api.quantamagazine.org/feed/", "Quanta Magazine", "科技与工程", "tech"),
    ("https://theconversation.com/global/technology/articles.atom", "The Conversation", "科技与工程", "tech"),
    ("https://www.smithsonianmag.com/rss/innovation/", "Smithsonian Magazine", "科技与工程", "tech"),
    ("https://theconversation.com/global/environment/articles.atom", "The Conversation", "环境与气候", "environment"),
    ("https://www.sciencedaily.com/rss/earth_climate.xml", "ScienceDaily", "环境与气候", "environment"),
    ("https://knowablemagazine.org/rss", "Knowable Magazine", "环境与气候", "environment"),
    ("https://www.smithsonianmag.com/rss/history/", "Smithsonian Magazine", "历史与社会", "history"),
    ("https://theconversation.com/global/arts/articles.atom", "The Conversation", "历史与社会", "history"),
    ("https://theconversation.com/global/education/articles.atom", "The Conversation", "历史与社会", "history"),
    ("https://theconversation.com/global/health/articles.atom", "The Conversation", "医疗与健康", "health"),
    ("https://www.nature.com/nature.rss", "Nature", "医疗与健康", "health"),
    ("https://www.sciencedaily.com/rss/health_medicine.xml", "ScienceDaily", "医疗与健康", "health"),
]

EXCLUDED_URL_PARTS = (
    "/videos/",
    "/video/",
    "/podcasts/",
    "/audio/",
    "/gallery/",
    "/slideshow/",
    "/quizzes/",
    "/gift",
    "/shopping/",
    "/deals/",
    "/newsletter",
)

EXCLUDED_TITLE_SUBSTRINGS = (
    "gift guide",
    "stem toys",
    "best gifts",
    "where to buy",
    "crossword",
    "quiz:",
    "podcast:",
    "video:",
    "watch:",
    "listen:",
)

EXCLUDED_TITLE_PATTERNS = (
    re.compile(r"\bdeals?\b", re.IGNORECASE),
    re.compile(r"\bsales?\b", re.IGNORECASE),
)

NOISE_SUBSTRINGS = (
    "republish this article",
    "disclosure statement",
    "the conversation",
    "sign up for",
    "newsletter",
    "donate",
    "support quanta",
    "story source:",
    "journal reference:",
    "materials provided by",
    "note: content may be edited",
    "image credit",
    "photo by",
    "getty images",
    "read more:",
    "further reading",
    "cookie",
    "subscribe",
    "all rights reserved",
)

SEMANTIC_BODY_HINTS = (
    "article-body",
    "entry-content",
    "post__content",
    "content-body",
    "story_text",
    "c-article-body",
    "article__body",
)

SKIP_TAGS = (
    "script",
    "style",
    "noscript",
    "figure",
    "figcaption",
    "aside",
    "nav",
    "footer",
    "header",
    "form",
)


def http_get(url: str, timeout: int = 16) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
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
    words = p.split()
    if len(words) < 8:
        return True
    low = p.lower().strip()
    if any(sub in low for sub in NOISE_SUBSTRINGS):
        return True
    if not re.search(r"[a-zA-Z]{2,}", p):
        return True
    return False


def local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1].lower()
    if ":" in tag:
        return tag.rsplit(":", 1)[-1].lower()
    return tag.lower()


def find_child_text(elem: ET.Element, *names: str) -> str:
    wanted = {n.lower() for n in names}
    for ch in elem:
        if local_tag(ch.tag) in wanted:
            txt = "".join(ch.itertext()).strip()
            if txt:
                return txt
    return ""


def find_entry_link(elem: ET.Element) -> str:
    alt_href = ""
    any_href = ""
    for ch in elem:
        if local_tag(ch.tag) != "link":
            continue
        href = (ch.attrib.get("href") or "").strip()
        rel = (ch.attrib.get("rel") or "alternate").strip().lower()
        if href:
            if rel == "alternate" and not alt_href:
                alt_href = href
            if not any_href:
                any_href = href
        txt = (ch.text or "").strip()
        if txt and not any_href:
            any_href = txt
    return alt_href or any_href


def is_allowed_academic_item(url: str, title: str) -> bool:
    low_url = url.lower()
    if not low_url.startswith(("http://", "https://")):
        return False
    if any(bad in low_url for bad in EXCLUDED_URL_PARTS):
        return False
    if "aeon.co/" in low_url and not ("/essays/" in low_url or "/ideas/" in low_url):
        return False
    if "psyche.co/" in low_url and not ("/ideas/" in low_url or "/guides/" in low_url):
        return False
    if "nature.com/" in low_url and "/articles/d41586-" not in low_url:
        return False
    low_title = title.lower()
    if any(bad in low_title for bad in EXCLUDED_TITLE_SUBSTRINGS):
        return False
    if any(pat.search(title) for pat in EXCLUDED_TITLE_PATTERNS):
        return False
    return True


def email_date_to_dt(pub_raw: str) -> datetime.datetime:
    s = (pub_raw or "").strip()
    if not s:
        raise ValueError("empty date")
    try:
        dt = parsedate_to_datetime(s)
    except Exception:
        norm = re.sub(r"Z$", "+00:00", s)
        dt = datetime.datetime.fromisoformat(norm)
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


def format_pub_date(pub_raw: str, fallback_date: str) -> str:
    if not pub_raw:
        return fallback_date
    try:
        return email_date_to_dt(pub_raw).strftime("%Y-%m-%d")
    except Exception:
        return fallback_date


def dedupe_clean_paragraphs(raw_list: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_list:
        c = clean_text(item)
        if not is_noise_paragraph(c) and c not in seen:
            seen.add(c)
            out.append(c)
    return out


class ParagraphFragmentParser(HTMLParser):
    """Extract clean <p> blocks from HTML fragments such as RSS content:encoded."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.in_p = False
        self.in_skip = 0
        self.buf: list[str] = []
        self.paras: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in SKIP_TAGS:
            self.in_skip += 1
        elif t == "p" and not self.in_skip:
            self.in_p = True
            self.buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "p" and self.in_p:
            para = clean_text("".join(self.buf))
            self.in_p = False
            self.buf = []
            if para:
                self.paras.append(para)
        elif t in SKIP_TAGS and self.in_skip > 0:
            self.in_skip -= 1

    def handle_data(self, data: str) -> None:
        if self.in_p and not self.in_skip:
            self.buf.append(data)

    def handle_entityref(self, name: str) -> None:
        if self.in_p and not self.in_skip:
            self.buf.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self.in_p and not self.in_skip:
            self.buf.append(f"&#{name};")


def extract_paragraphs_from_fragment(fragment_html: str) -> list[str]:
    if not fragment_html or "<p" not in fragment_html.lower():
        return []
    parser = ParagraphFragmentParser()
    try:
        parser.feed(fragment_html)
        parser.close()
    except Exception:
        pass
    return dedupe_clean_paragraphs(parser.paras)


class AcademicPageParser(HTMLParser):
    """Extract paragraphs grouped by semantic containers for layered fallback."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.tag_stack: list[tuple[str, bool, bool]] = []
        self.in_article = 0
        self.in_main = 0
        self.in_semantic = 0
        self.in_skip = 0
        self.in_p = False
        self.buf: list[str] = []
        self.semantic_paras: list[str] = []
        self.article_paras: list[str] = []
        self.main_paras: list[str] = []
        self.body_paras: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        cls_id = (attr_map.get("class", "") + " " + attr_map.get("id", "")).lower()
        is_skip = t in SKIP_TAGS
        is_sem = t in ("div", "section") and any(h in cls_id for h in SEMANTIC_BODY_HINTS)

        self.tag_stack.append((t, is_skip, is_sem))
        if is_skip:
            self.in_skip += 1
        if t == "article":
            self.in_article += 1
        if t == "main":
            self.in_main += 1
        if is_sem:
            self.in_semantic += 1
        if t == "p" and not self.in_skip:
            self.in_p = True
            self.buf = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "p" and self.in_p:
            para = clean_text("".join(self.buf))
            self.in_p = False
            self.buf = []
            if para:
                if self.in_semantic > 0:
                    self.semantic_paras.append(para)
                if self.in_article > 0:
                    self.article_paras.append(para)
                if self.in_main > 0:
                    self.main_paras.append(para)
                self.body_paras.append(para)

        # Pop matching tag safely for imperfect HTML
        while self.tag_stack:
            popped_tag, was_skip, was_sem = self.tag_stack.pop()
            if was_skip and self.in_skip > 0:
                self.in_skip -= 1
            if popped_tag == "article" and self.in_article > 0:
                self.in_article -= 1
            if popped_tag == "main" and self.in_main > 0:
                self.in_main -= 1
            if was_sem and self.in_semantic > 0:
                self.in_semantic -= 1
            if popped_tag == t:
                break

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


def _extract_jsonld_article_bodies(node: Any, out: list[str]) -> None:
    if isinstance(node, dict):
        body = node.get("articleBody")
        if isinstance(body, str) and len(body.strip()) > 120:
            out.append(body)
        for v in node.values():
            if isinstance(v, (dict, list)):
                _extract_jsonld_article_bodies(v, out)
    elif isinstance(node, list):
        for item in node:
            _extract_jsonld_article_bodies(item, out)


def extract_paragraphs_from_html(page_html: str) -> list[str]:
    # Layer 1: __NEXT_DATA__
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
            next_paras = dedupe_clean_paragraphs(raw_list)
            if len(next_paras) >= 4 and count_words(next_paras) >= 480:
                return next_paras
        except Exception:
            pass

    # Layer 2: JSON-LD articleBody
    for jm in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        page_html,
        flags=re.DOTALL | re.IGNORECASE,
    ):
        try:
            jdata = json.loads(html.unescape(jm.group(1).strip()))
            bodies: list[str] = []
            _extract_jsonld_article_bodies(jdata, bodies)
            for b in bodies:
                if "<p" in b.lower():
                    cand = extract_paragraphs_from_fragment(b)
                else:
                    parts = [line.strip() for line in re.split(r"\r?\n+", b) if line.strip()]
                    cand = dedupe_clean_paragraphs(parts)
                if len(cand) >= 4 and count_words(cand) >= 480:
                    return cand
        except Exception:
            pass

    # Layer 3 & 4: Semantic containers -> <article> -> <main> -> full page fallback
    parser = AcademicPageParser()
    try:
        parser.feed(page_html)
        parser.close()
    except Exception:
        pass

    for raw_cand in (parser.semantic_paras, parser.article_paras, parser.main_paras, parser.body_paras):
        cand = dedupe_clean_paragraphs(raw_cand)
        if len(cand) >= 4 and count_words(cand) >= 480:
            return cand

    best: list[str] = []
    for raw_cand in (parser.semantic_paras, parser.article_paras, parser.main_paras, parser.body_paras):
        cand = dedupe_clean_paragraphs(raw_cand)
        if count_words(cand) > count_words(best):
            best = cand
    return best


def count_words(paras: list[str]) -> int:
    return sum(len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", p)) for p in paras)


def trim_paragraphs_for_ielts(paras: list[str]) -> tuple[list[str], int, bool]:
    """Require >=4 paragraphs and >=480 words; keep full if <=920, else trim complete paragraphs into 680-890."""
    if len(paras) < 4:
        return [], 0, False
    counts = [len(re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", p)) for p in paras]
    total = sum(counts)
    if total < 480:
        return [], total, False
    if total <= 920:
        return paras, total, False

    kept: list[str] = []
    acc = 0
    for p, wc in zip(paras, counts):
        if len(kept) >= 4 and acc >= 680 and acc + wc > 890:
            break
        kept.append(p)
        acc += wc
        if len(kept) >= 4 and acc >= 820:
            break

    while len(kept) < 4 and len(kept) < len(paras):
        idx = len(kept)
        kept.append(paras[idx])
        acc += counts[idx]

    if len(kept) < 4 or acc < 480:
        return [], acc, False
    return kept, acc, len(kept) < len(paras)


def estimate_band(paras: list[str]) -> str:
    joined = " ".join(paras)
    words = re.findall(r"[A-Za-z]+(?:['’-][A-Za-z]+)*", joined)
    if not words:
        return "6.5–7.5"
    avg_word_len = sum(len(re.sub(r"[^A-Za-z]", "", w)) for w in words) / len(words)
    sents = [s for s in re.split(r"[.!?]+", joined) if len(s.split()) >= 4]
    avg_sent_len = (len(words) / len(sents)) if sents else 20.0
    if avg_word_len >= 5.3 or avg_sent_len >= 23.0:
        return "7.0–8.0"
    return "6.5–7.5"


def parse_feed_items(
    xml_text: str, source_name: str, topic_label: str, topic_id: str, limit: int = 8
) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    entries = [el for el in root.iter() if local_tag(el.tag) in ("item", "entry")]
    for entry in entries:
        title = clean_text(find_child_text(entry, "title"))
        link = find_entry_link(entry)
        desc = clean_text(find_child_text(entry, "description", "summary"))
        pub_date = find_child_text(entry, "pubdate", "published", "updated", "date")
        content_html = find_child_text(entry, "encoded", "content")
        if not title or not link:
            continue
        clean_url = link.split("#")[0].split("?")[0].strip()
        if not is_allowed_academic_item(clean_url, title):
            continue
        items.append(
            {
                "title": title,
                "url": clean_url,
                "summary": desc[:320],
                "pubDate": pub_date,
                "pubTs": parse_pub_ts(pub_date),
                "contentHtml": content_html,
                "source": source_name,
                "tag": topic_label,
                "topic": topic_id,
            }
        )
    items.sort(key=lambda x: int(x.get("pubTs") or 0), reverse=True)
    return items[:limit]


def make_article_id(url: str) -> str:
    return "acad-" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def is_legacy_bbc(art: dict[str, Any]) -> bool:
    src = str(art.get("source") or "").strip().lower()
    aid = str(art.get("id") or "").strip().lower()
    return src == "bbc news" or aid.startswith("bbc-")


def load_existing_academic_articles(feed_path: str) -> list[dict[str, Any]]:
    if not os.path.isfile(feed_path):
        return []
    try:
        with open(feed_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        arts = data.get("articles")
        if isinstance(arts, list):
            return [
                a
                for a in arts
                if isinstance(a, dict)
                and not is_legacy_bbc(a)
                and a.get("title")
                and isinstance(a.get("text"), list)
                and len(a["text"]) >= 4
            ]
    except Exception:
        pass
    return []


def fetch_daily_feed(repo_root: str) -> dict[str, Any]:
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    now_cn = now_utc.astimezone(datetime.timezone(datetime.timedelta(hours=8)))
    today_cn = now_cn.strftime("%Y-%m-%d")
    fresh_cutoff = int(now_utc.timestamp()) - 14 * 86400

    seen_urls: set[str] = set()
    topic_candidates: dict[str, list[dict[str, Any]]] = {tid: [] for tid, _ in TOPICS}

    for rss_url, source_name, topic_label, topic_id in FEEDS:
        try:
            xml_text = http_get(rss_url, timeout=16)
            parsed = parse_feed_items(xml_text, source_name, topic_label, topic_id, limit=8)
            added = 0
            for it in parsed:
                if it["url"] not in seen_urls:
                    seen_urls.add(it["url"])
                    topic_candidates[topic_id].append(it)
                    added += 1
            print(f"[FEED] {topic_id} | {source_name}: {added} candidates", flush=True)
        except Exception as e:
            print(f"[FEED_WARN] {topic_id} | {source_name}: {e}", flush=True)

    # Prioritize fresh candidates within 14 days inside each topic
    for tid, lst in topic_candidates.items():
        fresh_part = [x for x in lst if int(x.get("pubTs") or 0) >= fresh_cutoff]
        older_part = [x for x in lst if int(x.get("pubTs") or 0) < fresh_cutoff]
        fresh_part.sort(key=lambda x: int(x.get("pubTs") or 0), reverse=True)
        older_part.sort(key=lambda x: int(x.get("pubTs") or 0), reverse=True)
        topic_candidates[tid] = fresh_part + older_part

    new_articles: list[dict[str, Any]] = []
    topic_new_counts: dict[str, int] = {tid: 0 for tid, _ in TOPICS}
    topic_ptrs: dict[str, int] = {tid: 0 for tid, _ in TOPICS}

    # Round-robin across topics so every IELTS domain gets 2-3 fresh pieces (target 14-18)
    for round_idx in range(3):
        if len(new_articles) >= 18:
            break
        for tid, _ in TOPICS:
            if len(new_articles) >= 18:
                break
            if topic_new_counts[tid] >= 3:
                continue
            cands = topic_candidates[tid]
            while topic_ptrs[tid] < len(cands):
                cand = cands[topic_ptrs[tid]]
                topic_ptrs[tid] += 1
                try:
                    paras = extract_paragraphs_from_fragment(str(cand.get("contentHtml") or ""))
                    kept, wc, trimmed = trim_paragraphs_for_ielts(paras)
                    if not kept:
                        page_html = http_get(cand["url"], timeout=16)
                        paras = extract_paragraphs_from_html(page_html)
                        kept, wc, trimmed = trim_paragraphs_for_ielts(paras)
                    if not kept:
                        print(f"[SKIP] {cand['url']} (paras={len(paras)}, wc={wc})", flush=True)
                        continue
                    art_date = format_pub_date(str(cand.get("pubDate") or ""), today_cn)
                    art = {
                        "id": make_article_id(cand["url"]),
                        "title": cand["title"],
                        "source": cand["source"],
                        "topic": tid,
                        "tag": cand["tag"],
                        "band": estimate_band(kept),
                        "url": cand["url"],
                        "date": art_date,
                        "pubTs": int(cand.get("pubTs") or 0),
                        "words": wc,
                        "trimmed": trimmed,
                        "summary": cand["summary"],
                        "text": kept,
                    }
                    new_articles.append(art)
                    topic_new_counts[tid] += 1
                    print(f"[OK] {tid} | {cand['source']} | {wc}w | {art['band']} | {art['title']}", flush=True)
                    break
                except Exception as e:
                    print(f"[ART_WARN] {cand['url']}: {e}", flush=True)

    feed_path = os.path.join(repo_root, "web", "news-feed.json")
    existing = load_existing_academic_articles(feed_path)

    deduped: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for art in new_articles + existing:
        k = art.get("url") or art.get("id")
        if not k or k in seen_keys:
            continue
        seen_keys.add(k)
        deduped.append(art)

    if not deduped:
        raise RuntimeError("No academic IELTS articles could be fetched or retained")

    deduped.sort(key=lambda a: (str(a.get("date") or ""), int(a.get("pubTs") or 0)), reverse=True)

    # Guarantee at least top 3 newest per available topic, then fill up to 36 newest overall
    selected: list[dict[str, Any]] = []
    selected_keys: set[str] = set()
    for tid, _ in TOPICS:
        t_arts = [a for a in deduped if a.get("topic") == tid]
        for a in t_arts[:3]:
            k = a.get("url") or a.get("id")
            if k and k not in selected_keys:
                selected_keys.add(k)
                selected.append(a)

    for a in deduped:
        if len(selected) >= 36:
            break
        k = a.get("url") or a.get("id")
        if k and k not in selected_keys:
            selected_keys.add(k)
            selected.append(a)

    selected.sort(key=lambda a: (str(a.get("date") or ""), int(a.get("pubTs") or 0)), reverse=True)
    selected = selected[:36]

    topic_counts = {tid: sum(1 for a in selected if a.get("topic") == tid) for tid, _ in TOPICS}
    payload = {
        "version": 2,
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date": today_cn,
        "source": "IELTS Academic Journals",
        "topics": topic_counts,
        "count": len(selected),
        "freshCount": len(new_articles),
        "articles": selected,
    }
    os.makedirs(os.path.dirname(feed_path), exist_ok=True)
    with open(feed_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"SAVED {feed_path}: {len(selected)} articles (fresh={len(new_articles)}, topics={topic_counts})", flush=True)
    return payload


if __name__ == "__main__":
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    try:
        fetch_daily_feed(root)
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        sys.exit(1)
