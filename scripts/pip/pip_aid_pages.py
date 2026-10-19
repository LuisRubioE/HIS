"""Render the PIP Player Aid PDF into per-page WebP images for CASTLE's
"Player's Aid" tab (phones can't show an inline PDF; images scroll anywhere).

    python scripts/pip/pip_aid_pages.py frontend/castle/static/docs/PIP_Player_Aid_v5_6.pdf

Needs PyMuPDF and Pillow. Writes frontend/castle/static/img/pip-aid/pNN.webp.
"""
import io
import os
import sys

import pymupdf
from PIL import Image

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "castle", "static", "img", "pip-aid")


def main(pdf: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    doc = pymupdf.open(pdf)
    for i, page in enumerate(doc, 1):
        pix = page.get_pixmap(dpi=144)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        img.save(os.path.join(OUT, f"p{i:02d}.webp"), "WEBP", quality=82, method=6)
    print(f"{len(doc)} pages -> {os.path.abspath(OUT)}")


if __name__ == "__main__":
    main(sys.argv[1])
