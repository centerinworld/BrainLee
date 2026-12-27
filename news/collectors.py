from __future__ import annotations
import hashlib, html, logging, os, re, time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import xml.etree.ElementTree as ET
import requests

log = logging.getLogger(__name__)
_missing_naver_credentials_warned = False
_source_warning_days = {}
def naver_credentials_missing(): return not (os.getenv("NAVER_CLIENT_ID") and os.getenv("NAVER_CLIENT_SECRET"))

def _strip(value): return re.sub(r"<[^>]+>", "", html.unescape(value or "")).strip()
def _published(raw):
    if not raw: return None
    try: dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        try: dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except (TypeError, ValueError): return None
    if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()
def _row(source, link, title, summary="", published_at=""):
    return {"source": source["name"], "link": link, "link_hash": hashlib.sha256(link.encode()).hexdigest(), "title": _strip(title), "summary": _strip(summary), "published_at": _published(published_at), "source_type": source.get("source_type", "rss")}
def _keywords(source, key):
    value = source.get(key, [])
    return [v.strip() for v in value.split(",") if v.strip()] if isinstance(value, str) else (value or [])
def _filter(rows, source):
    include, exclude = _keywords(source, "include_keywords"), _keywords(source, "exclude_keywords")
    return [r for r in rows if (not include or any(w in (r["title"] + " " + r["summary"]) for w in include)) and not any(w in (r["title"] + " " + r["summary"]) for w in exclude)]

def _collect_http(source, content=None):
    root = ET.fromstring(content if content is not None else requests.get(source["url"], timeout=20).content)
    rows=[]
    for entry in root.findall(".//item") + root.findall(".//{http://www.w3.org/2005/Atom}entry"):
        def text(name):
            node = entry.find(name)
            if node is None: node = entry.find("{http://www.w3.org/2005/Atom}" + name)
            return (node.text or "").strip() if node is not None else ""
        atom_link=entry.find("{http://www.w3.org/2005/Atom}link")
        link=text("link") or (atom_link.get("href", "") if atom_link is not None else "")
        if link: rows.append(_row(source, link, text("title"), text("description") or text("summary"), text("pubDate") or text("published")))
    return _filter(rows, source)

def _collect_naver(source):
    global _missing_naver_credentials_warned
    cid, secret = os.getenv("NAVER_CLIENT_ID"), os.getenv("NAVER_CLIENT_SECRET")
    if not cid or not secret:
        if not _missing_naver_credentials_warned: log.warning("Naver News sources skipped: NAVER_CLIENT_ID/NAVER_CLIENT_SECRET are missing"); _missing_naver_credentials_warned=True
        return []
    params=parse_qs(urlparse(source["url"]).query); query=(params.get("query") or [""])[0]
    request={k:(params.get(k) or [v])[0] for k,v in (("query",query),("display","100"),("start","1"),("sort","date"))}
    response=requests.get("https://openapi.naver.com/v1/search/news.json", params=request, headers={"X-Naver-Client-Id":cid,"X-Naver-Client-Secret":secret}, timeout=20); response.raise_for_status()
    rows=[_row(source, i.get("originallink") or i.get("link", ""), i.get("title", ""), i.get("description", ""), i.get("pubDate", "")) for i in response.json().get("items", [])]
    return _filter([r for r in rows if r["link"] and r["title"]], source)

def _collect_korea_gov(source):
    params={k:v[-1] for k,v in parse_qs(urlparse(source["url"]).query).items()}
    response=requests.post("https://www.korea.kr/briefing/pressReleaseList.do", data={"pageIndex":"1","repCode":params.get("repCode", ""),"period":"week","srchWord":""}, headers={"User-Agent":"Mozilla/5.0","Content-Type":"application/x-www-form-urlencoded"}, timeout=20); response.raise_for_status()
    pattern=re.compile(r'href=["\'](?:https?://www\.korea\.kr)?(/briefing/pressReleaseView\.do\?newsId=(\d+)[^"\']*)["\'].*?<strong>(.*?)</strong>.*?(\d{4}[-\.]\d{2}[-\.]\d{2})', re.S); rows=[]; seen=set()
    for _, news_id, title, date in pattern.findall(html.unescape(response.text)):
        if news_id in seen: continue
        seen.add(news_id); rows.append(_row(source, f"https://www.korea.kr/briefing/pressReleaseView.do?newsId={news_id}", title, "", date.replace(".", "-")+"T09:00:00+09:00"))
    return _filter(rows, source)

def _collect_file(source): return _collect_http(source, Path(urlparse(source["url"]).path).read_bytes())

def collect_rss(sources, now=None):
    """Dispatch each source by URL scheme and return normalized feed rows."""
    rows=[]
    for source in sources:
        try:
            scheme=urlparse(source["url"]).scheme.lower()
            fetch={"http":_collect_http,"https":_collect_http,"naver-news":_collect_naver,"korea-gov":_collect_korea_gov,"file":_collect_file}.get(scheme)
            if fetch is None: raise ValueError(f"unsupported news source scheme: {scheme}")
            rows.extend(fetch(source))
        except ET.ParseError as exc:
            source_name = source.get("name", "unknown")
            day = (now or datetime.now(timezone.utc)).date()
            key = (source_name, day)
            source["failure_reason"] = f"invalid_xml: {exc}"
            source["retry_after"] = (now or datetime.now(timezone.utc)) + __import__("datetime").timedelta(days=1)
            if key not in _source_warning_days:
                _source_warning_days[key] = True
                log.warning("news source XML parse failed: %s (%s)", source_name, exc)
        except Exception:
            log.exception("news source failed: %s", source.get("name", "unknown"))
        time.sleep(float(source.get("delay_seconds", 0)))
    return rows

def collect_government(sources):
    """Collect government RSS/XML endpoints using the same normalized contract."""
    return [dict(row, source_type="government") for row in collect_rss(sources)]

def collect_overseas(sources):
    """Collect configured overseas feeds; config may use ``feed_url`` or ``url``."""
    normalized = [{**source, "url": source.get("feed_url", source.get("url"))} for source in sources]
    return [dict(row, source_type="overseas") for row in collect_rss(normalized)]

def collect_all(sources, government=(), overseas=()):
    return (collect_rss(sources) + collect_government(government) + collect_overseas(overseas))
