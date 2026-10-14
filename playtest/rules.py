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


def load_pip_aid() -> str:
    with open(AID_PATH, encoding="utf-8") as f:
        return _clean(f.read())
