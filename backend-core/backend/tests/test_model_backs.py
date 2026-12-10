"""Solid backs for cabinet-like photo models (model_backs.py) and double-sided
materials (no network calls)."""

import numpy as np
import pytest
import trimesh

from app.services import model_backs
from app.services.plant_model_service import _refinish_file, normalize_glb

RED, BLUE = [192, 48, 32, 255], [40, 60, 200, 255]


def _slab(extents, center, color):
    """A box of ``extents`` at ``center`` with one vertex colour."""
    box = trimesh.creation.box(extents=extents)
    box.apply_translation(center)
    box.visual.vertex_colors = np.tile(color, (len(box.vertices), 1))
    return box


def _cabinet(back=False):
    """A 1 m cube-ish cabinet facing +z: red sides, top, bottom and a divider, a blue
    front, and a back only when ``back``."""
    t = 0.02
    parts = [
        _slab([t, 1, 0.6], [-0.49, 0.5, 0], RED), _slab([t, 1, 0.6], [0.49, 0.5, 0], RED),
        _slab([1, t, 0.6], [0, 0.99, 0], RED), _slab([1, t, 0.6], [0, 0.01, 0], RED),
        _slab([t, 1, 0.6], [0, 0.5, 0], RED), _slab([1, 1, t], [0, 0.5, 0.29], BLUE),
    ]
    if back:
        parts.append(_slab([1, 1, t], [0, 0.5, -0.29], RED))
    return trimesh.Scene(parts)


def _chair():
    """Four legs, a seat and a backrest at the back (-z)."""
    legs = [_slab([0.04, 0.45, 0.04], [x, 0.225, z], RED) for x in (-0.2, 0.2) for z in (-0.2, 0.2)]
    return trimesh.Scene(legs + [_slab([0.45, 0.04, 0.45], [0, 0.47, 0], RED),
                                 _slab([0.45, 0.5, 0.04], [0, 0.74, -0.2], RED)])


def _panel(scene):
    return scene.geometry[model_backs.PANEL]


@pytest.mark.parametrize("name, expected", [
    ("Kitchen island", True), ("China cabinet", True), ("Electric fireplace", True),
    ("Refrigerator", True), ("white dresser", True),
    ("sectional sofa", False), ("Grey upholstered dining chair", False), ("kitchen_table", False), (None, False),
])
def test_only_flat_backed_pieces_get_a_back(name, expected):
    assert model_backs.needs_back(name) is expected


def test_an_open_back_is_covered_flush_in_the_sides_colour():
    scene = _cabinet()
    covered = model_backs.close_back(scene)
    assert covered > 0.8
    panel = _panel(scene)
    assert panel.vertices[:, 2] == pytest.approx(-0.3 - model_backs.LIFT, abs=0.011)
    lo, hi = panel.bounds
    assert lo[0] > -0.5 and hi[0] < 0.5 and lo[1] > 0 and hi[1] < 1
    assert panel.visual.material.doubleSided
    texture = np.asarray(panel.visual.material.baseColorTexture.convert("RGB")).astype(int)
    assert np.abs(np.median(texture.reshape(-1, 3), axis=0) - RED[:3]).max() < 12


def test_a_closed_back_or_an_open_frame_is_left_alone():
    closed = _cabinet(back=True)
    assert model_backs.close_back(closed) == 0
    assert model_backs.PANEL not in closed.geometry
    chair = _chair()
    assert model_backs.close_back(chair) == 0  # nothing to cover between its legs
    assert model_backs.PANEL not in chair.geometry


def test_normalize_closes_the_back_only_when_asked(tmp_path):
    raw = tmp_path / "raw.glb"
    _cabinet().export(raw)
    normalize_glb(raw, tmp_path / "open.glb")
    normalize_glb(raw, tmp_path / "closed.glb", solid_back=True)
    open_, closed = (trimesh.load(tmp_path / n, force="scene") for n in ("open.glb", "closed.glb"))
    assert not model_backs.has_back(open_)
    assert model_backs.has_back(closed)
    assert np.allclose(open_.bounds, closed.bounds, atol=0.01)  # the panel stays inside the model


def test_refinishing_writes_once(tmp_path):
    path = tmp_path / "m.glb"
    _cabinet().export(path)
    assert _refinish_file(path, True, tmp_path / "new.glb") > 0.8
    scene = trimesh.load(tmp_path / "new.glb", force="scene")
    assert model_backs.has_back(scene)
    assert all(g.visual.material.doubleSided for g in scene.geometry.values() if hasattr(g.visual, "material"))
    assert _refinish_file(tmp_path / "new.glb", True, tmp_path / "again.glb") is None
    assert not (tmp_path / "again.glb").exists()
