"""A text the server sends out itself (a push notification) in the reader's language.

The same dictionaries and the same rules as `Book` in frontend/static/js/i18n.js, which
translates the pages: change the two together. English is the source and what is stored; a
text with no translation, or any failure, gives the English text.
"""
import json
import logging
import os
import re
import threading
import unicodedata

logger = logging.getLogger(__name__)

LANGS = ("en", "es", "zh")
DIR = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "static", "i18n")
P, Q = "\ue002", "\ue003"           # round a name or a message: never translated

_WORD = re.compile(r"[A-Za-z][A-Za-z'’]+")
_TOKEN = re.compile(r"(\{\d+\}|</?\d+/?>)")
_FILL = re.compile(r"\{(\d+)(?:\?([^|}]*)\|([^}]*))?\}|<(/?)(\d+)(/?)>")
_LU = "".join(c for c in map(chr, range(0x10000)) if unicodedata.category(c) == "Lu")
_SEP = [re.compile(x) for x in (r"(\s*\n\s*)", r"( · | — | \| |; )", rf"([.!?] )(?=[{_LU}<{{(“\"])", r"(: )", r"(, )")]
_TAIL = set(".:,;!?…)]→↓↑▾▸»”\"")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _words(k: str) -> list:
    return [w.lower() for w in _WORD.findall(re.sub(r"\{\d+\}|</?\d+/?>", " ", k))]


def _cap_as(src: str, out: str) -> str:
    if src and out and unicodedata.category(src[0]) == "Lu" and unicodedata.category(out[0]) == "Ll":
        return out[0].upper() + out[1:]
    return out


class _Pattern:
    __slots__ = ("k", "v", "r", "ws", "solid", "n", "re", "parts")

    def __init__(self, k, v, r, ws):
        self.k, self.v, self.r, self.ws, self.n, self.re = k, v, r, ws, len("".join(ws)), None
        # a word a hole may lengthen ("card{1}": card, cards) is no use to look it up by
        self.solid = _words(re.sub(r"(\})[A-Za-z'’]+", r"\1", re.sub(r"[A-Za-z'’]+(?=\{)", " ", k)))

        self.parts = [x for x in _TOKEN.split(k.lower())[::2]]

    def fits(self, low):
        """Its fixed parts, one after another, the last at the end: cheap, and without it a long text
        would keep the regular expression busy for minutes."""
        at = 0
        if not low.startswith(self.parts[0]):
            return False
        for x in self.parts[:-1]:
            j = low.find(x, at)
            if j < 0:
                return False
            at = j + len(x)
        z = self.parts[-1]
        return len(low) - len(z) >= at and low.endswith(z)

    def match(self, s):
        if self.re is None:
            holes, tags, first, src = set(), set(), True, ""
            for x in _TOKEN.split(self.k):
                m = re.fullmatch(r"\{(\d+)\}", x)
                if m:
                    first = False
                    src += f"(?P=p{m[1]})" if m[1] in holes else f"(?P<p{m[1]}>.*?)"
                    holes.add(m[1])
                    continue
                m = re.fullmatch(r"<(/?)(\d+)(/?)>", x)
                if m:
                    first = False
                    if m[1]:
                        src += f"</(?P=t{m[2]})>"
                    elif m[2] not in tags:
                        tags.add(m[2])
                        src += f"<(?P<t{m[2]}>\\d+){m[3]}>"
                    continue
                e = re.escape(x)
                if first and re.match(r"[A-Za-z]", x):
                    e = f"[{x[0].upper()}{x[0].lower()}]" + e[1:]
                if x:
                    first = False
                src += e
            self.re = re.compile(src, re.S)
        return self.re.fullmatch(s)


class Book:
    def __init__(self):
        self.exact, self.by_word, self.freq, self.names, self.cache = {}, {}, {}, set(), {}

    def add(self, d: dict, rank: int = 0) -> None:
        """`rank`: a game's dictionary (1) goes before the shared one (0)."""
        pats = []
        for k, v in d.items():
            if not v:
                continue
            if not re.search(r"\{\d+\}|<\d", k):
                if k not in self.exact or rank >= self.exact[k][1]:
                    self.exact[k] = (v, rank)
                continue
            ws = _words(k)
            if not ws:
                continue
            for w in ws:
                self.freq[w] = self.freq.get(w, 0) + 1
            pats.append(_Pattern(k, v, rank, ws))
        for p in pats:
            self.by_word.setdefault(min(p.solid, key=self.freq.get) if p.solid else "*", []).append(p)
        self.cache = {}

    def whole(self, s: str, depth: int = 0):
        """The translation of `s` as one text, or None."""
        e = self.exact.get(s)
        if e:
            return e[0]
        alt = s[:1].upper() if s[:1].lower() == s[:1] else s[:1].lower()
        e = self.exact.get(alt + s[1:]) if alt != s[:1] else None
        if e:
            return _cap_as(s, e[0])
        low = s.lower()
        seen = dict.fromkeys(w.lower() for w in _WORD.findall(s))
        cand = [p for w in [*seen, "*"] for p in self.by_word.get(w, ())]
        cand.sort(key=lambda p: (-p.n, -p.r))
        for p in cand:
            if not p.fits(low):
                continue
            m = p.match(s)
            if m and not (p.n < 4 and depth > 1):
                return self._fill(p, m.groupdict(), s, depth)
        return None

    def _fill(self, p, g, s, depth):
        def put(m):
            if m[5] is not None:
                t = g.get("t" + m[5])
                return m[0] if t is None else f"<{m[4]}{t}{m[6]}>"
            v = g.get("p" + m[1])
            if v is None:
                return ""
            return (m[2] if v else m[3]) if m[2] is not None else self.text(v, depth + 1)
        return _cap_as(s, _FILL.sub(put, p.v))

    def text(self, raw: str, depth: int = 0) -> str:
        """One text: whole, then without its edges (marks, final stop), then sentence by sentence."""
        if depth > 6 or not re.search(r"[A-Za-z]{2}", raw):
            return raw
        s = raw.strip()
        at = raw.index(s)
        key = norm(s)
        if (key[0] == P and key.find(Q) == len(key) - 1) or key in self.names:
            return raw
        if key in self.cache:
            hit = self.cache[key]
        else:
            hit = self._look(s, key, depth)
            if len(self.cache) > 5000:
                self.cache = {}
            self.cache[key] = hit
        return raw if hit is None else raw[:at] + hit + raw[at + len(s):]

    def _look(self, s, key, depth):
        r = self.whole(key, depth)
        if r is not None:
            return r
        a, b = 0, len(key)
        while a < b and key[a] not in "<" + P and unicodedata.category(key[a])[0] not in "LN":
            a += 1
        while b > a and (key[b - 1] in _TAIL or key[b - 1].isspace()):
            b -= 1
        if a < b and b - a < len(key):
            r = self.whole(key[a:b], depth)
            if r is not None:
                return key[:a] + r + key[b:]
        for i, sep in enumerate(_SEP):
            parts = sep.split(key if i else s)
            if len(parts) < 2:
                continue
            out = [x if j % 2 or not x else self.text(x, depth + 1) for j, x in enumerate(parts)]
            if out != parts:
                return "".join(out)
        return None


# ── the dictionaries, read the first time a language is needed ────────────────
_books: dict = {}
_lock = threading.Lock()


def castle_scopes(game_type: str) -> tuple:
    """What the CASTLE page of that game reads: the shared texts, the game's, its cards'."""
    return ("castle", game_type, f"cards-{game_type}")


def book(lang: str, scopes: tuple = ("site",)) -> Book:
    with _lock:
        b = _books.get((lang, scopes))
        if b is None:
            b = Book()
            for i, scope in enumerate(scopes):
                path = os.path.join(DIR, lang, f"{scope}.json")
                if os.path.isfile(path):
                    with open(path, encoding="utf-8") as f:
                        b.add(json.load(f), 1 if i else 0)
            _books[(lang, scopes)] = b
        return b


def text(lang, s: str, scopes: tuple = ("site",)) -> str:
    """`s` in `lang`; the English when there is no translation. Never raises."""
    if not s or lang not in LANGS or lang == "en":
        return s
    try:
        return book(lang, scopes).text(s)
    except Exception as e:
        logger.warning("i18n: %s not translated: %s", lang, e)
        return s
