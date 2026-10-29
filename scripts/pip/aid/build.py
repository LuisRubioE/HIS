"""Build the PIP Player Aid from its HTML source.

    pip install weasyprint==69.0 pymupdf pillow
    python scripts/pip/aid/build.py

Edit PIP_Player_Aid.html (and aid.css for the look), then run this. It writes:
  - frontend/castle/static/docs/PIP_Player_Aid.pdf   (the PDF players download)
  - frontend/castle/static/img/pip-aid/pNN.webp       (the CASTLE Player's Aid tab)
  - playtest/rules/pip_player_aid.txt                 (the text the playtest agents read)
After a build, bump _PIP_AID_PAGES / _PIP_AID_VER (and the index) in castle-app.js
and the ?v= of the PDF link in index.html.
"""
import html
import os
import re
import subprocess
import sys
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
SRC = os.path.join(HERE, "PIP_Player_Aid.html")
PDF = os.path.join(ROOT, "frontend", "castle", "static", "docs", "PIP_Player_Aid.pdf")
TXT = os.path.join(ROOT, "playtest", "rules", "pip_player_aid.txt")


class _Text(HTMLParser):
    """HTML -> plain text: headings on their own lines, list items with markers,
    table rows as ' | '-separated cells."""

    BLOCK = {"p", "h1", "h2", "h3", "h4", "li", "tr", "div", "section", "header", "footer"}

    def __init__(self):
        super().__init__()
        self.out, self.buf, self.lists, self.cells, self.spans = [], [], [], None, []

    def flush(self):
        t = re.sub(r"\s+", " ", "".join(self.buf)).strip()
        if t:
            self.out.append(t)
        self.buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("ul", "ol"):
            self.flush()
            self.lists.append([tag, int(a.get("start", 1))])
        elif tag == "li":
            self.flush()
            kind = self.lists[-1] if self.lists else ["ul", 1]
            if kind[0] == "ol":
                self.buf.append(f"{kind[1]}. ")
                kind[1] += 1
            else:
                self.buf.append("• ")
        elif tag == "tr":
            self.flush()
            self.cells = []
        elif tag in ("td", "th"):
            self.buf = []
        elif tag in ("h2", "h3", "h4"):
            self.flush()
            self.out.append("")
        elif tag in self.BLOCK:
            self.flush()
        elif tag == "i" and "sw" in (a.get("class") or ""):
            self.buf.append(" · ")     # a color legend swatch separates the names
        elif tag == "span":
            pill = "pill" in (a.get("class") or "")
            self.spans.append(pill)
            if pill:
                self.buf.append(" [")

    def handle_endtag(self, tag):
        if tag in ("ul", "ol"):
            self.flush()
            self.lists.pop()
        elif tag in ("td", "th"):
            self.cells.append(re.sub(r"\s+", " ", "".join(self.buf)).strip())
            self.buf = []
        elif tag == "tr":
            self.out.append(" | ".join(self.cells))
            self.cells = None
        elif tag == "span":
            if self.spans and self.spans.pop():
                self.buf.append("]")
        elif tag in self.BLOCK:
            self.flush()

    def handle_data(self, data):
        self.buf.append(data)


def to_text(src: str) -> str:
    body = src[src.find("<body>"):]
    p = _Text()
    p.feed(body)
    p.flush()
    txt = "\n".join(re.sub(r"^· ", "", line) for line in p.out).replace("✝", "✝ ")
    return re.sub(r"\n{3,}", "\n\n", html.unescape(txt)).strip() + "\n"


def main() -> None:
    import weasyprint
    weasyprint.HTML(SRC, base_url=HERE).write_pdf(PDF)
    print("PDF ->", os.path.relpath(PDF, ROOT))
    open(TXT, "w").write(to_text(open(SRC).read()))
    print("text ->", os.path.relpath(TXT, ROOT))
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "pip", "pip_aid_pages.py"), PDF], check=True)


if __name__ == "__main__":
    main()
