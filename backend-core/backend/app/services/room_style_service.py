"""Saved room looks (table ``room_styles``), shared by every house.

The kitchen has its own styles (kitchen_style_service): cabinets and countertops.
These are for the other rooms people furnish: living and family rooms, dining
rooms, bedrooms, offices and bathrooms. A style is the palette an interior designer
would pick for the room:

- ``upholstery``: sofas, loveseats, sectionals and the desk chair
- ``accent``: the armchairs and recliners, usually a contrast to the sofa
- ``wood``: the wood finish of tables, desks, dressers, shelves, frames and legs
- ``rug``, ``bedding`` (the bed's cover), ``vanity`` (a bathroom's cabinet)
- ``wall_color``, ``accent_wall_color`` on ``accent_wall_side``, ``ceiling_color``:
  paint, for a room that has none of its own (vr_paint)
- ``items``: what the designer picked for rooms in this style, as many as they like:
  ``[{type, model_id, count}]`` (any piece type), each a photo model from the furniture
  library or the drawn piece. When the style is put on a room, the items it lacks are
  added (``vr_furniture.with_style_items``), and every plain piece of an item's type is
  drawn as its model
- ``models``: ``{piece type: photo model id}``, derived from ``items`` (what
  ``vr_furniture`` reads; older styles had only this)

A colour left empty (None) keeps the piece's own colour, so a style says only what it
means to. A room gets a style through the plan's furniture: ``furniture["styles"] =
{room name: style name}`` (vr_furniture). A colour the plan gives a piece itself ("a
navy sofa") wins over the style's.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from ..models import PlantModel, RoomStyle
from .vr_exterior import color_hex
from .vr_furniture import clean_style_items, style_item_types, style_models
from .vr_plants import name_key

logger = logging.getLogger(__name__)

ROOM_TYPES = ("living", "family", "dining", "bedroom", "office", "bathroom")
SIDES = ("front", "back", "left", "right")
COLORS = ("upholstery", "accent", "wood", "rug", "bedding", "vanity")
PAINT = ("wall_color", "accent_wall_color", "ceiling_color")

# The colours each kind of room has pieces for (the dashboard shows only these).
COLOR_FIELDS: dict[str, tuple[str, ...]] = {
    "living": ("upholstery", "accent", "wood", "rug"),
    "family": ("upholstery", "accent", "wood", "rug"),
    "dining": ("wood", "rug"),
    "bedroom": ("bedding", "wood", "accent", "rug"),
    "office": ("upholstery", "wood", "accent", "rug"),
    "bathroom": ("vanity",),
}

# The pieces offered first when adding an item to a style of each kind of room
# (vr_furniture PIECES types); any piece type may be added.
MODEL_PIECES: dict[str, tuple[str, ...]] = {
    "living": ("sofa", "sectional", "armchair", "coffee table", "side table", "tv stand", "bookshelf", "floor lamp"),
    "family": ("sofa", "sectional", "armchair", "recliner", "coffee table", "tv stand", "bookshelf", "floor lamp"),
    "dining": ("dining table", "round table", "sideboard", "console table"),
    "bedroom": ("bed", "nightstand", "dresser", "wardrobe", "armchair"),
    "office": ("desk", "office chair", "bookshelf", "armchair"),
    "bathroom": ("vanity", "bathtub", "toilet"),
}

# What vr_furniture.room_kind calls the rooms a style of each type is for, for
# requests that name a style but no room ("use Coastal living room").
ROOM_KINDS: dict[str, tuple[str, ...]] = {
    "living": ("living", "media", "sunroom"),
    "family": ("living", "media"),
    "dining": ("dining",),
    "bedroom": ("primary", "bedroom", "kids"),
    "office": ("office",),
    "bathroom": ("bathroom", "powder"),
}

# Where a new style starts: a calm, livable palette for each kind of room.
DEFAULTS: dict[str, dict[str, Any]] = {
    "living": {"upholstery": "#8a8f87", "accent": "#b5835a", "wood": "#8b6a4f", "rug": "#c9bba4",
               "wall_color": "#eeebe2"},
    "family": {"upholstery": "#5f6f80", "accent": "#a39282", "wood": "#6e5440", "rug": "#b39f86",
               "wall_color": "#ece4d4"},
    "dining": {"wood": "#5a3f2e", "rug": "#9a8a78", "wall_color": "#e3ddd0"},
    "bedroom": {"bedding": "#e9e4da", "wood": "#a07e5c", "accent": "#9fae9b", "rug": "#d8cfc0",
                "wall_color": "#c9d3d6"},
    "office": {"upholstery": "#262626", "wood": "#6b4f3a", "accent": "#7c5a44", "rug": "#7d7468",
               "wall_color": "#d5d3c8"},
    "bathroom": {"vanity": "#f0ede6", "wall_color": "#dfe7e6"},
}

EMPTY: dict[str, Any] = {
    **{k: None for k in COLORS + PAINT},
    "accent_wall_side": None,
    "items": [],
    "models": {},
}


class RoomStyleError(ValueError):
    """A style that can't be saved (a 422 for the routes)."""


def room_type(value: Any) -> str:
    """One of ``ROOM_TYPES`` for what the dashboard (or a person) calls it."""
    v = name_key(value)
    if v in ROOM_TYPES:
        return v
    for t in ROOM_TYPES:
        if v.startswith(t) or v.replace(" ", "") == f"{t}room":
            return t
    if v in ("primary", "master", "guest", "nursery", "kids"):
        return "bedroom"
    if v in ("study", "den", "workspace"):
        return "office"
    if v in ("bath", "powder", "ensuite"):
        return "bathroom"
    raise RoomStyleError(f"a room style is for one of: {', '.join(ROOM_TYPES)}")


def default_style(kind: str) -> dict:
    return {**EMPTY, **DEFAULTS.get(kind, {}), "items": [], "models": {}}


def item_choices(kind: str) -> list[str]:
    """Piece types for the dashboard's "Add item": the room's usual ones first."""
    first = list(MODEL_PIECES.get(kind, ()))
    return first + [t for t in style_item_types() if t not in first]


def _color(value: Any) -> str | None:
    if value in (None, "", False):
        return None
    return color_hex(value, "") or None


def clean_style(raw: Any, kind: str, base: dict | None = None) -> dict:
    """``raw`` (as the dashboard sent it) over ``base`` (or nothing set): colours as
    hex or None, the accent wall's side from ``SIDES``, photo models only for the
    pieces this kind of room has. Anything unusable keeps the base's value."""
    out = {**EMPTY, "models": {}}
    out.update({k: v for k, v in (base or {}).items() if k in EMPTY})
    base = base or {}
    if "items" in base:
        out["items"] = clean_style_items(base["items"])
    else:  # a style from before items: one of each piece it had a model for
        out["items"] = clean_style_items([{"type": k, "model_id": v} for k, v in (base.get("models") or {}).items()])
    out["models"] = style_models(out["items"])
    if not isinstance(raw, dict):
        return out
    for key in COLORS + PAINT:
        if key in raw:
            value = _color(raw[key])
            # A colour that names nothing ("plaid") keeps what was there; empty clears it.
            if value is not None or raw[key] in (None, "", False):
                out[key] = value
    if "accent_wall_side" in raw:
        side = name_key(raw["accent_wall_side"])
        out["accent_wall_side"] = side if side in SIDES else None
    if "items" in raw:
        out["items"] = clean_style_items(raw["items"])
    elif isinstance(raw.get("models"), dict):
        # The older form: a model per piece type. Items it no longer names lose their model.
        models = {name_key(k): v for k, v in raw["models"].items()}
        items = [{**i, "model_id": models.pop(i["type"], None)} for i in out["items"]]
        out["items"] = clean_style_items(items + [{"type": k, "model_id": v} for k, v in models.items()])
    out["models"] = style_models(out["items"])
    return out


def _name(name: Any) -> str:
    name = " ".join(str(name or "").split())[:80]
    if not name:
        raise RoomStyleError("a room style needs a name")
    return name


def _check_models(db: Session, style: dict):
    for piece, model_id in style_models(style["items"]).items():
        model = db.get(PlantModel, model_id)
        if model is None or model.kind != "furniture":
            raise RoomStyleError(f"no furniture model {model_id} for the {piece}")


def _taken(db: Session, name: str, other: int | None = None) -> bool:
    return any(s.id != other and name_key(s.name) == name_key(name) for s in db.query(RoomStyle).all())


def as_dict(row: RoomStyle) -> dict:
    return {"id": row.id, "name": row.name, "room_type": row.room_type, **clean_style(row.style, row.room_type),
            "created_at": row.created_at.isoformat() if row.created_at else None}


def list_styles(db: Session) -> list[RoomStyle]:
    return db.query(RoomStyle).order_by(RoomStyle.room_type, RoomStyle.name).all()


def create(db: Session, name: Any, kind: Any, raw: Any) -> RoomStyle:
    name = _name(name)
    kind = room_type(kind)
    if _taken(db, name):
        raise RoomStyleError(f"there is a room style called '{name}' already")
    style = clean_style(raw, kind)
    _check_models(db, style)
    row = RoomStyle(name=name, room_type=kind, style=style)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update(db: Session, row: RoomStyle, name: Any, kind: Any, raw: Any) -> RoomStyle:
    if name is not None:
        name = _name(name)
        if _taken(db, name, row.id):
            raise RoomStyleError(f"there is a room style called '{name}' already")
        row.name = name
    if kind is not None:
        row.room_type = room_type(kind)
    style = clean_style(raw, row.room_type, row.style)
    _check_models(db, style)
    row.style = style
    db.commit()
    db.refresh(row)
    return row


def ready_styles(db: Session) -> list[dict]:
    """Every style as ``vr_furniture.build_furniture`` and the paint take them: name,
    type and look, a photo model only while it is in the library."""
    out = []
    for row in list_styles(db):
        style = clean_style(row.style, row.room_type)
        for item in style["items"]:
            model = db.get(PlantModel, item["model_id"]) if item.get("model_id") is not None else None
            if model is None or model.kind != "furniture":
                item["model_id"] = None
        style["models"] = style_models(style["items"])
        out.append({"id": row.id, "name": row.name, "room_type": row.room_type, **style})
    return out
