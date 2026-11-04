# SPDX-License-Identifier: GPL-3.0-or-later
# VecBake -- Copyright (C) 2026 Abbas Alshalchi
"""One frame of the occlusion pass, in a module that imports nothing but numpy.

`parallel.py` runs this in worker processes, which load it straight from its
file. It must stay free of the add-on's other modules: a relative import here
would need the add-on to exist as a package in the worker, and it does not.
`occlude.py` has the rest of the pass and the reasoning behind it.
"""

from __future__ import annotations

import numpy as np


def _inside(px, py, xs, ys):
    """Even-odd point-in-polygon, vectorised over the sample points.

    Handles the concave outlines a merged fill or a thinned face can produce;
    a half-plane test would be faster but only correct for convex ones.
    """
    inside = np.zeros(px.shape, dtype=bool)
    n = len(xs)
    j = n - 1
    for i in range(n):
        yi, yj = ys[i], ys[j]
        straddles = (yi > py) != (yj > py)
        if straddles.any():
            dy = yj - yi
            # `straddles` is already false for a horizontal edge, so this only
            # guards the division itself
            dy = dy if dy != 0.0 else 1e-30
            cut = (xs[j] - xs[i]) * (py - yi) / dy + xs[i]
            inside ^= straddles & (px < cut)
        j = i
    return inside


def frame_coverage(live, grid):
    """Walk one frame's fills near to far. Returns (keys that showed, hidden).

    `live` is `(key, vis, geo)` per visible fill, **already sorted nearest
    first** -- the sort needs the depth slots, which stay in the baker.

    Split out of `apply` so it can run in a worker: every frame's answer
    depends only on that frame, and the two counters `apply` keeps are a union
    and a sum over frames. Nothing here touches a slot, which is what makes it
    safe to run somewhere the slots do not exist. See parallel.py.
    """
    gw, gh, cw, chh = grid["gw"], grid["gh"], grid["cw"], grid["ch"]
    cx = (np.arange(gw) + 0.5) * cw
    cy = (np.arange(gh) + 0.5) * chh

    cover = np.zeros((gh, gw), dtype=bool)
    full = False
    seen = []
    hidden = 0

    for key, vis, v, is_stroke in live:
        if not v:
            seen.append(key)                  # no geometry to judge -- keep it
            continue
        xs = np.asarray(v[0::2], dtype=np.float64)
        ys = np.asarray(v[1::2], dtype=np.float64)

        if is_stroke:
            if full or _stroke_buried(xs, ys, cover, cw, chh, gw, gh):
                hidden += 1
            else:
                seen.append(key)
            continue                          # a stroke never marks coverage

        x0 = max(0, int(np.floor(xs.min() / cw)))
        x1 = min(gw, int(np.ceil(xs.max() / cw)))
        y0 = max(0, int(np.floor(ys.min() / chh)))
        y1 = min(gh, int(np.ceil(ys.max() / chh)))
        if x1 <= x0 or y1 <= y0:
            # Outside the canvas, which is Cull Offscreen's decision, not
            # this one. It deliberately keeps a margin so geometry crossing
            # the frame edge still draws; counting these as hidden would
            # overrule that and pop things at the border.
            seen.append(key)
            continue

        block = cover[y0:y1, x0:x1]           # a view, so |= writes through

        # Two early outs, and they are the whole reason this is affordable
        # on a dense scene. Once the near geometry has filled the grid,
        # everything behind it costs one bounding box test and no polygon
        # work at all.
        if full or block.all():
            hidden += 1
            continue

        gx, gy = np.meshgrid(cx[x0:x1], cy[y0:y1])
        hit = _inside(gx.ravel(), gy.ravel(), xs, ys).reshape(gy.shape)
        if not hit.any():
            seen.append(key)                  # thinner than one cell -- keep it
            continue

        if not (hit & ~block).any():
            hidden += 1
            continue

        seen.append(key)
        if vis >= 0.999:                      # only an opaque fill hides things
            block |= hit
            if cover.all():
                full = True

    return seen, hidden


def _stroke_buried(xs, ys, cover, cw, ch, gw, gh, step=0.5):
    """Is every point along this polyline under covered grid, with a margin?

    Walked as points rather than filled as an area, because a stroke has no
    interior -- the question is which cells the line passes through. Samples sit
    half a cell apart so a segment cannot skip over one.

    The margin is the point of it. `cover` marks a cell when a fill contained
    its centre, so a cell straddling a fill's own boundary reads as fully
    covered when it is partly paper. Strokes run along boundaries, so testing
    the bare cell would cull the outlines of things standing in front of a
    larger shape. Requiring the four neighbours as well pulls the test one cell
    back from every coverage edge; anything outside falls out as visible.
    """
    for i in range(len(xs) - 1):
        x0, y0, x1, y1 = xs[i], ys[i], xs[i + 1], ys[i + 1]
        span = max(abs(x1 - x0) / cw, abs(y1 - y0) / ch)
        n = max(1, int(np.ceil(span / step)))
        for k in range(n + 1):
            u = k / n
            gx = int((x0 + (x1 - x0) * u) / cw)
            gy = int((y0 + (y1 - y0) * u) / ch)
            if gx < 0 or gy < 0 or gx >= gw or gy >= gh:
                return False                  # off the grid: not evidence of cover
            if not cover[gy, gx]:
                return False
            # the margin: one cell back from any coverage edge
            if (gx == 0 or gy == 0 or gx == gw - 1 or gy == gh - 1
                    or not cover[gy, gx - 1] or not cover[gy, gx + 1]
                    or not cover[gy - 1, gx] or not cover[gy + 1, gx]):
                return False
    return True
