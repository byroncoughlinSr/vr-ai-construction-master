"""Saved kitchen looks (table ``kitchen_styles``), shared by every house.

A style is made once ("Farmhouse kitchen": cream raised-panel doors, glass uppers,
black granite, a dark mosaic backsplash, the stove and fridge photographed) and
any house's kitchen can then be drawn in it: a kitchen piece with ``"style":
"Farmhouse kitchen"`` (vr_furniture). The drawn counters keep stretching to fit;
only their look comes from here. The appliances are photo models from the
furniture library, which the runs leave room for at their real size.

``items`` is what the designer picked for kitchens in this style, as many as they
like: ``[{type, model_id, count}]`` (dishwasher, kitchen table, bar stools…), each with
a photo model or the drawn piece. When the style is put on a kitchen, the items the
kitchen lacks are added to it (``vr_furniture.with_style_items``), and every plain piece
of an item's type is drawn as its model. ``stove_model_id`` / ``fridge_model_id`` are
kept in step with the stove and refrigerator items (older styles had only those two).
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from ..models import KitchenStyle, PlantModel
from .vr_exterior import color_hex
from .vr_furniture import clean_style_items, style_item_types, style_models
from .vr_plants import name_key

logger = logging.getLogger(__name__)

DOORS = ("flat", "shaker", "raised")
UPPERS = ("solid", "glass")
BACKSPLASHES = ("none", "tile", "mosaic")

# What a new style starts from: the drawn kitchen as it was before styles.
DEFAULT_STYLE: dict[str, Any] = {
    "cabinet": "#f2f1ec",
    "door": "flat",
    "uppers": "solid",
    "handle": "#c3c6c9",
    "crown": False,
    "top": "#e6e1d8",
    "fleck": None,
    "backsplash": "none",
    "backsplash_color": "#d9d6cf",
    "stove_model_id": None,
    "fridge_model_id": None,
    "items": [],
}
# Which item each of the two older appliance fields stands for.
_APPLIANCES = {"stove_model_id": "stove", "fridge_model_id": "refrigerator"}
# Offered first when adding an item to a kitchen style; any piece type may be added.
SUGGESTED_ITEMS = ("refrigerator", "stove", "dishwasher", "kitchen island", "kitchen table", "round table",
                   "bar stool", "dining chair", "counter", "bench", "rug", "potted plant")


class KitchenStyleError(ValueError):
    """A style that can't be saved (a 422 / 404 for the routes)."""


def clean_style(raw: Any, base: dict | None = None) -> dict:
    """``raw`` (as the dashboard sent it) over ``base`` (or the defaults): colours as
    hex, choices from their lists; anything unusable keeps the base's value."""
    out = dict(DEFAULT_STYLE)
    out.update({k: v for k, v in (base or {}).items() if k in DEFAULT_STYLE})
    if not isinstance(raw, dict):
        return out
    for key in ("cabinet", "handle", "top", "backsplash_color"):
        if raw.get(key):
            out[key] = color_hex(raw[key], out[key]) or out[key]
    if "fleck" in raw:
        out["fleck"] = color_hex(raw["fleck"], "") or None if raw["fleck"] else None
    for key, choices in (("door", DOORS), ("uppers", UPPERS), ("backsplash", BACKSPLASHES)):
        value = str(raw.get(key) or "").strip().lower()
        if value in choices:
            out[key] = value
    if "crown" in raw:
        out["crown"] = bool(raw["crown"])
    base_items = (base or {}).get("items")
    if "items" in raw:
        out["items"] = clean_style_items(raw["items"])
    elif base_items is not None:
        out["items"] = clean_style_items(base_items)
    else:
        out["items"] = []
    legacy = "items" not in raw and base_items is None  # a style from before items: built from its two fields
    for key, kind in _APPLIANCES.items():
        if key in raw and "items" not in raw:
            value = raw[key]
            out[key] = int(value) if isinstance(value, (int, float, str)) and str(value).strip().isdigit() else None
            legacy = True
        if legacy:
            # The old field says it: put it on that item (adding the item when it has a model).
            item = next((i for i in out["items"] if i["type"] == kind), None)
            if item:
                item["model_id"] = out[key]
            elif out[key] is not None:
                out["items"].append({"type": kind, "model_id": out[key], "count": 1})
    for key, kind in _APPLIANCES.items():
        out[key] = next((i["model_id"] for i in out["items"] if i["type"] == kind), None)
    out["items"] = [dict(i) for i in out["items"]]
    return out


def _name(name: Any) -> str:
    name = " ".join(str(name or "").split())[:80]
    if not name:
        raise KitchenStyleError("a kitchen style needs a name")
    return name


def _check_models(db: Session, style: dict):
    for item in style["items"]:
        if item.get("model_id") is not None:
            model = db.get(PlantModel, item["model_id"])
            if model is None or model.kind != "furniture":
                raise KitchenStyleError(f"no furniture model {item['model_id']} for the {item['type']}")


def _taken(db: Session, name: str, other: int | None = None) -> bool:
    return any(s.id != other and name_key(s.name) == name_key(name) for s in db.query(KitchenStyle).all())


def as_dict(style: KitchenStyle) -> dict:
    return {"id": style.id, "name": style.name, **clean_style(style.style),
            "created_at": style.created_at.isoformat() if style.created_at else None}


def list_styles(db: Session) -> list[KitchenStyle]:
    return db.query(KitchenStyle).order_by(KitchenStyle.name).all()


def create(db: Session, name: Any, raw: Any) -> KitchenStyle:
    name = _name(name)
    if _taken(db, name):
        raise KitchenStyleError(f"there is a kitchen style called '{name}' already")
    style = clean_style(raw)
    _check_models(db, style)
    row = KitchenStyle(name=name, style=style)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update(db: Session, row: KitchenStyle, name: Any, raw: Any) -> KitchenStyle:
    if name is not None:
        name = _name(name)
        if _taken(db, name, row.id):
            raise KitchenStyleError(f"there is a kitchen style called '{name}' already")
        row.name = name
    style = clean_style(raw, row.style)
    _check_models(db, style)
    row.style = style
    db.commit()
    db.refresh(row)
    return row


def ready_styles(db: Session) -> list[dict]:
    """Every style as ``vr_furniture.build_furniture`` takes them: name and look, an
    appliance model only while it is in the library."""
    out = []
    for row in list_styles(db):
        style = clean_style(row.style)
        for item in style["items"]:
            model = db.get(PlantModel, item["model_id"]) if item.get("model_id") is not None else None
            if model is None or model.kind != "furniture":
                item["model_id"] = None
        for key, kind in _APPLIANCES.items():
            style[key] = next((i["model_id"] for i in style["items"] if i["type"] == kind), None)
        style["models"] = style_models(style["items"])
        out.append({"id": row.id, "name": row.name, **style})
    return out


def item_choices() -> list[str]:
    """Piece types for the dashboard's "Add item": the kitchen's usual ones first."""
    return list(SUGGESTED_ITEMS) + [t for t in style_item_types() if t not in SUGGESTED_ITEMS]
