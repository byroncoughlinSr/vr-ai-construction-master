"""Saved room styles (table ``room_styles``): reusable looks shared by every house.

Every style has the same structure whatever room it is for:

- ``room_type``: one of ``ROOM_TYPES``; it decides which ``FIELDS`` the style uses
  (``TYPE_FIELDS``): cabinetry for a kitchen, upholstery for a living room, bedding
  for a bedroom, and paint for every room.
- one value per field: a colour as hex, a choice from the field's list, or a flag.
  ``None`` keeps what the drawn piece (or the room's own paint) would have.
- ``items``: the pieces the designer picked, ``[{type, model_id, count}]``. When the
  style is put on a room, the items the room lacks are added to it
  (``vr_furniture.with_style_items``) and every plain piece of an item's type is drawn
  with that item's photo model.

A room gets a style through its plan's furniture: ``furniture["styles"] = {room name:
style name}``. A colour the plan gives a piece itself ("a navy sofa") wins.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy.orm import Session

from ..models import PlantModel, RoomStyle
from .vr_exterior import color_hex
from .vr_furniture import clean_style_items, style_item_types, style_models
from .vr_plants import name_key

ROOM_TYPES = ("kitchen", "living", "family", "dining", "bedroom", "office", "bathroom")
SIDES = ("front", "back", "left", "right")
DOORS = ("flat", "shaker", "raised")
UPPERS = ("solid", "glass")
BACKSPLASHES = ("none", "tile", "mosaic")


@dataclass(frozen=True)
class Field:
    """One setting of a style, as the dashboard shows it.

    ``kind`` is ``color``, ``choice`` (one of ``choices``) or ``flag``; ``group`` is the
    section it is shown in: ``furniture``, ``cabinetry`` or ``paint``.
    """

    key: str
    label: str
    kind: str
    group: str
    choices: tuple[str, ...] = ()


FIELDS: dict[str, Field] = {f.key: f for f in (
    Field("upholstery", "Upholstery", "color", "furniture"),
    Field("accent", "Accent chairs", "color", "furniture"),
    Field("wood", "Wood finish", "color", "furniture"),
    Field("rug", "Rug", "color", "furniture"),
    Field("bedding", "Bedding", "color", "furniture"),
    Field("vanity", "Vanity", "color", "furniture"),
    Field("cabinet", "Cabinets", "color", "cabinetry"),
    Field("door", "Cabinet doors", "choice", "cabinetry", DOORS),
    Field("uppers", "Upper cabinets", "choice", "cabinetry", UPPERS),
    Field("handle", "Handles", "color", "cabinetry"),
    Field("crown", "Crown moulding", "flag", "cabinetry"),
    Field("top", "Countertop", "color", "cabinetry"),
    Field("fleck", "Granite fleck", "color", "cabinetry"),
    Field("backsplash", "Backsplash", "choice", "cabinetry", BACKSPLASHES),
    Field("backsplash_color", "Backsplash colour", "color", "cabinetry"),
    Field("wall_color", "Walls", "color", "paint"),
    Field("accent_wall_color", "Accent wall", "color", "paint"),
    Field("accent_wall_side", "Accent wall side", "choice", "paint", SIDES),
    Field("ceiling_color", "Ceiling", "color", "paint"),
)}

PAINT = ("wall_color", "accent_wall_color", "accent_wall_side", "ceiling_color")

TYPE_FIELDS: dict[str, tuple[str, ...]] = {
    "kitchen": ("cabinet", "door", "uppers", "handle", "crown", "top", "fleck", "backsplash", "backsplash_color",
                "wood") + PAINT,
    "living": ("upholstery", "accent", "wood", "rug") + PAINT,
    "family": ("upholstery", "accent", "wood", "rug") + PAINT,
    "dining": ("wood", "rug") + PAINT,
    "bedroom": ("bedding", "wood", "accent", "rug") + PAINT,
    "office": ("upholstery", "wood", "accent", "rug") + PAINT,
    "bathroom": ("vanity",) + PAINT,
}

SUGGESTED_ITEMS: dict[str, tuple[str, ...]] = {
    "kitchen": ("refrigerator", "stove", "dishwasher", "kitchen island", "bar stool", "kitchen table", "round table",
                "dining chair", "counter", "rug", "potted plant"),
    "living": ("sofa", "sectional", "armchair", "coffee table", "side table", "tv stand", "bookshelf", "floor lamp", "rug"),
    "family": ("sofa", "sectional", "armchair", "recliner", "coffee table", "tv stand", "bookshelf", "floor lamp", "rug"),
    "dining": ("dining table", "round table", "dining chair", "sideboard", "console table", "rug"),
    "bedroom": ("bed", "nightstand", "dresser", "wardrobe", "armchair", "rug"),
    "office": ("desk", "office chair", "bookshelf", "armchair", "rug"),
    "bathroom": ("vanity", "bathtub", "shower", "toilet"),
}

ROOM_KINDS: dict[str, tuple[str, ...]] = {
    "kitchen": ("kitchen",),
    "living": ("living", "media", "sunroom"),
    "family": ("living", "media"),
    "dining": ("dining",),
    "bedroom": ("primary", "bedroom", "kids"),
    "office": ("office",),
    "bathroom": ("bathroom", "powder"),
}

DEFAULTS: dict[str, dict[str, Any]] = {
    "kitchen": {"cabinet": "#f2f1ec", "door": "flat", "uppers": "solid", "handle": "#c3c6c9", "crown": False,
                "top": "#e6e1d8", "backsplash": "none", "backsplash_color": "#d9d6cf"},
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


class RoomStyleError(ValueError):
    """A style that can't be saved (a 422 for the routes)."""


def room_type(value: Any) -> str:
    """The room type a word names.

    Args:
        value: What the dashboard or a person calls it ("Living room", "primary", "bath").

    Returns:
        One of ``ROOM_TYPES``.

    Raises:
        RoomStyleError: When it names none of them.
    """
    v = name_key(value)
    if v in ROOM_TYPES:
        return v
    for t in ROOM_TYPES:
        if v.startswith(t) or v.replace(" ", "") == f"{t}room":
            return t
    aliases = {"bedroom": ("primary", "master", "guest", "nursery", "kids"), "office": ("study", "den", "workspace"),
               "bathroom": ("bath", "powder", "ensuite"), "kitchen": ("kitchenette",)}
    for kind, words in aliases.items():
        if v in words:
            return kind
    raise RoomStyleError(f"a room style is for one of: {', '.join(ROOM_TYPES)}")


def empty_style(kind: str) -> dict:
    """A style of ``kind`` with nothing set: every field None (flags False), no items."""
    out: dict[str, Any] = {k: (False if FIELDS[k].kind == "flag" else None) for k in TYPE_FIELDS[kind]}
    out["items"] = []
    return out


def default_style(kind: str) -> dict:
    """What a new style of ``kind`` starts from on the dashboard: a calm, livable palette."""
    return {**empty_style(kind), **DEFAULTS.get(kind, {})}


def item_choices(kind: str) -> list[str]:
    """Piece types for the dashboard's "Add item", the usual ones for ``kind`` first."""
    first = list(SUGGESTED_ITEMS.get(kind, ()))
    return first + [t for t in style_item_types() if t not in first]


def _clean_value(field: Field, value: Any, current: Any) -> Any:
    """``value`` for ``field`` as stored: a colour as hex, a choice from its list, a flag
    as bool, or None for "not set". A value that names nothing keeps ``current``."""
    if field.kind == "flag":
        return bool(value) and str(value).strip().lower() not in ("false", "0", "no", "off")
    if value in (None, "", False):
        return None
    if field.kind == "color":
        return color_hex(value, "") or current
    choice = name_key(value)
    return choice if choice in field.choices else current


def clean_style(raw: Any, kind: str, base: dict | None = None) -> dict:
    """A style as stored, from what the dashboard sent.

    Args:
        raw: The fields sent; keys left out keep ``base``'s value.
        kind: The style's room type; fields other types use are dropped.
        base: The style as stored before, or None for a new one.

    Returns:
        ``{field: value, ..., "items": [...]}`` with only the fields of ``kind``.
    """
    out = empty_style(kind)
    for key, value in (base or {}).items():
        if key in out and key != "items":
            out[key] = value
    out["items"] = clean_style_items((base or {}).get("items") or [])
    if not isinstance(raw, dict):
        return out
    for key in TYPE_FIELDS[kind]:
        if key in raw:
            out[key] = _clean_value(FIELDS[key], raw[key], out[key])
    if "items" in raw:
        out["items"] = clean_style_items(raw["items"])
    return out


def _name(name: Any) -> str:
    """A style's name with spacing tidied; raises RoomStyleError when it is empty."""
    name = " ".join(str(name or "").split())[:80]
    if not name:
        raise RoomStyleError("a room style needs a name")
    return name


def _check_models(db: Session, style: dict) -> None:
    """Raise RoomStyleError when an item names a model that is not in the furniture library."""
    for piece, model_id in style_models(style["items"]).items():
        model = db.get(PlantModel, model_id)
        if model is None or model.kind != "furniture":
            raise RoomStyleError(f"no furniture model {model_id} for the {piece}")


def _taken(db: Session, name: str, other: int | None = None) -> bool:
    """Whether a style other than ``other`` (an id) already has ``name``."""
    return any(s.id != other and name_key(s.name) == name_key(name) for s in db.query(RoomStyle).all())


def as_dict(row: RoomStyle) -> dict:
    """A saved style as the API returns it: id, name, room type, its fields, items and models."""
    style = clean_style(row.style, row.room_type)
    return {"id": row.id, "name": row.name, "room_type": row.room_type, **style,
            "models": style_models(style["items"]),
            "created_at": row.created_at.isoformat() if row.created_at else None}


def list_styles(db: Session) -> list[RoomStyle]:
    """Every saved style, by room type then name."""
    return db.query(RoomStyle).order_by(RoomStyle.room_type, RoomStyle.name).all()


def create(db: Session, name: Any, kind: Any, raw: Any) -> RoomStyle:
    """Save a new style (committed) and return its row; raises RoomStyleError when the
    name is empty or taken, the type unknown, or an item's model missing."""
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
    """Change a style (committed): ``name`` and ``kind`` when not None, the fields ``raw``
    sends. Returns the row; raises RoomStyleError as ``create`` does."""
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
    """Every style as ``vr_furniture.build_furniture`` and the paint take them.

    Returns:
        ``as_dict``-like dicts in which an item keeps its ``model_id`` only while that
        model is in the furniture library, with ``models`` derived from them.
    """
    out = []
    for row in list_styles(db):
        style = clean_style(row.style, row.room_type)
        for item in style["items"]:
            model = db.get(PlantModel, item["model_id"]) if item.get("model_id") is not None else None
            if model is None or model.kind != "furniture":
                item["model_id"] = None
        out.append({"id": row.id, "name": row.name, "room_type": row.room_type, **style,
                    "models": style_models(style["items"])})
    return out


def schema() -> dict:
    """What the dashboard's style editor is built from.

    Returns:
        ``{"room_types", "fields": {type: [field dicts]}, "item_choices": {type: [...]},
        "defaults": {type: style}}``.
    """
    return {
        "room_types": list(ROOM_TYPES),
        "fields": {t: [{**asdict(FIELDS[k]), "choices": list(FIELDS[k].choices)} for k in keys]
                   for t, keys in TYPE_FIELDS.items()},
        "item_choices": {t: item_choices(t) for t in ROOM_TYPES},
        "defaults": {t: default_style(t) for t in ROOM_TYPES},
    }
