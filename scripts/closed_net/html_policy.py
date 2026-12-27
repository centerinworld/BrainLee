from __future__ import annotations

from html.parser import HTMLParser
import re

_EXTERNAL = re.compile(r"^\s*(?:https?:)?//", re.I)


class _PolicyParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0
        self.style = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == "style":
            self.style += 1
        if tag in {"script", "iframe", "object", "embed"}:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "meta":
            meta = dict((k.lower(), v or "") for k, v in attrs)
            if meta.get("http-equiv", "").lower() == "refresh":
                return
        safe = []
        for key, value in attrs:
            key = key.lower()
            if key in {"src", "href", "srcset", "action", "formaction", "poster", "data", "background", "longdesc"}:
                if value and _EXTERNAL.match(value.strip()):
                    continue
            if key == "style":
                value = re.sub(r"url\(\s*['\"]?(?:https?:)?//[^)\"']+['\"]?\s*\)", "", value, flags=re.I)
            safe.append((key, value))
        if tag == "img" and not any(k == "src" for k, _ in safe):
            self.out.append("[이미지 원본 미보관]")
            return
        rendered = "<" + tag
        for key, value in safe:
            rendered += " " + key
            if value is not None:
                rendered += '="' + value.replace("&", "&amp;").replace('"', "&quot;") + '"'
        self.out.append(rendered + (" />" if tag in {"img", "br", "hr", "meta", "link", "input"} else ">"))

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "iframe", "object", "embed"} and self.skip:
            self.skip -= 1
        elif not self.skip and tag.lower() not in {"img", "br", "hr", "meta", "link", "input"}:
            self.out.append("</" + tag.lower() + ">")
        if tag.lower() == "style" and self.style:
            self.style -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(re.sub(r"@import\s+['\"](?:https?:)?//[^'\"]+['\"]\s*;?|(?:@import\s+)?url\(\s*['\"]?(?:https?:)?//[^)\"']+['\"]?\s*\)", "", data, flags=re.I) if self.style else data)


def sanitize_html(value: str | None) -> str:
    parser = _PolicyParser()
    parser.feed(value or "")
    return "".join(parser.out)
