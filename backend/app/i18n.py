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
_SEP = [re.compile(x) for x in (r"(\s*\n\s*)", r"( · )", r"( · | — | – | → | \| |; )", rf"([.!?] )(?=[{_LU}<{{(“\"])", r"(: )", r"(, )", r"( \+ )")]
_TAILS = [re.compile(x) for x in (r"[.:,;!?…]+$", r"\s+[+−×-]?\d+(/\d+)?$", r"\s·$", r"[\s.:,;!?…)\]→↓↑▾▸»”\"]+$")]
_CAP = rf"[{_LU}\d(][^ ]*"
_NAME = re.compile(rf"[^a-z]*|{_CAP}(?: (?:of )?{_CAP})*")
_LINK = re.compile(r"and|or|in|at|of|to|on|for|the|by|as|vs|is|a|an|no|not|per")
_CLAUSES = re.compile(r": |, | · |; | — |[.!?] ")
_TAIL = re.compile(r"\{\d+\}[^{}]*")        # "{0} left": what comes before is not all its own
_DEL = re.compile(r"(?<!\w)([Dd]e|[Aa]) (?=(?:Imperio otomano|Reino Unido)(?!\w))")
_TAG = re.compile(r"((?:[^\w\[]|[\d_])*\[[A-Z][A-Z -]*\])( )([^ ].*)", re.S)
_INF = float("inf")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _words(k: str) -> list:
    return [w.lower() for w in _WORD.findall(re.sub(r"\{\d+\}|</?\d+/?>", " ", k))]


def _cap_as(src: str, out: str) -> str:
    if src and out and unicodedata.category(src[0]) == "Lu" and unicodedata.category(out[0]) == "Ll":
        return out[0].upper() + out[1:]
    return out


def _letters(x: str) -> float:
    """Of a text left in English: a name is little (it may be a word that opens a sentence), a number nothing."""
    n = len(re.sub(r"<[^>]*>|[^A-Za-z]", "", x))
    return n / (20 if " of " in x else 10) if _NAME.fullmatch(x.strip()) else n      # ("Gulf of Cadiz" is one name, not two)


def _opening(s: str, stops: str) -> int:
    """How long the signs and spaces before its first letter, number or one of `stops` are."""
    i = 0
    while i < len(s) and s[i] not in stops and unicodedata.category(s[i])[0] not in "LN":
        i += 1
    return i


def _holes(s: str) -> list:
    return sorted(set(re.findall(r"\{\d+", s)))


def _lessons(k: str, v: str):
    """What a text also teaches: what each of its tags holds, and the text without its opening sign."""
    for m in re.finditer(r"<(\d+)>([^<]*[A-Za-z]{2}[^<]*)</\1>", k):
        t = re.search(rf"<{m[1]}>([^<]*)</{m[1]}>", v)
        if t and t[1].strip() and _holes(m[2]) == _holes(t[1]):
            ids = {}
            for i in re.findall(r"\{(\d+)", m[2]):
                ids.setdefault(i, len(ids))
            yield tuple(re.sub(r"\{(\d+)", lambda x: "{" + str(ids[x[1]]), y.strip()) for y in (m[2], t[1]))
    i = _opening(k, "<({")
    if i > 1 and k[i - 1] == " " and v.startswith(k[:i]):
        yield k[i:], v[i:]


class _Pattern:
    __slots__ = ("k", "v", "r", "ws", "solid", "n", "re", "parts", "alt")

    def __init__(self, k, v, r, ws):
        self.k, self.v, self.r, self.ws, self.n, self.re = k, v, r, ws, len("".join(ws)), None
        self.alt = None
        # a word a hole may lengthen ("card{1}": card, cards) is no use to look it up by
        self.solid = _words(re.sub(r"(\})[A-Za-z'’]+", r"\1", re.sub(r"[A-Za-z'’]+(?=\{)", " ", k)))
        self.parts = _TOKEN.split(k.lower())[::2]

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
            holes, tags, first, src, prev = set(), set(), True, "", ""
            for x in _TOKEN.split(self.k):
                before, prev = prev, x or prev
                m = re.fullmatch(r"\{(\d+)\}", x)
                if m:
                    first = False
                    hole = r"[a-z'’]{0,3}|[^A-Za-z].*?" if re.search(r"[a-z]$", before) else ".*?"      # glued to a word: its ending
                    src += f"(?P=p{m[1]})" if m[1] in holes else f"(?P<p{m[1]}>{hole})"
                    holes.add(m[1])
                    continue
                m = re.fullmatch(r"<(/?)(\d+)(/?)>", x)
                if m:
                    first = False
                    if m[1]:
                        src += f"{Q}?</(?P=t{m[2]})>"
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

    def splits(self):
        if self.alt is None:
            self.alt = []
            if re.search(r"\{\d+\} \{\d+\}", self.k):
                for n in (1, 2, 3):
                    src = re.sub(r"\.\*\?(?=\)(?:\\)? \(\?P<p)", lambda _: r"\S+(?: \S+){%d}" % n, self.re.pattern, count=1)
                    if src != self.re.pattern:
                        self.alt.append(re.compile(src, re.S))
        return self.alt


class Book:
    def __init__(self):
        self.exact, self.by_word, self.freq, self.names, self.caps = {}, {}, {}, set(), {}
        self.cache, self.left, self.kept = {}, {}, 0

    def add(self, d: dict, rank: int = 0, learnt: bool = False) -> None:
        """`rank`: a game's dictionary (1) goes before the shared one (0)."""
        if not learnt:
            more = {}
            for k, v in d.items():
                for a, b in _lessons(k, v) if v else ():
                    if a not in d and a not in self.exact:
                        more.setdefault(a, b)
            self.add(more, rank - 2, True)
        pats = []
        for k, v in d.items():
            if not v:
                continue
            if not re.search(r"\{\d+\}|<\d", k):
                if k not in self.exact or rank >= self.exact[k][1]:
                    self.exact[k] = (v, rank)
                    if len(k) < 60:
                        self.caps[k.upper()] = v
                continue
            ws = _words(k)
            if not ws and not k.endswith("'s"):
                continue
            for w in ws:
                self.freq[w] = self.freq.get(w, 0) + 1
            pats.append(_Pattern(k, v, rank, ws))
        for p in pats:
            self.by_word.setdefault(min(p.solid, key=self.freq.get) if p.solid else "*", []).append(p)
        self.cache, self.left = {}, {}

    def whole(self, s: str, depth: int = 0, strict: bool = False):
        """The translation of `s` as one text, or None. `kept`: how many letters it left in English."""
        self.kept = 0
        e = self.exact.get(s)
        if e:
            return e[0]
        if len(s) > 1 and s in self.caps and not any(unicodedata.category(c) == "Ll" for c in s):
            return self.caps[s].upper()                 # GERMANY: Germany, in capitals
        alt = s[:1].upper() if s[:1].lower() == s[:1] else s[:1].lower()
        e = self.exact.get(alt + s[1:]) if alt != s[:1] else None
        if e:
            return _cap_as(s, e[0])
        low = s.lower()
        cand = [p for w in [*dict.fromkeys(w.lower() for w in _WORD.findall(s)), "*"] for p in self.by_word.get(w, ())]
        cand.sort(key=lambda p: (-p.n, -p.r))
        best, least, tried = None, _INF, 0
        for p in cand:
            if tried == 6:
                break
            m = p.match(s) if p.fits(low) else None
            if not m:
                continue
            g = m.groupdict()
            vals = [v for k, v in g.items() if k[0] == "p"]
            if p.n < (16 if strict else 8 if _TAIL.fullmatch(p.k) else 0) and any(_CLAUSES.search(v) for v in vals):
                continue                                # a few letters do not explain several clauses ("{0} left")
            # "{0} and {1}", "{0} in {1}": only between things it knows or names, one known at least
            if p.n < 4:
                new = [self.text(v, depth + 1) != v for v in vals]
                if not ((any(new) or not all(_LINK.fullmatch(w) for w in p.ws))
                        and all(n or _NAME.fullmatch(v) for n, v in zip(new, vals))):
                    continue
            tried += 1
            v = self._fill(p, g, s, depth)
            if self.kept < least:
                best, least = v, self.kept
            # "{0} {1} influence", two holes side by side: "United | Kingdom's neutral", or "United Kingdom's | neutral"
            for x in p.splits() if least > 0 and len(s) < 200 else ():
                m = x.fullmatch(s)
                v = self._fill(p, m.groupdict(), s, depth) if m else None
                if m and self.kept < least:
                    best, least = v, self.kept
                if least == 0:
                    break
            if least == 0:
                break
        self.kept = 0 if best is None else least
        return best

    def _fill(self, p, g, s, depth):
        left = sum(self.english(v, depth + 1) for k, v in g.items() if k[0] == "p" and v)
        left += 1 if p.k[0] == "{" and " " in s[:_opening(s, "<(")] else 0        # "+ France influence": the sign is not the hole's
        # "IE card 19: CP: Germany's war is under way": the hole before "'s war" took in clauses not its own
        left += 3 * sum(1 for k, v in g.items() if k[0] == "p" and v and "{" + k[1:] + "}'s" in p.k
                        and re.search(r": |; |[.!?] ", v))

        def put(m):
            if m[5] is not None:
                t = g.get("t" + m[5])
                return m[0] if t is None else f"<{m[4]}{t}{m[6]}>"
            v = g.get("p" + m[1])
            if v is None:
                return ""
            return (m[2] if v else m[3]) if m[2] is not None else self.text(v, depth + 1)
        # Spanish: "Rusia e Imperio otomano"; Chinese: one 的
        out = re.sub(r"([a-záéíóúñ]) y (?=[IiÍí]|[Hh][iIíÍ](?!e))", r"\1 e ", _FILL.sub(put, p.v))
        out = _DEL.sub(r"\1l ", out).replace("的的", "的")               # "de Imperio otomano": del
        self.kept = left
        return _cap_as(s, out)

    def text(self, raw: str, depth: int = 0) -> str:
        """One text: whole, then without its edges (marks, final stop), then sentence by sentence."""
        if depth > 8 or not re.search(r"[A-Za-z]{2}", raw):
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
                self.cache, self.left = {}, {}
            self.cache[key] = hit
        return raw if hit is None else raw[:at] + hit + raw[at + len(s):]

    def english(self, x: str, depth: int = 0) -> float:
        """How much of a text would stay in English."""
        return _letters(x) if self.text(x, depth) == x else self.left.get(norm(x), 0)

    def edges(self, key: str, depth: int = 0, strict: bool = False):
        """The text without what surrounds it (signs before, a stop, a number, brackets): the way
        that leaves least in English."""
        best, least = None, _INF

        def keep(v, left):
            nonlocal best, least
            if v is not None and left < least:
                best, least = v, left
            return least == 0

        def tries():
            if keep(self.whole(key, depth, strict), self.kept):
                return
            n = _opening(key, "<(" + P)
            lead, rest = key[:n], key[n:]
            i = lead.find(" ") + 1
            while 0 < i < len(lead):                    # some texts begin with their own sign
                r = self.whole(key[i:], depth, strict)
                if r is not None and keep(lead[:i] + r, self.kept):
                    return
                i = lead.find(" ", i) + 1
            if lead and rest:
                r = self.whole(rest, depth, strict)
                if r is not None and keep(lead + r, self.kept):
                    return
            for x in _TAILS:                            # then with less and less of its end
                t = x.search(rest)
                r = self.whole(rest[:t.start()], depth, strict) if t and t.start() else None
                if r is not None and keep(lead + (r[:-1] if r[-1:] == t[0][0] else r) + t[0], self.kept):
                    return
            m = re.fullmatch(r"(.*?\S) (\((?:[^()]|\([^()]*\))+\))([.:,;]?)", rest)      # "Ready (2 of 5)"
            if m:
                r = self.edges(m[1], depth, strict)
                kept = self.kept
                if r is None and _NAME.fullmatch(m[1]) and self.text(m[2], depth + 1) != m[2]:      # "Barcelona (Catalonia)"
                    r, kept = m[1], _letters(m[1])
                one = re.fullmatch(r"(.*\))( [+−-]\d+)", m[1]) if r is None else None        # "4 +1 (…) +1 (…)"
                if one and self.text(one[1], depth + 1) != one[1]:
                    r, kept = self.text(one[1], depth + 1) + one[2], self.english(one[1], depth + 1)
                if r is not None:
                    keep(f"{lead}{r} {self.text(m[2], depth + 1)}{m[3]}", kept + self.english(m[2], depth + 1))
            m = re.fullmatch(r"\(((?:[^()]|\([^()]*\))+)\)", key)
            if m and self.text(m[1], depth + 1) != m[1]:
                keep(f"({self.text(m[1], depth + 1)})", self.english(m[1], depth + 1))
            m = re.fullmatch(r"(\d+[A-Z]{0,3} )(\D+)", rest)                 # "2R Castile"
            r = self.whole(m[2], depth, strict) if m else None
            if r is not None:
                keep(lead + m[1] + r, self.kept)
            if rest.startswith("the ") and rest[4:] in self.exact:
                keep(lead + self.exact[rest[4:]][0], 0)
        tries()
        self.kept = 0 if best is None else least
        return best

    def _look(self, s, key, depth):
        best = self.edges(key, depth, True)
        least = _INF if best is None else self.kept
        if least == 0:
            return best

        def cut(parts):                                 # where the pieces are best known
            nonlocal best, least
            if len(parts) < 2:
                return
            out, left = list(parts), 0
            for j in range(0, len(parts), 2):
                if parts[j]:
                    out[j] = self.text(parts[j], depth + 1)
                    left += self.english(parts[j], depth + 1)
            if out != parts and left < least:
                best, least = "".join(out).replace("::", ":"), left
        # "[GERMANY] marched …": who, then what (the journal's lines), when no text has the two
        m = _TAG.fullmatch(key)
        if m:
            cut([m[1], m[2], m[3]])
        for i, sep in enumerate(_SEP):
            if least == 0:
                break
            parts = sep.split(key if i else s)
            cut(parts)
            if least == 0 or len(key) > 600 and best is not None:
                break
            if len(parts) > 3 and len(key) <= 600:
                cut([parts[0], parts[1], "".join(parts[2:])])            # only at the first
        if least > 0:
            r = self.edges(key, depth)
            if r is not None and self.kept < least:
                best, least = r, self.kept
        self.left[key] = 0 if best is None else least
        return best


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
