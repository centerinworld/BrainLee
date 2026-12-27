from __future__ import annotations
import hashlib, html, re
from pathlib import Path
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

MAX_ASSET_BYTES = 8 * 1024 * 1024

def _safe_html(raw: str, base_url: str, fetch=requests.get):
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "iframe", "object", "embed", "form"]): tag.decompose()
    article = soup.find("article") or soup.find("main") or soup.body or soup
    assets = []
    for img in article.find_all("img"):
        src = (img.get("src") or img.get("data-src") or img.get("data-lazy-src")
               or img.get("data-original"))
        if not src and img.get("srcset"):
            src = img["srcset"].split(",")[-1].strip().split(" ")[0]
        if not src: img.decompose(); continue
        absolute = urljoin(base_url, src)
        try:
            response = fetch(absolute, timeout=15, stream=True)
            response.raise_for_status()
            data = response.content
            if len(data) > MAX_ASSET_BYTES: img.decompose(); continue
            digest = hashlib.sha256(data).hexdigest()
            assets.append((digest, response.headers.get("content-type", "application/octet-stream").split(";")[0], data))
            img["src"] = f"/api/news/asset/{digest}"
            for key in list(img.attrs):
                if key.startswith("on") or key in {"srcset", "data-src", "data-lazy-src", "data-original", "data-srcset", "style"}: del img.attrs[key]
        except requests.RequestException:
            img.decompose()
    for tag in article.find_all(True):
        for key in list(tag.attrs):
            if key.lower().startswith("on"): del tag.attrs[key]
        if tag.name == "a":
            tag.unwrap()  # offline rendering must not retain outbound navigation
        else:
            if tag.get("style"):
                tag["style"] = re.sub(r"url\([^)]*\)", "", tag["style"], flags=re.I)
            for key in ("href", "srcset", "data-srcset"):
                if key in tag.attrs: del tag.attrs[key]
            if tag.get("src", "").lower().startswith(("http:", "https:")):
                del tag["src"]
    return str(article), assets

def archive_url(url: str, data_dir: str | Path = "data/news_assets", fetch=requests.get):
    response = fetch(url, timeout=20)
    if response.status_code in (401, 402, 403, 406, 429):
        return {"status": "body_unavailable", "reason": f"http_{response.status_code}", "url": url}
    try:
        response.raise_for_status()
    except requests.RequestException as exc:
        return {"status": "body_unavailable", "reason": type(exc).__name__, "url": url}
    body, assets = _safe_html(response.text, url, fetch=fetch)
    root = Path(data_dir); root.mkdir(parents=True, exist_ok=True)
    for digest, mime, data in assets: (root / digest).write_bytes(data)
    return {"status": "archived", "url": url, "body_html": body, "assets": [{"sha256": d, "mime": m, "bytes": len(b), "local_path": str(root / d)} for d,m,b in assets]}
