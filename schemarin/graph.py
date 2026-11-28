"""graph.py — GraphView: Barnes-Hut force layout (background thread) + minimap + tag filter"""
from __future__ import annotations

import json
import math
import random
import threading
import time
from collections import deque
from pathlib import Path

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import events, work
from textual.binding import Binding
from textual.geometry import Region
from textual.message import Message
from textual.reactive import reactive
from textual.strip import Strip
from textual.widget import Widget
from textual.worker import get_current_worker

try:
    from schemarin.model import TYPES, Vault
    from schemarin.text_utils import split_graphemes as _split_graphemes, truncate_cells
except ImportError:
    from model import TYPES, Vault
    from text_utils import split_graphemes as _split_graphemes, truncate_cells

try:
    import numpy as np
    from scipy.spatial import cKDTree
    HAVE_NP = True
except ImportError:
    np = None
    cKDTree = None
    HAVE_NP = False

BRAILLE = ((0x01, 0x08), (0x02, 0x10), (0x04, 0x20), (0x40, 0x80))
BRAILLE_CHARS = tuple(chr(0x2800 | i) for i in range(256))
if HAVE_NP:
    BRAILLE_NP = np.array(BRAILLE, dtype=np.uint8)
WEIGHT_STEPS = tuple(round(i * 0.1, 1) for i in range(11))
MINI_W, MINI_H = 28, 9          # ขนาด minimap รวมกรอบ (ตัวอักษร)
EDGE_BUDGET = 1200              # วาดเส้นในจอได้สูงสุดเท่านี้ (weight สูงก่อน)
MAX_DEPTH = 20                  # กัน quadtree ลึกไม่สิ้นสุดเมื่อจุดซ้อนกัน


def _clear_wide_overlap(row: list[tuple[str, Style | None]], col: int, width: int, span: int = 1) -> None:
    """Neutralize orphaned halves of 2-cell (CJK/wide) glyphs before overwriting `row[col : col + span]`."""
    if 0 < col < width and row[col][0] == "":
        row[col - 1] = (" ", None)
    tail = col + span
    if 0 <= tail < width and row[tail][0] == "":
        row[tail] = (" ", None)

PALETTES = {
    True: dict(  # dark
        fg="#E6E8EE", muted="#7A8194", disabled="#3A4050",
        edge_weak="#262B36", edge="#363D4D", edge_strong="#5A6480",
        primary="#8B9CFF", accent="#7CE0C3", warn="#E5C07B", error="#F07178",
        bg="#0F1115", surface="#161921", view="#222836",
    ),
    False: dict(  # light
        fg="#1C1D21", muted="#7A7D85", disabled="#C8C9CC",
        edge_weak="#E6E7EA", edge="#CDCFD5", edge_strong="#959AA6",
        primary="#4F5BD5", accent="#0E9F7E", warn="#B7791F", error="#D64550",
        bg="#FAFAF9", surface="#FFFFFF", view="#E8EBF3",
    ),
}


# ══ Barnes-Hut quadtree ══════════════════════════════════════════════════════
class _Cell:
    __slots__ = ("cx", "cy", "half", "mass", "sx", "sy", "body", "bx", "by", "kids")

    def __init__(self, cx: float, cy: float, half: float) -> None:
        self.cx, self.cy, self.half = cx, cy, half
        self.mass, self.sx, self.sy = 0, 0.0, 0.0
        self.body, self.bx, self.by = -1, 0.0, 0.0   # body: -1 ว่าง/ภายใน, -2 leaf รวมหลายจุด
        self.kids: list[_Cell] | None = None


def _insert(cell: _Cell, i: int, x: float, y: float) -> None:
    depth = 0
    while True:
        cell.mass += 1
        cell.sx += x
        cell.sy += y
        kids = cell.kids
        if kids is None:
            if cell.mass == 1:                      # cell ว่าง → วางจุดลงตรงนี้
                cell.body, cell.bx, cell.by = i, x, y
                return
            if depth >= MAX_DEPTH:                  # จุดซ้อนกันมาก → รวมเป็นก้อนเดียว
                cell.body = -2
                return
            h = cell.half / 2                       # แตกเป็น 4 ส่วน แล้วย้ายจุดเดิมลงไป
            kids = cell.kids = [
                _Cell(cell.cx - h, cell.cy - h, h), _Cell(cell.cx + h, cell.cy - h, h),
                _Cell(cell.cx - h, cell.cy + h, h), _Cell(cell.cx + h, cell.cy + h, h),
            ]
            if cell.body >= 0:
                k = kids[(cell.bx >= cell.cx) + 2 * (cell.by >= cell.cy)]
                k.mass, k.sx, k.sy = 1, cell.bx, cell.by
                k.body, k.bx, k.by = cell.body, cell.bx, cell.by
            cell.body = -1
        cell = kids[(x >= cell.cx) + 2 * (y >= cell.cy)]
        depth += 1


def _build_tree(xs: list[float], ys: list[float]) -> _Cell:
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    root = _Cell((x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) / 2 + 1)
    for i in range(len(xs)):
        _insert(root, i, xs[i], ys[i])
    return root


def _clip(x0: float, y0: float, x1: float, y1: float, W: int, H: int):
    """Liang-Barsky: ตัดเส้นให้เหลือเฉพาะส่วนที่อยู่ในกรอบ [0,W)×[0,H)"""
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x0), (dx, W - 1 - x0), (-dy, y0), (dy, H - 1 - y0)):
        if p == 0:
            if q < 0:
                return None
            continue
        r = q / p
        if p < 0:
            if r > t1:
                return None
            if r > t0:
                t0 = r
        else:
            if r < t0:
                return None
            if r < t1:
                t1 = r
    return x0 + t0 * dx, y0 + t0 * dy, x0 + t1 * dx, y0 + t1 * dy


class ForceLayout:
    """Fruchterman-Reingold + Barnes-Hut — weight สูง = สปริงแข็ง"""

    def __init__(self, nodes, edges, weights=None, init=None, jitter: float = 0.0,
                 ideal: float = 16.0, theta: float = 0.9, seed: int = 7) -> None:
        self.nodes = list(nodes)
        idx = {n: i for i, n in enumerate(self.nodes)}
        weights = weights or {}
        self.springs = [(idx[a], idx[b], 0.3 + weights.get((a, b), 1.0))
                        for a, b in edges if a in idx and b in idx]
        n = len(self.nodes)
        rng = random.Random(seed)
        self.k = ideal
        self.theta2 = theta * theta
        self.spread = ideal * math.sqrt(max(n, 1))
        if init:
            self.xs = [init.get(v, (0.0, 0.0))[0] + rng.uniform(-jitter, jitter) for v in self.nodes]
            self.ys = [init.get(v, (0.0, 0.0))[1] + rng.uniform(-jitter, jitter) for v in self.nodes]
            has_ratio = sum(1 for v in self.nodes if v in init) / max(n, 1)
            self.temp = min(1.0, self.spread / 20) if (has_ratio >= 0.8 and jitter == 0.0) else (self.spread / 8 if not jitter else self.spread / 2)
        else:
            self.xs = [rng.uniform(-self.spread, self.spread) for _ in self.nodes]
            self.ys = [rng.uniform(-self.spread, self.spread) for _ in self.nodes]
            self.temp = self.spread / 2
        self.cooling = 0.96 if n <= 300 else 0.94 if n <= 1500 else 0.92
        self.steps = 0

    @property
    def settled(self) -> bool:
        return self.temp < 0.3 or self.steps > 600

    def snapshot(self) -> dict[str, tuple[float, float]]:
        return dict(zip(self.nodes, zip(self.xs, self.ys)))

    def step(self) -> None:
        xs, ys = self.xs, self.ys
        n = len(xs)
        if not n:
            self.temp = 0.0
            return
        k, k2, theta2 = self.k, self.k * self.k, self.theta2
        root = _build_tree(xs, ys)
        fx, fy = [0.0] * n, [0.0] * n

        # แรงผลัก: Barnes-Hut — กลุ่มที่อยู่ไกลพอ (size/d < θ) คิดเป็นจุดเดียว
        for i in range(n):
            x, y = xs[i], ys[i]
            ax = ay = 0.0
            stack = [root]
            pop, push = stack.pop, stack.extend
            while stack:
                c = pop()
                m = c.mass
                if not m:
                    continue
                dx, dy = x - c.sx / m, y - c.sy / m
                d2 = dx * dx + dy * dy
                kids = c.kids
                if kids is None:
                    if c.body == i:
                        continue
                else:
                    size = c.half * 2
                    if size * size > theta2 * d2:
                        push(kids)
                        continue
                if d2 < 0.01:
                    dx, d2 = (0.1 if i & 1 else -0.1), 0.01
                f = k2 * m / d2
                ax += dx * f
                ay += dy * f
            fx[i], fy[i] = ax, ay

        # แรงดึงตามเส้น (คูณ weight)
        for a, b, wt in self.springs:
            dx, dy = xs[a] - xs[b], ys[a] - ys[b]
            f = (math.hypot(dx, dy) or 0.01) / k * wt
            fx[a] -= dx * f; fy[a] -= dy * f
            fx[b] += dx * f; fy[b] += dy * f

        # gravity + จำกัดระยะด้วย temperature
        t = self.temp
        for i in range(n):
            dx, dy = fx[i] - xs[i] * 0.05, fy[i] - ys[i] * 0.05
            mag = math.hypot(dx, dy)
            if mag > t:
                s = t / mag
                dx *= s
                dy *= s
            xs[i] += dx
            ys[i] += dy
        self.temp *= self.cooling
        self.steps += 1


# ══ NumPy + SciPy KD-tree vectorized layout & edge rasterizer ════════════════
class NumpyForceLayout:
    """FR layout: near-field exact (KD-tree) + far-field grid centroid — vectorized"""
    GRID = 24

    def __init__(self, nodes, edges, weights=None, init=None, jitter: float = 0.0,
                 ideal: float = 16.0, seed: int = 7, **_) -> None:
        self.nodes = list(nodes)
        idx = {n: i for i, n in enumerate(self.nodes)}
        weights = weights or {}
        sp = [(idx[a], idx[b], 0.3 + weights.get((a, b), 1.0))
              for a, b in edges if a in idx and b in idx]
        self.si = np.array([s[0] for s in sp], dtype=np.int64)
        self.sj = np.array([s[1] for s in sp], dtype=np.int64)
        self.sw = np.array([s[2] for s in sp], dtype=float)
        n = len(self.nodes)
        rng = random.Random(seed)
        self.k = ideal
        self.R = 4.0 * ideal
        self.spread = ideal * math.sqrt(max(n, 1))
        if init:
            pts = [(init.get(v, (0.0, 0.0))[0] + rng.uniform(-jitter, jitter),
                    init.get(v, (0.0, 0.0))[1] + rng.uniform(-jitter, jitter)) for v in self.nodes]
            has_ratio = sum(1 for v in self.nodes if v in init) / max(n, 1)
            self.temp = min(1.0, self.spread / 20) if (has_ratio >= 0.8 and jitter == 0.0) else (self.spread / 8 if not jitter else self.spread / 2)
        else:
            pts = [(rng.uniform(-self.spread, self.spread),
                    rng.uniform(-self.spread, self.spread)) for _ in self.nodes]
            self.temp = self.spread / 2
        self.P = np.array(pts, dtype=float).reshape(n, 2)
        self.cooling = 0.96 if n <= 300 else 0.94 if n <= 1500 else 0.92
        self.steps = 0

    @property
    def settled(self) -> bool:
        return self.temp < 0.3 or self.steps > 600

    def snapshot(self) -> dict[str, tuple[float, float]]:
        return dict(zip(self.nodes, map(tuple, self.P.tolist())))

    @classmethod
    def _repulse(cls, P: np.ndarray, k: float, R: float) -> np.ndarray:
        G = cls.GRID
        k2 = k * k
        F = np.zeros_like(P)
        if len(P) <= 1:
            return F
        pr = cKDTree(P).query_pairs(R, output_type="ndarray")
        if len(pr):
            i, j = pr[:, 0], pr[:, 1]
            d = P[i] - P[j]
            d2 = (d * d).sum(1)
            zero = d2 < 0.01
            if zero.any():
                d[zero, 0] = np.where(i[zero] & 1, 0.1, -0.1)
                d2 = np.maximum(d2, 0.01)
            f = d * (k2 / d2)[:, None]
            np.add.at(F, i, f)
            np.subtract.at(F, j, f)

        lo, hi = P.min(0), P.max(0)
        span = float((hi - lo).max())
        if span > 1e-6:
            cell = span / G + 1e-9
            ij = np.minimum(((P - lo) / cell).astype(np.int64), G - 1)
            cid = ij[:, 0] * G + ij[:, 1]
            m = np.bincount(cid, minlength=G * G).astype(float)
            sx = np.bincount(cid, P[:, 0], G * G)
            sy = np.bincount(cid, P[:, 1], G * G)
            nz = m > 0
            C = np.stack([sx[nz] / m[nz], sy[nz] / m[nz]], 1)
            M = m[nz]
            d = P[:, None, :] - C[None, :, :]
            d2 = (d * d).sum(2)
            r_far = max(R, cell * 0.75)
            far = d2 > (r_far * r_far)
            w = np.where(far, k2 * M[None, :] / np.maximum(d2, 0.01), 0.0)
            F += (d * w[:, :, None]).sum(1)
        return F

    def step(self) -> None:
        P, k = self.P, self.k
        if not len(P):
            self.temp = 0.0
            return
        F = self._repulse(P, k, self.R)
        if self.si.size:
            d = P[self.si] - P[self.sj]
            f = d * (np.hypot(d[:, 0], d[:, 1]) / k * self.sw)[:, None]
            np.subtract.at(F, self.si, f)
            np.add.at(F, self.sj, f)
        F -= P * 0.05
        mag = np.hypot(F[:, 0], F[:, 1])
        s = np.minimum(1.0, self.temp / np.maximum(mag, 1e-9))
        P += F * s[:, None]
        self.temp *= self.cooling
        self.steps += 1


def make_layout(*args, **kwargs) -> ForceLayout | NumpyForceLayout:
    return NumpyForceLayout(*args, **kwargs) if HAVE_NP else ForceLayout(*args, **kwargs)


def _clip_np(A: np.ndarray, B: np.ndarray, W: int, H: int):
    """Liang-Barsky แบบ vectorized สำหรับตัดเส้นให้อยู่ในกรอบ [0, W-1] × [0, H-1]"""
    d = B - A
    dx, dy = d[:, 0], d[:, 1]
    x0, y0 = A[:, 0], A[:, 1]
    t0 = np.zeros(len(A), dtype=float)
    t1 = np.ones(len(A), dtype=float)
    keep = np.ones(len(A), dtype=bool)
    for p, q in ((-dx, x0), (dx, (W - 1) - x0), (-dy, y0), (dy, (H - 1) - y0)):
        parallel = p == 0
        keep &= ~(parallel & (q < 0))
        safe_p = np.where(parallel, 1.0, p)
        r = q / safe_p
        t0 = np.where((p < 0) & (r > t0), r, t0)
        t1 = np.where((p > 0) & (r < t1), r, t1)
    keep &= t0 <= t1
    idx = np.flatnonzero(keep)
    if not idx.size:
        return A[:0], B[:0], idx
    t0k, t1k = t0[idx, None], t1[idx, None]
    Ak, dk = A[idx], d[idx]
    return Ak + t0k * dk, Ak + t1k * dk, idx


def _raster_edges(edges: list, w: int, h: int) -> tuple[list[list[int]], list[list[int]]]:
    """วาดเส้นทั้งหมดลง subpixel canvas ด้วย NumPy แล้ว pack เป็น braille"""
    W, H = 2 * w, 4 * h
    if not edges:
        return [[0] * w for _ in range(h)], [[0] * w for _ in range(h)]
    pts_arr = np.array([(pa[0], pa[1], pb[0], pb[1]) for _, pa, pb, _ in edges], dtype=float)
    levels = np.array([4 if touches else 3 if wt >= 0.75 else 2 if wt >= 0.4 else 1
                       for wt, _, _, touches in edges], dtype=np.uint8)
    dotted = np.array([wt < 0.4 for wt, _, _, _ in edges], dtype=bool)

    A, B, idx = _clip_np(pts_arr[:, :2], pts_arr[:, 2:], W, H)
    if not idx.size:
        return [[0] * w for _ in range(h)], [[0] * w for _ in range(h)]

    levels = levels[idx]
    dotted = dotted[idx]
    D = B - A
    steps = np.maximum(np.maximum(np.abs(D[:, 0]), np.abs(D[:, 1])).astype(np.int64), 1)
    counts = steps + 1

    rep = np.repeat(np.arange(len(idx)), counts)
    starts = np.repeat(np.cumsum(counts) - counts, counts)
    i = np.arange(rep.size) - starts
    t = i / steps[rep]

    x = (A[rep, 0] + D[rep, 0] * t).astype(np.int64)
    y = (A[rep, 1] + D[rep, 1] * t).astype(np.int64)

    ok = (x >= 0) & (x < W) & (y >= 0) & (y < H)
    if dotted.any():
        ok &= ~(dotted[rep] & (((i // 3) & 1) == 1))

    x, y, lv = x[ok], y[ok], levels[rep][ok]
    sub = np.zeros((H, W), dtype=np.uint8)
    sub[y, x] = 1
    sl = np.zeros((H, W), dtype=np.uint8)
    sl[y, x] = lv

    bits = np.zeros((h, w), dtype=np.uint8)
    for dy in range(4):
        for dx in range(2):
            bits |= sub[dy::4, dx::2] * BRAILLE_NP[dy, dx]
    lvl = sl.reshape(h, 4, w, 2).max(axis=(1, 3))
    return bits.tolist(), lvl.tolist()


# ══ Layout Cache ════════════════════════════════════════════════════════════
def _cache_path(vault: Vault) -> Path | None:
    if vault.root is None:
        return None
    p_new = vault.root / ".schemarin" / "layout.json"
    p_old = vault.root / ".vault" / "layout.json"
    if not p_new.exists() and p_old.exists():
        return p_old
    return p_new


def _load_layout_cache(vault: Vault) -> dict[str, tuple[float, float]] | None:
    path = _cache_path(vault)
    if not path or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and "positions" in data:
            raw = data["positions"]
            res = {}
            for k, pt in raw.items():
                if isinstance(pt, (list, tuple)) and len(pt) == 2:
                    res[k] = (float(pt[0]), float(pt[1]))
            return res if res else None
    except Exception:
        pass
    return None


def _save_layout_cache(vault: Vault, pos: dict[str, tuple[float, float]]) -> None:
    path = _cache_path(vault)
    if not path or not pos:
        return
    try:
        from schemarin.history import _atomic_write_json

        data = {
            "version": 1,
            "positions": {k: [round(x, 2), round(y, 2)] for k, (x, y) in pos.items()}
        }
        _atomic_write_json(path, data)
    except Exception:
        pass


# ══ Widget ═══════════════════════════════════════════════════════════════════
class GraphView(Widget, can_focus=True):
    ALLOW_SELECT = False
    DEFAULT_CSS = "GraphView { width: 1fr; height: 1fr; }"

    BINDINGS = [
        Binding("enter", "open", "Open Note"),
        Binding("space", "dive", "Center / Dive"),
        Binding("left", "nav_direction(-1, 0)", "Select Left"),
        Binding("right", "nav_direction(1, 0)", "Select Right"),
        Binding("up", "nav_direction(0, -1)", "Select Up"),
        Binding("down", "nav_direction(0, 1)", "Select Down"),
    ]

    selected: reactive[str | None] = reactive(None)
    focus_mode = reactive(False)
    depth = reactive(2)
    min_weight = reactive(0.0)
    show_labels = reactive(True)
    show_weights = reactive(True)
    show_orphans = reactive(True)
    show_minimap = reactive(True)
    show_debug = reactive(False)
    tag_filter: reactive[frozenset] = reactive(frozenset())
    query_text = reactive("")
    color_by = reactive("type")

    class StateChanged(Message):
        def __init__(self, graph: "GraphView") -> None:
            self.graph = graph
            super().__init__()

    class NodeOpened(Message):
        def __init__(self, node_id: str) -> None:
            self.node_id = node_id
            super().__init__()

    def __init__(self, vault: Vault, **kwargs) -> None:
        super().__init__(**kwargs)
        self.vault = vault
        self.cam = [0.0, 0.0]
        self.zoom = 1.0
        self.anchor: str | None = None
        self._auto_fit = True
        self._screen_pos: dict[str, tuple[int, int]] = {}
        self._mini: tuple | None = None
        self._drag_start: tuple[int, int] | None = None
        self._drag_cam_start: list[float] | None = None
        self._is_dragging: bool = False
        self._was_dragging: bool = False
        # state ที่ worker thread เขียน — ป้องกันด้วย lock + generation id
        self._lock = threading.Lock()
        self._gen = 0
        self._version = 0
        self._drawn = -1
        self._last_info = 0.0
        self._pos: dict[str, tuple[float, float]] = {}
        self.forces: ForceLayout | None = None
        self._dirty = False
        self._last_strips: list[Strip] | None = None
        self._last_strips_size: tuple[int, int] = (0, 0)
        self.stats = dict(total=len(vault.notes), visible=0, step_ms=0.0, settled=False,
                          steps=0, elapsed=0.0, render_ms=0.0, edges=0, culled=0)

    # ── layout worker ────────────────────────────────────────────────────────
    def _start_layout(self, forces: ForceLayout, vault: Vault | None = None) -> None:
        target_vault = vault if vault is not None else self.vault
        with self._lock:
            self._gen += 1
            gen = self._gen
            self.forces = forces
            self._pos = forces.snapshot()
            self.stats.update(total=len(forces.nodes), step_ms=0.0, settled=False, steps=0, elapsed=0.0)
            self._version += 1
        self._layout_worker(forces, gen, target_vault)

    @work(thread=True, exclusive=True, group="graph-layout")
    def _layout_worker(self, forces: ForceLayout, gen: int, vault: Vault | None = None) -> None:
        target_vault = vault if vault is not None else self.vault
        worker = get_current_worker()
        t_start = time.perf_counter()
        batch = 3 if HAVE_NP else 1
        while not worker.is_cancelled:
            t0 = time.perf_counter()
            ran = 0
            for _ in range(batch):
                forces.step()
                ran += 1
                if forces.settled:
                    break
            ms = (time.perf_counter() - t0) * 1000 / ran
            snap, done = forces.snapshot(), forces.settled
            with self._lock:
                if gen != self._gen:
                    return
                self._pos = snap
                self.stats.update(step_ms=ms, settled=done, steps=forces.steps,
                                  elapsed=time.perf_counter() - t_start)
                self._version += 1
            if done:
                _save_layout_cache(target_vault, snap)
                return
            time.sleep(0.004)

    # ── lifecycle ────────────────────────────────────────────────────────────
    def _hub(self) -> str | None:
        nb, v = self.vault.neighbors, self.vault
        return max(nb, key=lambda n: sum(v.weight(n, m) for m in nb[n])) if nb else None

    def on_mount(self) -> None:
        self.anchor = self.selected = self._hub()
        v = self.vault
        cached = _load_layout_cache(v)
        self._start_layout(make_layout(v.notes, v.edges, v.weights, init=cached), vault=v)
        self.set_interval(1 / 20, self._tick)

    def set_vault(self, vault: Vault, reset: bool = False) -> None:
        prev_root = getattr(getattr(self, "vault", None), "root", None)
        should_reset = reset or getattr(vault, "root", None) != prev_root
        with self._lock:
            if should_reset:
                self._gen += 1
                self._pos = {}
                self.selected = None
                self.anchor = None
                self.focus_mode = False
                self._screen_pos.clear()
                self._mini = None
                self._last_strips = None
                self._last_strips_size = (0, 0)
                self.stats.update(visible=0, edges=0, culled=0)
            old = self._pos or _load_layout_cache(vault)
            self.vault = vault
        self._start_layout(make_layout(vault.notes, vault.edges, vault.weights, init=old), vault=vault)
        if self.selected not in vault.notes:
            self.anchor = self.selected = self._hub()
        elif self.anchor not in vault.notes:
            self.anchor = self.selected
        self._auto_fit = True

    def action_nav_direction(self, dx: int, dy: int) -> None:
        """Select the nearest visible node in arrow direction ``(dx, dy)``."""
        vis = [nid for nid in self._visible_nodes() if nid in self._pos]
        if not vis:
            self.action_pan(dx, dy)
            return
        if self.selected not in self._pos:
            self.selected = vis[0]
            self._ensure_visible(self.selected)
            self.refresh()
            return
        sx, sy = self._pos[self.selected]
        best: str | None = None
        best_score = float("inf")
        for nid in vis:
            if nid == self.selected:
                continue
            px, py = self._pos[nid]
            vx, vy = px - sx, py - sy
            proj = vx * dx + vy * dy
            if proj <= 1e-6:
                continue
            perp = abs(vx * (-dy) + vy * dx)
            score = proj + 2.5 * perp
            if score < best_score:
                best_score = score
                best = nid
        if best is not None:
            self.selected = best
            self._ensure_visible(best)
            self.refresh()
        elif len(vis) > 1:
            self.action_cycle(1 if (dx > 0 or dy > 0) else -1)
        else:
            self.action_pan(dx, dy)

    def _notify_state(self) -> None:
        self.post_message(self.StateChanged(self))

    def _schedule_notify(self) -> None:
        try:
            self.call_after_refresh(self._notify_state)
        except Exception:
            self._notify_state()

    def _tick(self) -> None:
        changed = self._version != self._drawn
        if not changed and not self._dirty:
            return
        self._drawn = self._version
        self._dirty = False
        if changed and self._auto_fit:
            self._fit()
        self.refresh()
        now = time.monotonic()
        if now - self._last_info > 0.5 or self.stats["settled"]:
            self._last_info = now
            self._schedule_notify()

    def on_resize(self) -> None:
        if self._auto_fit:
            self._fit()

    def _redraw(self, *_) -> None:
        self._dirty = True
        self.refresh()
        self._schedule_notify()

    watch_selected = watch_depth = watch_focus_mode = watch_min_weight = watch_color_by = _redraw
    watch_show_labels = watch_show_weights = watch_show_minimap = watch_has_focus = _redraw

    def _sync_toolbar_border(self, focused: bool | None = None) -> None:
        try:
            sync = getattr(self.app, "_sync_graph_toolbar_focus", None)
            if callable(sync):
                sync(focused=focused)
        except Exception:
            pass

    def on_focus(self, event: events.Focus) -> None:
        self._dirty = True
        self.refresh()
        self._sync_toolbar_border(focused=True)

    def on_blur(self, event: events.Blur) -> None:
        self._dirty = True
        self.refresh()
        self._sync_toolbar_border(focused=False)

    def _refit(self, *_) -> None:
        if self._auto_fit:
            self._fit()
        self._dirty = True
        self.refresh()
        self._schedule_notify()

    watch_tag_filter = watch_show_orphans = _refit

    # ── geometry ─────────────────────────────────────────────────────────────
    def _visible_nodes(self) -> list[str]:
        nb, notes, tf = self.vault.neighbors, self.vault.notes, self.tag_filter
        return [n for n in self._pos
                if n in notes and (self.show_orphans or nb[n]) and (not tf or notes[n].tags & tf)]

    def _near_nodes(self) -> set[str] | None:
        if not self.focus_mode or not self.selected:
            return None
        seen = {self.selected: 0}
        queue = deque([self.selected])
        while queue:
            cur = queue.popleft()
            if seen[cur] >= self.depth:
                continue
            for nxt in self.vault.neighbors[cur]:
                if nxt not in seen and self.vault.weight(cur, nxt) >= self.min_weight:
                    seen[nxt] = seen[cur] + 1
                    queue.append(nxt)
        return set(seen)

    def _fit(self) -> None:
        w, h = self.size.width, self.size.height
        nodes = self._visible_nodes()
        if not nodes or not w or not h:
            return
        pos = self._pos
        xs = [pos[n][0] for n in nodes]
        ys = [pos[n][1] for n in nodes]
        span_x, span_y = max(max(xs) - min(xs), 1), max(max(ys) - min(ys), 1)
        usable_w = max(2 * w - 68, 10)
        usable_h = max(4 * h - 24, 10)
        self.zoom = max(0.02, min(4.0, usable_w / span_x, usable_h / span_y))
        label_pad_world = 18.0 / self.zoom if self.show_labels else 0.0
        self.cam = [(min(xs) + max(xs)) / 2 + label_pad_world, (min(ys) + max(ys)) / 2]

    @staticmethod
    def _line(bits, lvl, p0, p1, level: int, dotted: bool, W: int, H: int) -> None:
        c = _clip(p0[0], p0[1], p1[0], p1[1], W, H)
        if c is None:
            return
        x0, y0, x1, y1 = c
        steps = int(max(abs(x1 - x0), abs(y1 - y0))) or 1     # ≤ ขนาดจอเสมอ
        dx, dy = (x1 - x0) / steps, (y1 - y0) / steps
        x, y = x0, y0
        for i in range(steps + 1):
            ix, iy = int(x), int(y)
            if 0 <= ix < W and 0 <= iy < H and not (dotted and (i // 3) % 2):
                cy, cx = iy >> 2, ix >> 1
                bits[cy][cx] |= BRAILLE[iy & 3][ix & 1]
                if level > lvl[cy][cx]:
                    lvl[cy][cx] = level
            x += dx
            y += dy

    # ── render ───────────────────────────────────────────────────────────────
    def _palette(self) -> dict[str, str]:
        theme = getattr(self.app, "current_theme", None)
        return PALETTES[getattr(theme, "dark", True)]

    def render(self) -> Text:
        t_render = time.perf_counter()
        w, h = self.size.width, self.size.height
        pos = self._pos
        pal = self._palette()
        if not w or not h or not pos:
            self._screen_pos.clear()
            self._mini = None
            self.stats.update(visible=0, edges=0, culled=0)
            base_bg = Style(bgcolor=pal["bg"])
            self._last_strips = [Strip.blank(w, style=base_bg)] * h if (w > 0 and h > 0) else []
            self._last_strips_size = (max(0, w), max(0, h))
            return Text("")
        st = {
            1: Style(color=pal["edge_weak"]), 2: Style(color=pal["edge"]),
            3: Style(color=pal["edge_strong"]), 4: Style(color=pal["accent"]),
            "sel": Style(color=pal["accent"], bold=True), "hub": Style(color=pal["primary"], bold=True),
            "node": Style(color=pal["muted"]), "dim": Style(color=pal["disabled"]),
            "label": Style(color=pal["muted"]), "hub_label": Style(color=pal["fg"]),
            "low": Style(color=pal["muted"], italic=True),
            "match": Style(color=pal["warn"], bold=True), "edge_label": Style(color=pal["disabled"]),
            "mini": Style(bgcolor=pal["surface"]),
            "mini_dot": Style(color=pal["muted"], bgcolor=pal["surface"]),
            "mini_view": Style(bgcolor=pal["view"]),
            "mini_view_dot": Style(color=pal["accent"], bgcolor=pal["view"]),
            "mini_border": Style(color=pal["accent"] if self.has_focus else pal["edge_strong"], bgcolor=pal["surface"]),
            "mini_sel": Style(color=pal["warn"], bold=True, bgcolor=pal["surface"]),
        }
        v, nb, sel = self.vault, self.vault.neighbors, self.selected
        near = self._near_nodes()
        visible = self._visible_nodes()
        zoom, (camx, camy) = self.zoom, self.cam
        pts = {n: ((pos[n][0] - camx) * zoom + w, (pos[n][1] - camy) * zoom + 2 * h) for n in visible}
        W2, H4 = 2 * w, 4 * h

        # 1) เลือกเส้นที่ต้องวาด: ตัดเส้นนอกจอทิ้งเร็ว ๆ แล้วใช้ budget ตาม weight
        must, rest = [], []
        for a, b in v.edges:
            pa, pb = pts.get(a), pts.get(b)
            if pa is None or pb is None:
                continue
            if (pa[0] < 0 and pb[0] < 0) or (pa[0] >= W2 and pb[0] >= W2) \
                    or (pa[1] < 0 and pb[1] < 0) or (pa[1] >= H4 and pb[1] >= H4):
                continue
            if near is not None and not (a in near and b in near):
                continue
            wt = v.weights.get((a, b), 1.0)
            if wt < self.min_weight:
                continue
            (must if (sel == a or sel == b) else rest).append((wt, pa, pb, sel == a or sel == b))
        culled = 0
        if len(rest) > EDGE_BUDGET:
            rest.sort(key=lambda e: -e[0])
            culled = len(rest) - EDGE_BUDGET
            rest = rest[:EDGE_BUDGET]
        rest.sort(key=lambda e: e[0])                    # วาด weight ต่ำก่อน สูงทับทีหลัง

        ordered_edges = rest + must                      # เส้นของ node ที่เลือกวาดทีหลังสุด → สีชนะ
        if HAVE_NP:
            bits, lvl = _raster_edges(ordered_edges, w, h)
        else:
            bits = [[0] * w for _ in range(h)]
            lvl = [[0] * w for _ in range(h)]
            for wt, pa, pb, touches in ordered_edges:
                level = 4 if touches else 3 if wt >= 0.75 else 2 if wt >= 0.4 else 1
                self._line(bits, lvl, pa, pb, level, wt < 0.4, W2, H4)

        bchars = BRAILLE_CHARS
        cells = [[(bchars[b], st[l]) if b else (" ", None)
                  for b, l in zip(brow, lrow)] for brow, lrow in zip(bits, lvl)]
        taken = [[False] * w for _ in range(h)]

        node_cells = {( int(px) // 2, int(py) // 4 ) for px, py in pts.values()}

        def put_text(x: int, y: int, text_or_parts: str | list[tuple[str, Style]], style: Style | None = None, force: bool = False) -> bool:
            if not (0 <= y < h) or x < 0 or x >= w:
                return False
            if isinstance(text_or_parts, str):
                parts = [(text_or_parts, style)]
            else:
                parts = text_or_parts

            total_clusters = []
            for t, s in parts:
                for chunk, cw in _split_graphemes(t):
                    total_clusters.append((chunk, cw, s))

            total_w = sum(cw for _, cw, _ in total_clusters)
            check_end = min(w, x + total_w)
            if not force and any(taken[y][i] for i in range(x, min(w, check_end + 1))):
                return False
            if force and any((i, y) in node_cells for i in range(x, check_end)):
                return False
            col = x
            for s_part, cw, s_style in total_clusters:
                if col >= w:
                    break
                if cw == 1:
                    _clear_wide_overlap(cells[y], col, w, span=1)
                    cells[y][col] = (s_part, s_style)
                    taken[y][col] = True
                    col += 1
                elif cw == 2:
                    if col + 1 < w:
                        _clear_wide_overlap(cells[y], col, w, span=2)
                        cells[y][col] = (s_part, s_style)
                        cells[y][col + 1] = ("", s_style)
                        taken[y][col] = True
                        taken[y][col + 1] = True
                        col += 2
                    else:
                        break
                elif cw == 0:
                    if col > 0:
                        prev_ch, prev_st = cells[y][col - 1]
                        cells[y][col - 1] = (prev_ch + s_part, prev_st)
            return True

        # 2) node glyphs
        query = self.query_text.strip().lower()
        self._screen_pos = {}
        label_queue = []
        for n, (px, py) in pts.items():
            cx, cy = int(px) // 2, int(py) // 4
            if not (0 <= cx < w and 0 <= cy < h):
                continue
            self._screen_pos[n] = (cx, cy)
            note = v.notes[n]
            glyph = TYPES.get(note.type, TYPES["note"])[1]
            deg = len(nb[n])
            eff = note.effective_confidence()

            if self.color_by == "confidence":
                if eff is None:
                    node_s = st["dim"]
                elif eff >= 0.8:
                    node_s = Style(color=pal["accent"], bold=True)
                elif eff >= 0.5:
                    node_s = Style(color=pal["primary"])
                else:
                    node_s = st["low"]
            elif self.color_by == "valence":
                val = note.valence
                if val is None:
                    node_s = st["dim"]
                elif val > 0.2:
                    node_s = Style(color=pal["accent"])
                elif val < -0.2:
                    node_s = Style(color=pal["error"])
                else:
                    node_s = Style(color=pal["warn"])
            elif self.color_by == "governance":
                gov = note.governance
                if gov in ("approved", "confirmed"):
                    node_s = Style(color=pal["accent"])
                elif gov == "candidate":
                    node_s = Style(color=pal["warn"])
                elif gov in ("staging", "rejected"):
                    node_s = Style(color=pal["error"])
                else:
                    node_s = st["node"]
            else:  # "type"
                if deg == 0:
                    node_s = st["dim"]
                elif deg >= 4:
                    node_s = st["hub"]
                elif eff is not None and eff < 0.5:
                    node_s = st["low"]
                else:
                    node_s = st["node"]

            if n == sel:
                sym, s, ls, prio = glyph, st["sel"], st["sel"], 10_000
            elif near is not None and n not in near:
                sym, s, ls, prio = "·", st["dim"], None, 0
            elif deg == 0:
                sym, s, ls, prio = glyph, node_s, st["label"], 0
            elif deg >= 4:
                sym, s, ls, prio = glyph, node_s if self.color_by != "type" else st["hub"], st["hub_label"], 100 + deg
            elif eff is not None and eff < 0.5:
                sym, s, ls, prio = glyph, node_s if self.color_by != "type" else st["low"], st["low"], deg
            else:
                sym, s, ls, prio = glyph, node_s, st["label"], deg

            if query and n != sel and (query in note.title.lower() or query in n):
                s = ls = st["match"]
                prio = 5_000
            if not taken[cy][cx] or n == sel:
                cells[cy][cx] = (sym, s)
                taken[cy][cx] = True
            if ls is not None:
                label_queue.append((prio, n, cx, cy, ls))

        # Reserve bottom-right minimap box before placing labels so long labels never collide with it.
        mini_rect: tuple[int, int] | None = None
        if self.show_minimap and w >= 70 and h >= 18 and visible:
            mx0, my0 = max(0, w - MINI_W - 1), max(0, h - MINI_H)
            mini_rect = (mx0, my0)
            for yy in range(max(0, my0), h):
                for xx in range(max(0, mx0 - 1), w):
                    taken[yy][xx] = True

        # 3) node labels (สำคัญก่อน, ไม่ทับกัน)
        if self.show_labels:
            label_queue.sort(key=lambda t: -t[0])
            for prio, n, cx, cy, ls in label_queue:
                if prio < 100 and zoom < 0.8:
                    continue
                lbl_str = " " + v.notes[n].title
                lbl_w = cell_len(lbl_str)
                is_sel = prio >= 10_000
                placed = False
                for dy in (0, 1, -1):
                    ry = cy + dy
                    if mini_rect is not None and ry >= mini_rect[1]:
                        mx0 = mini_rect[0]
                        if cx + 1 + lbl_w <= mx0 - 1:
                            if put_text(cx + 1, ry, lbl_str, ls, force=(is_sel and dy == 0)):
                                placed = True
                                break
                        # Try left side of node first when right side hits minimap
                        left_lbl = v.notes[n].title + " "
                        left_w = cell_len(left_lbl)
                        lx = cx - left_w
                        if lx >= 0 and lx + left_w <= mx0 - 1:
                            if put_text(lx, ry, left_lbl, ls, force=(is_sel and dy == 0)):
                                placed = True
                                break
                        # Otherwise truncate right label cleanly before minimap border
                        max_right = (mx0 - 1) - (cx + 1)
                        if max_right >= 4:
                            clipped = truncate_cells(lbl_str, max_right)
                            if put_text(cx + 1, ry, clipped, ls, force=(is_sel and dy == 0)):
                                placed = True
                                break
                    elif put_text(cx + 1, ry, lbl_str, ls, force=(is_sel and dy == 0)):
                        placed = True
                        break
                if placed:
                    continue

        # 4) relation + weight บนเส้นของ node ที่เลือก — วางทีหลังสุด หลบที่ว่างขึ้น/ลง 1 บรรทัด
        if self.show_weights and sel in pts:
            s_dim = Style(color=pal["disabled"])
            s_rel = Style(color=pal["disabled"], italic=True)
            s_wt = Style(color=pal["primary"], bold=True)
            for other in nb[sel]:
                link = v.link(sel, other)
                if other not in pts or link is None or link.weight < self.min_weight:
                    continue
                if near is not None and other not in near:
                    continue
                mx = int((pts[sel][0] + pts[other][0]) / 4)
                my = int((pts[sel][1] + pts[other][1]) / 8)
                parts = [
                    (" [", s_dim),
                    (f"{link.relation} ", s_rel),
                    (f"{link.weight:.2f}", s_wt),
                    ("] ", s_dim),
                ]
                tot_len = sum(cell_len(p[0]) for p in parts)
                for dy in (0, -1, 1):
                    if put_text(mx - tot_len // 2, my + dy, parts):
                        break

        # 5) minimap
        self._draw_minimap(cells, st, visible, w, h)

        base_bg = Style(bgcolor=pal["bg"])
        out = Text(no_wrap=True, overflow="crop")
        strips: list[Strip] = []
        for y, row in enumerate(cells):
            run, run_style = "", row[0][1]
            segs: list[Segment] = []
            for ch, s in row:
                if s is not run_style:
                    if run:
                        out.append(run, run_style)
                        segs.append(Segment(run, (base_bg + run_style) if run_style is not None else base_bg))
                    run, run_style = "", s
                run += ch
            if run:
                out.append(run, run_style)
                segs.append(Segment(run, (base_bg + run_style) if run_style is not None else base_bg))
            strips.append(Strip(segs, cell_length=w))
            if y < h - 1:
                out.append("\n")

        self._last_strips = strips
        self._last_strips_size = (w, h)

        prev_vis = self.stats.get("visible", 0)
        self.stats.update(visible=len(pts), edges=len(rest) + len(must), culled=culled,
                          render_ms=(time.perf_counter() - t_render) * 1000)
        if len(pts) != prev_vis or getattr(self, "_needs_state_sync", True):
            self._needs_state_sync = False
            self._schedule_notify()
        return out

    def render_lines(self, crop: Region) -> list[Strip]:
        """Invalidate cached frame strips once per paint so render_line serves exact cell-width Strips."""
        self._last_strips = None
        return super().render_lines(crop)

    def render_line(self, y: int) -> Strip:
        """Serve exact cell-width Strips directly, avoiding Textual's Rich-Text combining-mark crop bug."""
        w, h = self.size.width, self.size.height
        if w <= 0 or h <= 0 or y < 0 or y >= h:
            return Strip.blank(max(0, w))
        if self._last_strips is None or self._last_strips_size != (w, h):
            self.render()
        if self._last_strips and 0 <= y < len(self._last_strips):
            return self._last_strips[y]
        return Strip.blank(w)

    def _draw_minimap(self, cells, st, visible, w: int, h: int) -> None:
        self._mini = None
        if not self.show_minimap or w < 70 or h < 18 or not visible:
            return
        pos, iw, ih = self._pos, MINI_W - 2, MINI_H - 2
        x0, y0 = w - MINI_W - 1, h - MINI_H
        xs = [pos[n][0] for n in visible]
        ys = [pos[n][1] for n in visible]
        bx0, by0 = min(xs), min(ys)
        spx, spy = max(max(xs) - bx0, 1), max(max(ys) - by0, 1)
        s = min((2 * iw - 1) / spx, (4 * ih - 1) / spy)
        ox, oy = (2 * iw - 1 - spx * s) / 2, (4 * ih - 1 - spy * s) / 2
        self._mini = (x0 + 1, y0 + 1, iw, ih, bx0, by0, s, ox, oy)

        bits = [[0] * iw for _ in range(ih)]
        for X, Y in zip(xs, ys):
            dx, dy = int((X - bx0) * s + ox), int((Y - by0) * s + oy)
            if 0 <= dx < 2 * iw and 0 <= dy < 4 * ih:
                bits[dy >> 2][dx >> 1] |= BRAILLE[dy & 3][dx & 1]

        def to_cell(X: float, Y: float) -> tuple[int, int]:
            return int(((X - bx0) * s + ox) // 2), int(((Y - by0) * s + oy) // 4)

        hw, hh = w / self.zoom, 2 * h / self.zoom
        vx0, vy0 = to_cell(self.cam[0] - hw, self.cam[1] - hh)
        vx1, vy1 = to_cell(self.cam[0] + hw, self.cam[1] + hh)

        border = st["mini_border"]
        top = "╭─ map " + "─" * (iw - 6) + "╮"
        _clear_wide_overlap(cells[y0], x0, w, span=len(top))
        for i, ch in enumerate(top):
            cells[y0][x0 + i] = (ch, border)
        for iy in range(ih):
            row = cells[y0 + 1 + iy]
            _clear_wide_overlap(row, x0, w, span=iw + 2)
            row[x0] = ("│", border)
            row[x0 + iw + 1] = ("│", border)
            for ix in range(iw):
                b = bits[iy][ix]
                inview = vx0 <= ix <= vx1 and vy0 <= iy <= vy1
                style = (st["mini_view_dot"] if b else st["mini_view"]) if inview else \
                        (st["mini_dot"] if b else st["mini"])
                row[x0 + 1 + ix] = (BRAILLE_CHARS[b] if b else " ", style)
        bottom = "╰" + "─" * iw + "╯"
        _clear_wide_overlap(cells[y0 + MINI_H - 1], x0, w, span=len(bottom))
        for i, ch in enumerate(bottom):
            cells[y0 + MINI_H - 1][x0 + i] = (ch, border)

        if self.selected in pos:
            sx, sy = to_cell(*pos[self.selected])
            if 0 <= sx < iw and 0 <= sy < ih:
                cells[y0 + 1 + sy][x0 + 1 + sx] = ("●", st["mini_sel"])

    # ── actions ──────────────────────────────────────────────────────────────
    def action_cycle(self, direction: int) -> None:
        if not self.vault.notes:
            return
        visible = set(self._visible_nodes())
        self.anchor = self.anchor or self.selected
        pool = [n for n in self.vault.neighbors.get(self.anchor, ())
                if n in visible and self.vault.weight(self.anchor, n) >= self.min_weight]
        pool.sort(key=lambda n: (-self.vault.weight(self.anchor, n), n))
        if not pool:
            pool = sorted(visible)
        if not pool:
            return
        idx = (pool.index(self.selected) + direction) % len(pool) if self.selected in pool else 0
        self.selected = pool[idx]
        self._ensure_visible(self.selected)

    def action_dive(self) -> None:
        if self.selected:
            self.anchor = self.selected
            self.action_center()
            self._notify_state()

    def action_open(self) -> None:
        if self.selected:
            self.post_message(self.NodeOpened(self.selected))

    def action_pan(self, dx: int, dy: int) -> None:
        self._auto_fit = False
        step = 8 / self.zoom
        self.cam[0] += dx * step
        self.cam[1] += dy * step * 2
        self._dirty = True

    def action_zoom(self, factor: float) -> None:
        self._auto_fit = False
        self.zoom = max(0.02, min(8.0, self.zoom * factor))
        self._dirty = True

    def action_toggle_focus(self) -> None:
        self.focus_mode = not self.focus_mode

    def action_toggle_minimap(self) -> None:
        self.show_minimap = not self.show_minimap

    def action_toggle_debug(self) -> None:
        self.show_debug = not self.show_debug
        self._notify_state()

    def action_weight(self, delta: float) -> None:
        val = max(0.0, min(1.0, round(self.min_weight + delta, 1)))
        self.min_weight = 0.0 if val == 0.0 else val

    def action_cycle_weight(self) -> None:
        i = WEIGHT_STEPS.index(self.min_weight) if self.min_weight in WEIGHT_STEPS else 0
        self.min_weight = WEIGHT_STEPS[(i + 1) % len(WEIGHT_STEPS)]

    def action_cycle_color(self) -> None:
        modes = ("type", "confidence", "valence", "governance")
        idx = modes.index(self.color_by) if self.color_by in modes else 0
        self.color_by = modes[(idx + 1) % len(modes)]
        self._notify_state()

    def action_depth(self, delta: int) -> None:
        self.depth = max(1, min(5, self.depth + delta))

    def action_center(self) -> None:
        if self.selected in self._pos:
            self._auto_fit = False
            self.cam = list(self._pos[self.selected])
            self._dirty = True

    def action_fit(self) -> None:
        self._auto_fit = True
        self._fit()
        self._dirty = True
        self._needs_state_sync = True
        self.refresh()
        self._schedule_notify()

    def action_relayout(self) -> None:
        v = self.vault
        k = self.forces.k if self.forces else 16.0
        self._start_layout(make_layout(v.notes, v.edges, v.weights, init=self._pos, jitter=k * 2))
        self._auto_fit = True

    def _ensure_visible(self, nid: str) -> None:
        pos = self._screen_pos.get(nid)
        w, h = self.size.width, self.size.height
        if pos is None or not (4 <= pos[0] < w - 20 and 1 <= pos[1] < h - 1):
            self.action_center()

    # ── mouse ────────────────────────────────────────────────────────────────
    def _hit(self, x: int, y: int) -> str | None:
        best, best_d = None, 10.0
        for nid, (cx, cy) in self._screen_pos.items():
            d = (cx - x) ** 2 + ((cy - y) * 2) ** 2
            if d < best_d:
                best, best_d = nid, d
        return best

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button == 1:
            self._was_dragging = False
            # Check minimap
            if self._mini:
                ix0, iy0, iw, ih = self._mini[0], self._mini[1], self._mini[2], self._mini[3]
                if ix0 - 1 <= event.x <= ix0 + iw and iy0 - 1 <= event.y <= iy0 + ih:
                    return
            self._drag_start = (event.x, event.y)
            self._drag_cam_start = list(self.cam)
            self._is_dragging = False
            self._was_dragging = False
            self.capture_mouse()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        # Canvas drag-to-pan
        if self._drag_start is not None and event.button == 1:
            dx = event.x - self._drag_start[0]
            dy = event.y - self._drag_start[1]
            if not self._is_dragging and (abs(dx) >= 1 or abs(dy) >= 1):
                self._is_dragging = True
                self._was_dragging = True
                self._auto_fit = False
            if self._is_dragging:
                self.cam[0] = self._drag_cam_start[0] - dx * (2.0 / self.zoom)
                self.cam[1] = self._drag_cam_start[1] - dy * (4.0 / self.zoom)
                self._dirty = True
                self.refresh()

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._drag_start is not None:
            self.release_mouse()
            self._drag_start = None
            self._drag_cam_start = None
            self._is_dragging = False

    def on_click(self, event: events.Click) -> None:
        self.focus()
        if self._was_dragging:
            self._was_dragging = False
            return

        if self._mini:                                   # คลิก minimap → กระโดดไปตรงนั้น
            ix0, iy0, iw, ih, bx0, by0, s, ox, oy = self._mini
            if ix0 - 1 <= event.x <= ix0 + iw and iy0 - 1 <= event.y <= iy0 + ih:
                cx = min(max(event.x - ix0, 0), iw - 1)
                cy = min(max(event.y - iy0, 0), ih - 1)
                self.cam = [(cx * 2 + 1 - ox) / s + bx0, (cy * 4 + 2 - oy) / s + by0]
                self._auto_fit = False
                self._dirty = True
                return
        hit = self._hit(event.x, event.y)
        if hit is None:
            return
        if hit == self.selected and getattr(event, "chain", 1) >= 2:
            self.action_open()
        else:
            self.anchor = self.selected = hit

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self.action_zoom(1.15)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self.action_zoom(1 / 1.15)
