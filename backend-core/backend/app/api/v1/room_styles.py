"""Saved looks for living, family and dining rooms, bedrooms, offices and bathrooms
(room_style_service.py), under /room-styles.

A room the plan's furniture gives one (``furniture["styles"]``) is drawn in it, in any house.
"""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...database import get_db
from ...models import RoomStyle
from ...services import room_style_service as rs
from ...services.room_style_service import RoomStyleError

router = APIRouter()


class StyleIn(BaseModel):
    name: Optional[str] = Field(None, description="What plans call it: \"Coastal living room\"")
    room_type: Optional[str] = Field(None, description=" | ".join(rs.ROOM_TYPES))
    style: dict[str, Any] = Field(default_factory=dict, description="upholstery, accent, wood, rug, bedding, vanity, "
                                  "wall_color, accent_wall_color, accent_wall_side, ceiling_color, "
                                  "items [{type, model_id, count}] (models {piece type: id} still accepted)")


def _get(db: Session, style_id: int) -> RoomStyle:
    row = db.get(RoomStyle, style_id)
    if row is None:
        raise HTTPException(status_code=404, detail="room style not found")
    return row


@router.get("")
def list_styles(db: Session = Depends(get_db)):
    return {
        "styles": [rs.as_dict(s) for s in rs.list_styles(db)],
        "room_types": list(rs.ROOM_TYPES),
        "colors": {k: list(v) for k, v in rs.COLOR_FIELDS.items()},
        "model_pieces": {k: list(v) for k, v in rs.MODEL_PIECES.items()},
        "item_choices": {k: rs.item_choices(k) for k in rs.ROOM_TYPES},
        "sides": list(rs.SIDES),
        "defaults": {k: rs.default_style(k) for k in rs.ROOM_TYPES},
    }


@router.post("", status_code=201)
def create_style(body: StyleIn, db: Session = Depends(get_db)):
    if not body.room_type:
        raise HTTPException(status_code=422, detail=f"a room style is for one of: {', '.join(rs.ROOM_TYPES)}")
    try:
        return rs.as_dict(rs.create(db, body.name, body.room_type, body.style))
    except RoomStyleError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.put("/{style_id}")
def update_style(style_id: int, body: StyleIn, db: Session = Depends(get_db)):
    row = _get(db, style_id)
    try:
        return rs.as_dict(rs.update(db, row, body.name, body.room_type, body.style))
    except RoomStyleError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.delete("/{style_id}")
def delete_style(style_id: int, db: Session = Depends(get_db)):
    db.delete(_get(db, style_id))
    db.commit()
    return {"deleted": style_id}
