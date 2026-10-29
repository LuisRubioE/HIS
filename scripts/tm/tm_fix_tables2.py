#!/usr/bin/env python3
"""Tables Sheet 2, Resource Return Table: the 'Free Return of Resources' column
was printed as a copy of the 'Subject to Plunder' one. Rebuild it as the rules
(18.8) give it: 5-6 = 1 Arrives / 1 Eliminated / 1 Remains; 7-8 = 1 Arrives /
1 Remains / 1 Eliminated; 9+ = All Arrive. Only ink is moved: each line is
built from letters already on the sheet and laid on the cell's own paper."""
import sys
import numpy as np, cv2
from PIL import Image

def letters(g):
    loc = cv2.medianBlur(g.astype(np.uint8), 15).astype(np.float32)
    core = (g < 110).astype(np.uint8)
    near = cv2.dilate(core, np.ones((3, 3), np.uint8), iterations=1)
    return ((near & (g < loc - 12)) | core).astype(np.uint8)

def ink(a, box):
    """Ink of the text inside box, as a darkening ratio cropped to its extent."""
    x0, y0, x1, y1 = box
    c = a[y0:y1, x0:x1]; g = c.mean(2)
    m = letters(g)
    bg = cv2.inpaint(c.astype(np.uint8), cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=2) * 255, 4, cv2.INPAINT_TELEA).astype(np.float32)
    r = np.clip(c / np.maximum(bg, 1), 0, 1)
    soft = cv2.GaussianBlur(cv2.dilate(m, np.ones((3, 3), np.uint8)).astype(np.float32), (0, 0), 0.6)[..., None]
    r = 1 - np.clip(soft * 1.5, 0, 1) * (1 - r)
    ys, xs = np.where(m)
    return r[:, xs.min():xs.max() + 1], (x0 + xs.min(), x0 + xs.max())

def clear(a, box):
    x0, y0, x1, y1 = box
    c = a[y0:y1, x0:x1]; m = letters(c.mean(2))
    a[y0:y1, x0:x1] = cv2.inpaint(c.astype(np.uint8), cv2.dilate(m, np.ones((3, 3), np.uint8), iterations=2) * 255, 4, cv2.INPAINT_TELEA)

def lay(a, r, cx, y0):
    h, w = r.shape[:2]
    x = int(round(cx - w / 2))
    a[y0:y0 + h, x:x + w] *= r

def build(a, L):
    # line bands (y0, y1) in the Free column, and the column's x range
    FX = (337, 436)
    rows = {'p56': (824, 843), 'r56': (844, 863), 'a56': (864, 883),
            'p78': (884, 902), 'a78': (903, 922), 'r78': (923, 942), 'all9': (950, 969)}
    cx = (FX[0] + FX[1]) / 2
    A, _ = ink(a, (FX[0], rows['a56'][0], FX[1], rows['a56'][1]))        # "1 Arrives"
    R, rx = ink(a, (FX[0], rows['r56'][0], FX[1], rows['r56'][1]))       # "1 Remains"
    E, _ = ink(a, (600, 804, 705, 823))                                    # "Eliminated" (Caravan Blocked, 2-4)
    ALL, _ = ink(a, (455, rows['all9'][0], 540, rows['all9'][1]))         # "All Arrive" (Subject to Plunder, 9+)
    # "1 " = R's ink up to the gap after the digit
    colink = (1 - R).max(axis=(0, 2)) > 0.15
    gap_start = int(np.argmax(~colink[2:])) + 2                          # first blank column after the "1"
    gap_end = gap_start + int(np.argmax(colink[gap_start:]))
    one = R[:, :gap_start]
    space = np.ones((R.shape[0], gap_end - gap_start, 3), np.float32)
    h = max(one.shape[0], E.shape[0])
    pad = lambda x: np.vstack([x, np.ones((h - x.shape[0], x.shape[1], 3), np.float32)]) if x.shape[0] < h else x
    E1 = np.hstack([pad(one), pad(space), pad(E)])                        # "1 Eliminated"
    clear(a, (FX[0], 822, FX[1], 944)); clear(a, (FX[0], 948, FX[1], 971))
    plan = [('p56', A), ('r56', E1), ('a56', R), ('p78', A), ('a78', R), ('r78', E1), ('all9', ALL)]
    for key, ink_ in plan:
        y0, y1 = rows[key]
        lay(a, ink_, cx, y0 + max(0, (y1 - y0 - ink_.shape[0]) // 2))

if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    a = np.asarray(Image.open(src).convert('RGB')).astype(np.float32).copy()
    build(a, None)
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(dst, 'WEBP', quality=90, method=6)
