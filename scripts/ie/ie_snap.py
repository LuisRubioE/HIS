"""Find a space token on the IE map art around an approximate centre.

The token is the region of the colour found at a few points around the
centre (where the leather shows between the flag and the rim), with thin
strokes (connection lines touching it) cut away and the flags filled in.
Of the candidates, the fullest plausible one wins."""
import numpy as np
from scipy import ndimage as ndi


def lab(a):
    a = a / 255.0
    a = np.where(a > 0.04045, ((a + 0.055) / 1.055) ** 2.4, a / 12.92)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = a @ M.T / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


SEEDS = [(-45, 45), (45, 45), (-45, -45), (45, -45), (0, 55), (-55, 0), (55, 0), (0, -55), (0, 0)]


def snap(img, cx, cy, win=170, tols=(12, 16, 22, 28, 36, 44), smooth=5):
    best = None
    H, W = img.shape[:2]
    x0, y0 = max(0, cx - win), max(0, cy - win)
    sub = ndi.uniform_filter(img[y0:min(H, cy + win), x0:min(W, cx + win)].astype(float), (smooth, smooth, 1))
    L = lab(sub)
    for tol in tols:
        for dx, dy in SEEDS:
            sx, sy = cx - x0 + dx, cy - y0 + dy
            if not (0 <= sx < L.shape[1] and 0 <= sy < L.shape[0]):
                continue
            m = np.linalg.norm(L - L[sy, sx], axis=-1) < tol
            m = ndi.binary_opening(m, iterations=7)            # cut the lines that touch the token
            m = ndi.binary_fill_holes(ndi.binary_closing(m, iterations=6))
            lbl, _ = ndi.label(m)
            k = lbl[sy, sx]
            if not k:
                continue
            ys, xs = np.nonzero(lbl == k)
            w, h = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
            if not (110 <= w <= 230 and 100 <= h <= 235) or not (0.7 <= w / h <= 1.45):
                continue
            if xs.min() == 0 or ys.min() == 0 or xs.max() == L.shape[1] - 1 or ys.max() == L.shape[0] - 1:
                continue
            ratio = len(xs) / (w * h)
            score = len(xs) * ratio
            if best is None or score > best['score']:
                best = {'x0': int(xs.min() + x0), 'y0': int(ys.min() + y0), 'w': int(w), 'h': int(h),
                        'ratio': round(float(ratio), 3), 'tol': tol, 'score': float(score)}
    return best
