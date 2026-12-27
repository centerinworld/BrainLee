"""Read-only Naver Blog collector and archiver."""
from __future__ import annotations

import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from .archive import MAX_ASSET_BYTES, _safe_html

BLOG = "orangeshirts"
RSS_URL = f"https://rss.blog.naver.com/{BLOG}.xml"

def _original_image_url(url):
    return re.sub(r"([?&])type=[^&#]*", r"\1", (url or "").replace("&amp;", "&")).rstrip("?&")

def _archive_blog_html(raw, base, fetch):
    soup = BeautifulSoup(raw, "html.parser")
    article = soup.find("article") or soup.find("main") or soup.body or soup
    urls = []
    for img in article.find_all("img"):
        for key in ("data-lazy-src", "data-src", "src"):
            if img.get(key): urls.append(img[key])
        try:
            data = json.loads(img.get("data-linkdata", "{}"))
            urls.extend(data.get(k) for k in ("src", "imageUrl", "originalUrl", "url") if data.get(k))
        except (ValueError, TypeError): pass
    urls.extend(m.get("content") for m in soup.find_all("meta", property="og:image") if m.get("content"))
    assets = []
    for source in dict.fromkeys(urls):
        absolute = __import__("urllib.parse", fromlist=["urljoin"]).urljoin(base, _original_image_url(source))
        if absolute.startswith("//"): absolute = "https:" + absolute
        try:
            response = fetch(absolute, timeout=15, stream=True); response.raise_for_status(); data = response.content
            if len(data) > MAX_ASSET_BYTES: continue
            digest = hashlib.sha256(data).hexdigest(); mime = response.headers.get("content-type", "application/octet-stream").split(";")[0]
            assets.append((digest, mime, data))
            for img in article.find_all("img"):
                link_values = [img.get(k) for k in ("src", "data-src", "data-lazy-src")]
                try: link_values.append(json.loads(img.get("data-linkdata", "{}" )).get("imageUrl"))
                except (ValueError, TypeError): pass
                if any(value and _original_image_url(value) == _original_image_url(source) for value in link_values):
                    img.attrs = {"src": f"/api/news/asset/{digest}"}
        except requests.RequestException: pass
    return str(article), assets

def _render_pdf(body, title, output):
    try:
        from playwright.sync_api import sync_playwright
        html = f"<meta charset='utf-8'><style>body{{font-family:'Apple SD Gothic Neo',sans-serif}}img{{max-width:100%}}</style><h1>{title}</h1>{body}"
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True); page = browser.new_page(); page.set_content(html); page.pdf(path=str(output), format="A4", print_background=True); browser.close()
    except Exception as exc:
        raise RuntimeError(f"PDF renderer unavailable: {exc}") from exc

def _valid_pdf(data):
    if not data.startswith(b"%PDF") or len(data) <= 2048:
        return False
    try:
        from pypdf import PdfReader
        return len(PdfReader(__import__("io").BytesIO(data)).pages) >= 1
    except ImportError:
        return data.rstrip().endswith(b"%%EOF")


def _text(node, name):
    found = node.find(name)
    return (found.text or "").strip() if found is not None else ""


def list_posts(blog=BLOG, fetch=requests.get):
    response = fetch(f"https://rss.blog.naver.com/{blog}.xml", timeout=20)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    rows = []
    for item in root.findall(".//item"):
        link = _text(item, "link").split("?", 1)[0]
        if not link:
            continue
        rows.append({"source": blog, "link": link,
                     "link_hash": hashlib.sha256(link.encode()).hexdigest(),
                     "title": _text(item, "title"),
                     "summary": _text(item, "description"),
                     "published_at": _text(item, "pubDate"),
                     "source_type": "blog"})
    return rows


def _post_html(url, fetch):
    response = fetch(url, timeout=20)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    frame = soup.find("iframe", src=True)
    if frame:
        frame_url = frame["src"]
        if frame_url.startswith("//"):
            frame_url = "https:" + frame_url
        if frame_url.startswith("/"):
            frame_url = "https://blog.naver.com" + frame_url
        response = fetch(frame_url, timeout=20)
        response.raise_for_status()
        return response.text, frame_url
    return response.text, url


def _rate_limited(fetch, delay):
    first = True
    def get(url, **kwargs):
        nonlocal first
        if not first:
            time.sleep(delay)
        first = False
        return fetch(url, **kwargs)
    return get


def archive_blog_url(url, data_dir="data/news_assets", fetch=requests.get):
    polite_fetch = _rate_limited(fetch, 0.25)
    raw, base = _post_html(url, polite_fetch)
    body, assets = _archive_blog_html(raw, base, polite_fetch)
    root = Path(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    for digest, mime, data in assets:
        (root / digest).write_bytes(data)
    pdf_tmp = root / (hashlib.sha256((url + body).encode()).hexdigest() + ".pdf")
    try:
        _render_pdf(body, url, pdf_tmp)
        pdf_data = pdf_tmp.read_bytes()
        if not _valid_pdf(pdf_data):
            raise RuntimeError("PDF validation failed")
    except Exception as exc:
        if pdf_tmp.exists(): pdf_tmp.unlink()
        return {"status": "archived", "url": url, "body_html": body,
                "pdf_error": str(exc),
                "assets": [{"sha256": d, "mime": m, "bytes": len(b),
                            "local_path": str(root / d), "kind": "image"} for d, m, b in assets]}
    pdf_tmp.unlink()
    pdf_digest = hashlib.sha256(pdf_data).hexdigest(); (root / pdf_digest).write_bytes(pdf_data)
    return {"status": "archived", "url": url, "body_html": body,
            "assets": [{"sha256": d, "mime": m, "bytes": len(b),
                        "local_path": str(root / d), "kind": "image"} for d, m, b in assets] + [{"sha256": pdf_digest, "mime": "application/pdf", "bytes": len(pdf_data), "local_path": str(root / pdf_digest), "kind": "pdf"}]}


def collect_blog(sources, fetch=requests.get):
    rows = []
    for source in sources:
        rows.extend(list_posts(source.get("blog", BLOG), fetch=fetch))
        time.sleep(float(source.get("delay_seconds", 0.25)))
    return rows


def seed_source(repository, blog=BLOG):
    """Idempotently register the blog; caller controls the transaction."""
    return repository.upsert_source({"name": f"Naver Blog: {blog}",
        "url": f"https://blog.naver.com/{blog}", "source_type": "blog"})
