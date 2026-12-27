#!/usr/bin/env python3
import argparse, re, sqlite3
from urllib.parse import urlparse
PAT = re.compile(r"(?:src|href|srcset|action|formaction)\s*=\s*[\"']([^\"']+)[\"']|url\(\s*[\"']?(https?://[^)\"']+)|<meta\b[^>]*http-equiv\s*=\s*[\"']?refresh[\"']?[^>]*\bcontent\s*=\s*[\"'][^\"']*https?://[^\"']+", re.I)
def scan(db):
    conn=sqlite3.connect(db); out=[]
    for item_id, body in conn.execute("SELECT id, body_html FROM news_item WHERE body_html IS NOT NULL"):
        for match in PAT.findall(body or ""):
            for url in match:
                if url.startswith(('http://','https://')):
                    out.append({"news_item_id":item_id,"url":url,"host":urlparse(url).netloc})
    return out
from html.parser import HTMLParser as _HP
_EXT=re.compile(r"^\s*(?:https?:)?//", re.I)
_CSS=re.compile(r"@import\s+(?:url\(\s*)?[\"']?\s*(?:https?:)?//|url\(\s*[\"']?\s*(?:https?:)?//", re.I)
class _Scan(_HP):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.hits=[]; self.style=False
    def handle_starttag(self, tag, attrs):
        a={k.lower():(v or "") for k,v in attrs}
        if tag=="style": self.style=True
        for k in ("src","href","srcset","action","formaction","poster","data","background"):
            if k in a and (_EXT.match(a[k]) or ("," in a[k] and re.search(r"(?:^|,)\s*(?:https?:)?//", a[k]))): self.hits.append(a[k].strip())
        if tag=="meta" and a.get("http-equiv","").lower()=="refresh" and re.search(r"(?:https?:)?//", a.get("content","")): self.hits.append(a.get("content",""))
        if _CSS.search(a.get("style","")): self.hits.append(a["style"])
    def handle_endtag(self, tag):
        if tag=="style": self.style=False
    def handle_data(self, data):
        if self.style and _CSS.search(data): self.hits.append(data.strip()[:200])
def scan_text(text):
    p=_Scan(); p.feed(text); return p.hits
def scan_html(root):
    root = __import__('pathlib').Path(root)
    files = list(root.glob('item-*.html')) + ([root/'viewer.html'] if (root/'viewer.html').exists() else [])
    out=[]
    for path in files:
        text=path.read_text(encoding='utf-8')
        for hit in scan_text(text):
            out.append({'file':str(path),'url':hit,'host':urlparse(hit if '://' in hit else 'http:'+hit.strip()).netloc})
        for match in []:
            hit=next((x for x in match.groups() if x and ('http://' in x or 'https://' in x)), match.group(0))
            out.append({'file':str(path), 'url':hit, 'host':urlparse(hit.split('://',1)[-1].split('/',1)[0]).netloc if '://' in hit else ''})
    return out
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--db"); ap.add_argument("--html"); a=ap.parse_args(); hits=scan(a.db) if a.db else scan_html(a.html); print(*[__import__('json').dumps(x) for x in hits], sep="\n"); raise SystemExit(1 if hits else 0)
if __name__ == "__main__": main()
