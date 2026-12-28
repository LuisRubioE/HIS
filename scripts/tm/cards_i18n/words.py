"""What the cards say, from the site's dictionary: build.py sets it over the pictures.

  python words.py es|zh     the mark of each card's words, as made_zh.json keeps them: nothing but the standard library
"""
import hashlib, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CAT = {int(c["card_natural_id"][3:]): c for c in json.loads((ROOT / "backend/app/castle/games/tm/catalog.json").read_text())}
LANG = next((x for x in sys.argv[1:] if x in ("es", "zh")), "es")
FIRST = {"es": 13, "zh": 1}[LANG]
M = json.loads((HERE / f"marks_{LANG}.json").read_text())
DICS = {"es": {}, "zh": {}}
for lang, d in DICS.items():
    for f in ("castle", "tm", "cards-tm"):
        d.update(json.loads((ROOT / f"frontend/static/i18n/{lang}/{f}.json").read_text()))
BANNER = {"es": {"mandatory": "OBLIGATORIO", "combat": "COMBATE", "response": "RESPUESTA", "cp": "SIN EVENTO"},
          "zh": {"mandatory": "强制", "combat": "战斗", "response": "响应", "cp": "无事件"}}[LANG]
TURN = {"es": "Turno {}", "zh": "第 {} 回合"}[LANG]
SUPPORT = {"es": "Apoyo Evento cabecera<b>{} PA</b>", "zh": "头条支援<b>{} CP</b>"}[LANG]
PLAQUE = (16, 17, 24, 129)
RIBBON = {5: 5, 63: 7, 64: 8, 65: 7, 74: 4, 130: 5}
# cards 1 to 12: the first row of the coloured strip with the title
HOME = {1: 226, 2: 209, 3: 258, 4: 210, 5: 262, 6: 240, 7: 209, 8: 230, 9: 236, 10: 202, 11: 206, 12: 209}
RED = r"(Retír|Retira este evento|Obligatoria a más|Vuelve a comprobar|El jugador cristiano que controla al papa)"


def said(s, lang=LANG):
    d = DICS[lang]
    return d.get(s) or d.get(re.sub(r"\s+", " ", s).strip())


def paragraphs(n):
    """The card's text, a list of paragraphs; fails on any line the dictionary lacks."""
    if str(n) in M["text"]:
        return M["text"][str(n)]
    out = []
    for p in re.split(r"\n\s*\n", CAT[n]["description"]):
        p = p.strip()
        if not p or re.match(r"\*\d ?CP", p):
            continue
        for q in [p] if said(p) and not re.search(r"\n\s*\*", p) else p.split("\n"):
            if re.match(r"\s*\*\d ?CP", q):
                continue
            t = said(q.strip())
            assert t, (n, q)
            if LANG == "zh" and re.match(RED, said(q.strip(), "es") or ""):
                t = "RED" + t
            out.append(t)
    return out


def html_zh(n):
    out = []
    for p in paragraphs(n):
        if p.strip(" 。") == "或":
            out.append("<p class='or'>－或－</p>"); continue
        if p.startswith("RED"):
            for q in re.split(r"(?<=。)|(?<=；)", p[3:]):                # a sentence a line; a long one breaks at its comma
                q = q.rstrip("。；")
                if len(q) > 21 and "，" in q:
                    q = "，<br>".join(q.rsplit("，", 1))
                if q:
                    out.append(f"<p class='red'>{q}</p>")
            continue
        p = re.sub(r"。或者，", "。\n－或－\n", p)
        for b in M["breaks"].get(str(n), []):
            assert b in p or any(b in x for x in paragraphs(n)), (n, b)
            p = p.replace(b, "\n" + b).lstrip("\n")
        for q in p.split("\n"):
            if q == "－或－":
                out.append("<p class='or'>－或－</p>"); continue
            if re.search(r"(?<!。)[\w）”]$", q) and not re.match(r"(魅力|行政值)", q):
                q += "。"
            if re.match(r"(魅力|行政值)", q):
                q = q.rstrip("；。")
            q = re.sub(r"^((?:[^，。：]{1,8}诏书|魅力|行政值|亲近度|\w+里程碑|注)：)", r"<b>\1</b>", q)
            if n in (16, 17, 24):
                q = q.replace("对外战争", "<b>对外战争</b>")
            out.append(f"<p>{q}</p>")
    # a number and its unit stay on one line
    return re.sub(r"(\d|第) (?=CP|VP|\d|[\u4e00-\u9fff])", lambda m: m[1] + "\u00a0", "".join(out))


def html(n):
    if LANG == "zh":
        return html_zh(n)
    out = []
    for p in paragraphs(n):
        if p.strip(" .").upper() in ("O", "O BIEN"):
            out.append("<p class='or'>-O-</p>"); continue
        p = re.sub(r"\s*O BIEN, (\w)", lambda m: "\n-O-\n" + m[1].upper(), p)
        for q in p.split("\n"):
            if q == "-O-":
                out.append("<p class='or'>-O-</p>"); continue
            red = re.match(RED, q)
            if re.search(r"\w$", q) and not re.match(r"(Carisma|Administración|Afinidad)", q):
                q += "."
            if red:
                out.append(f"<p class='red'>{q.rstrip('.')}</p>"); continue
            for b in M["breaks"].get(str(n), []):
                assert b in q or any(b in x for x in paragraphs(n)), (n, b)
                q = re.sub(r"\s*" + re.escape(b), "\n" + b, q) if b in q and not q.startswith(b) else q
            for i in M["italic"].get(str(n), []):
                q = q.replace(i, f"<i>{i}</i>")
            q = re.sub(r"^((Afinidad|Carisma|Administración|Hitos \w+|Nota):)", r"<b>\1</b>", q)
            if n in (16, 17, 24):
                q = q.replace("guerra exterior", "<b>guerra exterior</b>")
            if re.match(r"<b>(Carisma|Administración)", q):
                q = q.rstrip(";.")
            if q == "Debe jugarse por sus PA.":
                q = f"<i>{q}</i>"
            out += [f"<p>{x}</p>" for x in q.split("\n")]
    s = re.sub(r"(\d|=) (?=PA|PV|\d|LdC)", lambda m: m[1] + "\u00a0", "".join(out))
    for i in M["italic"].get(str(n), []):
        assert f"<i>{i}</i>" in s, (n, i)
    return s


def words(n):
    """What a card's picture says: the test compares its mark, so a text changed later shows an old picture."""
    c = CAT.get(n) or {}
    return hashlib.sha256(json.dumps([M["title"].get(str(n)) or said(c["name"]), html(n), M["caption"].get(str(n))], ensure_ascii=False).encode()).hexdigest()[:12]


if __name__ == "__main__":
    print(json.dumps({str(n): words(n) for n in range(FIRST, 132)}))
