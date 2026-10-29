#!/usr/bin/env python3
"""Foix-Navarre track (TM board): the art prints "3 Political / 5 Military", the
rules (20.7) the other way round. Swap the words 'Political' and 'Military' on the Foix-Navarre track, moving
only the ink: each box keeps its own background (the words are lifted off by
inpainting, and the other box's ink is laid on as a darkening ratio)."""
import sys
import numpy as np, cv2
from PIL import Image
BANDS = ((4549, 393, 4645, 426), (4657, 393, 4743, 426))   # board units, inner word areas
def swap(im, k):
    a = np.asarray(im.convert('RGB')).astype(np.float32).copy()
    rects = [tuple(int(round(v * k)) for v in r) for r in BANDS]
    crops, bgs, inks = [], [], []
    for x0, y0, x1, y1 in rects:
        c = a[y0:y1, x0:x1]
        g = c.mean(2)
        loc = cv2.medianBlur(g.astype(np.uint8), 2 * max(3, round(6 * k)) + 1).astype(np.float32)
        # the letters' cores are near black (the paper's printed dots are only grey)
        core = (g < 95).astype(np.uint8)
        n, lab, st, _ = cv2.connectedComponentsWithStats(core)
        Hh = g.shape[0]
        keep = [i for i in range(1, n)
                if st[i, cv2.CC_STAT_AREA] >= 2 * k * k and st[i, cv2.CC_STAT_HEIGHT] < 0.95 * Hh
                and st[i, cv2.CC_STAT_TOP] > 0 and st[i, cv2.CC_STAT_TOP] + st[i, cv2.CC_STAT_HEIGHT] < Hh]
        core = np.isin(lab, keep).astype(np.uint8)
        # grow each letter over its anti-aliased edge, and no further
        near = cv2.dilate(core, np.ones((3, 3), np.uint8), iterations=max(1, round(1.5 * k)))
        letters = (near & (g < loc - 10)).astype(np.uint8) | core
        mask = cv2.dilate(letters, np.ones((3, 3), np.uint8), iterations=max(1, round(1.5 * k)))
        bg = cv2.inpaint(c.astype(np.uint8), mask * 255, max(3, round(5 * k)), cv2.INPAINT_TELEA).astype(np.float32)
        bg = cv2.GaussianBlur(bg, (0, 0), 0.6 * k + 0.4)
        ratio = np.clip(c / np.maximum(bg, 1), 0, 1)
        # only the letters travel, not the paper's texture around them
        soft = cv2.GaussianBlur(cv2.dilate(letters, np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), 0.5 * k + 0.3)[..., None]
        ratio = 1 - np.clip(soft * 1.5, 0, 1) * (1 - ratio)
        crops.append(c); bgs.append(bg); inks.append((ratio, mask))
    for i, j in ((0, 1), (1, 0)):
        x0, y0, x1, y1 = rects[i]
        ratio, mask = inks[j]
        # centre the other box's word in this box, by the extent of its ink
        cols = np.where(mask.any(0))[0]; rows = np.where(mask.any(1))[0]
        r = ratio[:, cols[0]:cols[-1] + 1]
        H, W = bgs[i].shape[:2]
        room = W - max(2, round(3 * k))
        if r.shape[1] > room:   # a word a little wider than this box: narrow it to fit
            r = cv2.resize(r, (room, r.shape[0]), interpolation=cv2.INTER_AREA)
        out = bgs[i].copy()
        ox = max(0, (W - r.shape[1]) // 2)
        w = min(r.shape[1], W)
        h = min(r.shape[0], H)
        out[:h, ox:ox + w] *= r[:h, :w]
        a[y0:y1, x0:x1] = out
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
if __name__ == '__main__':
    src, dst, width, q = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
    swap(Image.open(src), width / 5595).save(dst, 'WEBP', quality=q, method=5)
