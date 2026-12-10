"""Solid backs for furniture models made from one photo.

An image-to-3D model only sees the side of a piece the photo shows and guesses the
rest: TRELLIS gave a kitchen island open cubbies where its back panel is, and a
china cabinet glass you could see through from behind. Cabinet-like pieces have a
flat, solid back, so ``close_back`` looks at a normalized model from behind (the
side the photo never saw), finds what is recessed behind the back's outermost
surface or open right through it, and covers it with a flat panel in the colour of
the back's edges. Pieces whose backs are meant to be open (chairs, tables, sofas)
are left alone.
"""
from __future__ import annotations

from collections import deque

import numpy as np
import trimesh
from PIL import Image

from .vr_furniture import find_piece

PANEL = "closed_back"      # geometry name of the added panel; a model that has one is done
RES = 0.01                 # metres per pixel when looking at a 1 m tall model
RECESS = 0.05              # deeper than this share of the model's depth counts as recessed (at least MIN_RECESS)
MIN_RECESS = 0.03
MIN_AREA = 0.01            # a recess smaller than this share of the back is left (a plant pot, a knob)
SIDE_BAND = 0.3           # the panel takes its colour from the back this share of the sides
LIFT = 0.002               # the panel stands this far out from the back's outer surface

# Pieces with a flat back (``find_piece`` names), and words for ones it doesn't know.
FLAT_BACKED = {
    "kitchen island", "counter", "refrigerator", "stove", "dishwasher", "washer", "dryer", "vanity",
    "dresser", "chest of drawers", "nightstand", "wardrobe", "bookshelf", "tv stand", "sideboard", "piano",
}
FLAT_BACKED_WORDS = ("cabinet", "cupboard", "fireplace", "mantel", "hutch", "pantry", "microwave", "armoire")


def needs_back(name: str | None) -> bool:
    """Whether a model called ``name`` is a piece with a flat, solid back."""
    text = (name or "").lower()
    return find_piece(text) in FLAT_BACKED or any(word in text for word in FLAT_BACKED_WORDS)


def has_back(scene: trimesh.Scene) -> bool:
    """Whether ``scene`` already carries a panel from ``close_back``."""
    return any(name.startswith(PANEL) for name in scene.geometry)


def _raster(vertices: np.ndarray, faces: np.ndarray, colors: np.ndarray, top: float):
    """The model seen from -z (orthographic, ``RES`` per pixel, row 0 at height ``top``,
    column 0 at the smallest x). Returns (nearness, colour): per pixel how far toward
    the viewer (-z) the nearest surface is (-inf where nothing is) and that face's
    colour (rgb 0..1)."""
    left = vertices[:, 0].min()
    w = int(np.ceil((vertices[:, 0].max() - left) / RES)) + 1
    h = int(np.ceil((top - vertices[:, 1].min()) / RES)) + 1
    px = (vertices[:, 0] - left) / RES
    py = (top - vertices[:, 1]) / RES
    near = -vertices[:, 2]
    depth = np.full((h, w), -np.inf)
    color = np.zeros((h, w, 3))
    for i, tri in enumerate(faces):
        xs, ys, zs = px[tri], py[tri], near[tri]
        x0, x1 = int(max(np.floor(xs.min()), 0)), int(min(np.ceil(xs.max()) + 1, w))
        y0, y1 = int(max(np.floor(ys.min()), 0)), int(min(np.ceil(ys.max()) + 1, h))
        if x0 >= x1 or y0 >= y1:
            continue
        d = (ys[1] - ys[2]) * (xs[0] - xs[2]) + (xs[2] - xs[1]) * (ys[0] - ys[2])
        if abs(d) < 1e-12:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
        a = ((ys[1] - ys[2]) * (gx - xs[2]) + (xs[2] - xs[1]) * (gy - ys[2])) / d
        b = ((ys[2] - ys[0]) * (gx - xs[2]) + (xs[0] - xs[2]) * (gy - ys[2])) / d
        c = 1 - a - b
        z = a * zs[0] + b * zs[1] + c * zs[2]
        window = depth[y0:y1, x0:x1]
        wins = (a >= -1e-3) & (b >= -1e-3) & (c >= -1e-3) & (z > window)
        window[wins] = z[wins]
        color[y0:y1, x0:x1][wins] = colors[i]
    return depth, color


def _with_holes(solid: np.ndarray) -> np.ndarray:
    """``solid`` plus every hole it surrounds (what can't be reached from the border)."""
    outside = np.zeros_like(solid)
    outside[[0, -1], :] = ~solid[[0, -1], :]
    outside[:, [0, -1]] |= ~solid[:, [0, -1]]
    while True:
        grown = outside.copy()
        grown[1:] |= outside[:-1]
        grown[:-1] |= outside[1:]
        grown[:, 1:] |= outside[:, :-1]
        grown[:, :-1] |= outside[:, 1:]
        grown &= ~solid
        if (grown == outside).all():
            return ~outside
        outside = grown


def _components(mask: np.ndarray) -> list[np.ndarray]:
    """The 4-connected groups of ``mask``'s pixels, each as an (n, 2) array of (row, col)."""
    seen = np.zeros_like(mask)
    groups = []
    h, w = mask.shape
    for start in zip(*np.nonzero(mask)):
        if seen[start]:
            continue
        seen[start] = True
        queue, cells = deque([start]), []
        while queue:
            r, c = queue.popleft()
            cells.append((r, c))
            for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if 0 <= nr < h and 0 <= nc < w and mask[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    queue.append((nr, nc))
        groups.append(np.array(cells))
    return groups


def _rectangles(rows: np.ndarray, cols: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Pixels (``rows``, ``cols``) as rectangles (row0, row1, col0, col1), ends exclusive:
    runs along each row, stacked where the rows below have the same run."""
    runs: dict[int, list[tuple[int, int]]] = {}
    for r in np.unique(rows):
        cs = np.sort(cols[rows == r])
        breaks = np.nonzero(np.diff(cs) > 1)[0]
        starts = np.concatenate([[cs[0]], cs[breaks + 1]])
        ends = np.concatenate([cs[breaks], [cs[-1]]]) + 1
        runs[int(r)] = list(zip(starts.tolist(), ends.tolist()))
    rects: list[tuple[int, int, int, int]] = []
    growing: dict[tuple[int, int], int] = {}  # run → the row it started on
    last = None
    for r in sorted(runs):
        if last is not None and r != last + 1:
            rects += [(top, last + 1, *run) for run, top in growing.items()]
            growing = {}
        for run in [run for run in growing if run not in runs[r]]:
            rects.append((growing.pop(run), r, *run))
        for run in runs[r]:
            growing.setdefault(run, r)
        last = r
    rects += [(top, last + 1, *run) for run, top in growing.items()]
    return rects


def _side_colors(vertices: np.ndarray, faces: np.ndarray, colors: np.ndarray, top: float, h: int) -> np.ndarray:
    """Per pixel row, the median colour of the model's sides (seen from -x and +x) over
    the back ``SIDE_BAND`` of its depth: what the body is made of where the back joins
    it. NaN for rows the sides don't show there."""
    back = vertices[:, 2].min() + SIDE_BAND * np.ptp(vertices[:, 2])
    samples: list[list[np.ndarray]] = [[] for _ in range(h)]
    for sign in (1, -1):
        turned = np.stack([sign * vertices[:, 2], vertices[:, 1], sign * vertices[:, 0]], axis=1)
        depth, color = _raster(turned, faces, colors, top)
        z_of_col = sign * (turned[:, 0].min() + (np.arange(depth.shape[1]) + 0.5) * RES)
        near_back = z_of_col < back
        for r in range(min(h, depth.shape[0])):
            seen = np.isfinite(depth[r]) & near_back
            if seen.any():
                samples[r].append(color[r][seen])
    rows = np.full((h, 3), np.nan)
    for r, found in enumerate(samples):
        if found:
            rows[r] = np.median(np.concatenate(found), axis=0)
    return rows


def _row_colors(color: np.ndarray, outer: np.ndarray, sides: np.ndarray) -> np.ndarray:
    """Per pixel row, the colour for the panel: the sides' (``sides``), else the median
    of the back's outer surface in that row, else the nearest row's."""
    h = color.shape[0]
    rows = sides.copy()
    for r in range(h):
        if np.isnan(rows[r, 0]) and outer[r].any():
            rows[r] = np.median(color[r][outer[r]], axis=0)
    known = np.nonzero(~np.isnan(rows[:, 0]))[0]
    if len(known) == 0:
        return np.full((h, 3), 0.6)
    nearest = known[np.abs(np.arange(h)[:, None] - known[None]).argmin(axis=1)]
    return rows[nearest]


def _vertex_colors(mesh: trimesh.Trimesh) -> np.ndarray:
    """``mesh``'s colour at each vertex (rgb 0..255): its texture there, or its vertex colours."""
    visual = mesh.visual.to_color() if hasattr(mesh.visual, "to_color") else mesh.visual
    return np.asarray(visual.vertex_colors)[:, :3]


def close_back(scene: trimesh.Scene) -> float:
    """Cover the recessed or see-through parts of a normalized model's back (-z) with a
    flat, double-sided panel, added to ``scene`` as geometry ``PANEL``. Returns the share
    of the back that was covered (0 when nothing needed it)."""
    meshes = [m for m in scene.dump() if isinstance(m, trimesh.Trimesh) and len(m.faces)]
    if not meshes:
        return 0.0
    vertices = np.concatenate([m.vertices for m in meshes])
    offsets = np.cumsum([0] + [len(m.vertices) for m in meshes[:-1]])
    faces = np.concatenate([m.faces + o for m, o in zip(meshes, offsets)])
    vertex_colors = np.concatenate([_vertex_colors(m) for m in meshes]).astype(float) / 255
    lo, hi = vertices.min(axis=0), vertices.max(axis=0)
    face_colors = vertex_colors[faces].mean(axis=1)
    depth, color = _raster(vertices, faces, face_colors, hi[1])

    hit = np.isfinite(depth)
    back = _with_holes(hit)
    outermost = np.where(hit, depth, -np.inf).max(axis=1)
    recess = max(MIN_RECESS, RECESS * float(hi[2] - lo[2]))
    open_ = back & (~hit | (depth < outermost[:, None] - recess))
    outer = hit & ~open_
    groups = [g for g in _components(open_) if len(g) >= MIN_AREA * back.sum()]
    if not groups:
        return 0.0

    h = depth.shape[0]
    shades = _row_colors(color, outer, _side_colors(vertices, faces, face_colors, hi[1], h))
    texture = Image.fromarray(np.repeat((shades * 255).round().astype(np.uint8)[:, None], 4, axis=1))
    corners, uvs, tris = [], [], []
    for group in groups:
        rows, cols = group[:, 0], group[:, 1]
        z = -float(np.percentile(outermost[np.unique(rows)], 90)) - LIFT
        for r0, r1, c0, c1 in _rectangles(rows, cols):
            x0, x1 = lo[0] + c0 * RES, lo[0] + c1 * RES
            y0, y1 = hi[1] - r1 * RES, hi[1] - r0 * RES
            base = len(corners)
            corners += [(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)]
            v0, v1 = 1 - (r1 - 0.5) / h, 1 - (r0 + 0.5) / h
            uvs += [(0.5, v0), (0.5, v0), (0.5, v1), (0.5, v1)]
            tris += [(base, base + 2, base + 1), (base, base + 3, base + 2)]  # facing -z
    material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=texture, metallicFactor=0.0, roughnessFactor=0.8, doubleSided=True,
    )
    panel = trimesh.Trimesh(
        vertices=np.array(corners), faces=np.array(tris), process=False,
        visual=trimesh.visual.TextureVisuals(uv=np.array(uvs), material=material),
    )
    scene.add_geometry(panel, geom_name=PANEL)
    return round(float(sum(len(g) for g in groups) / back.sum()), 3)


def double_sided(scene: trimesh.Scene) -> None:
    """Draw every material of ``scene`` from both sides, so a gap the reconstruction left
    shows the surface behind it instead of a hole."""
    for geometry in scene.geometry.values():
        material = getattr(getattr(geometry, "visual", None), "material", None)
        if material is not None and hasattr(material, "doubleSided"):
            material.doubleSided = True
