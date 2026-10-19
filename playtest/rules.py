"""Rules text for the agents: Here I Stand living rules + the PIP player aid.

The HIS rulebook is downloaded at start (public GMT PDF) and cached in the
output directory; the PIP player aid ships with this harness.
"""
from __future__ import annotations

import io
import os
import re

import httpx

AID_PATH = os.path.join(os.path.dirname(__file__), "rules", "pip_player_aid_v5_6.txt")


def _clean(text: str) -> str:
    text = text.replace("­", "")                      # soft hyphens
    text = re.sub(r"-\n(?=[a-z])", "", text)                # words split across lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def load_his_rules(url: str, cache_dir: str) -> str:
    cache = os.path.join(cache_dir, "his_rules.txt")
    if os.path.exists(url):                     # a local PDF or text file
        if url.lower().endswith(".txt"):
            with open(url, encoding="utf-8") as f:
                return _clean(f.read())
        with open(url, "rb") as f:
            from pypdf import PdfReader
            reader = PdfReader(f)
            return _clean("\n\n".join(f"[HIS rules p.{i}]\n" + (p.extract_text() or "") for i, p in enumerate(reader.pages, 1)))
    if os.path.exists(cache) and os.path.getsize(cache) > 10000:
        with open(cache, encoding="utf-8") as f:
            return f.read()
    from pypdf import PdfReader
    r = httpx.get(url, timeout=120, follow_redirects=True)
    r.raise_for_status()
    reader = PdfReader(io.BytesIO(r.content))
    pages = []
    for i, page in enumerate(reader.pages, start=1):
        pages.append(f"[HIS rules p.{i}]\n" + (page.extract_text() or ""))
    text = _clean("\n\n".join(pages))
    if len(text) < 20000:
        raise RuntimeError(f"HIS rules extraction looks wrong ({len(text)} chars)")
    os.makedirs(cache_dir, exist_ok=True)
    with open(cache, "w", encoding="utf-8") as f:
        f.write(text)
    return text


# HIS chapters PIP does not use: the aid replaces them with its own systems (or
# they are about 16th-century powers, the Reformation and the New World). Leaving
# them out shrinks the prefix every agent call re-reads by about a third.
_HIS_UNUSED = ("4. POWER CARDS", "18. THE REFORMATION", "20. THE NEW WORLD", "21. MAJOR POWERS",
               "22. MINOR POWERS", "23. VICTORY")
_HIS_CHAPTER = re.compile(r"^(\d{1,2})(?:\.0)?\.? [A-Z][A-Z ,&'V-]{4,}$")


def trim_his_rules(text: str) -> str:
    """Drop the table of contents and the HIS chapters PIP doesn't use, keeping
    a note of what was left out (so an agent knows the gap is deliberate)."""
    lines = text.split("\n")
    heads = [i for i, ln in enumerate(lines) if _HIS_CHAPTER.match(ln.strip())]
    start = next((i for i in heads if lines[i].strip().startswith("1. INTRODUCTION")), None)
    if start is None:
        return text                                   # unexpected layout: keep everything
    heads = [i for i in heads if i >= start]
    keep, dropped = [], []
    for k, i in enumerate(heads):
        j = heads[k + 1] if k + 1 < len(heads) else len(lines)
        title = lines[i].strip()
        if title.startswith(_HIS_UNUSED):
            dropped.append(title.title())
            # The last chapter runs into the back matter (record sheets): drop it all.
        else:
            keep.extend(lines[i:j])
    note = ("[Omitted here because PIP does not use them; the PIP aid covers their topics: "
            + "; ".join(dropped) + ".]")
    return note + "\n\n" + "\n".join(keep)


def load_pip_aid() -> str:
    with open(AID_PATH, encoding="utf-8") as f:
        return _clean(f.read())
