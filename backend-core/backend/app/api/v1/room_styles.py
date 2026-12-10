"""Saved room styles (``room_style_service``), under ``/room-styles``."""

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
    style: dict[str, Any] = Field(default_factory=dict, description="The room type's fields (GET /room-styles "
                                  "lists them) and items [{type, model_id, count}]")


def _get(db: Session, style_id: int) -> RoomStyle:
    """The style with ``style_id``; raises a 404 when there is none."""
    row = db.get(RoomStyle, style_id)
    if row is None:
        raise HTTPException(status_code=404, detail="room style not found")
    return row


@router.get("")
def list_styles(db: Session = Depends(get_db)):
    """Every saved style, and the schema the dashboard's editor is built from."""
    return {"styles": [rs.as_dict(s) for s in rs.list_styles(db)], **rs.schema()}


@router.post("", status_code=201)
def create_style(body: StyleIn, db: Session = Depends(get_db)):
    """Save a new style; returns it, or a 422 when it can't be saved."""
    if not body.room_type:
        raise HTTPException(status_code=422, detail=f"a room style is for one of: {', '.join(rs.ROOM_TYPES)}")
    try:
        return rs.as_dict(rs.create(db, body.name, body.room_type, body.style))
    except RoomStyleError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.put("/{style_id}")
def update_style(style_id: int, body: StyleIn, db: Session = Depends(get_db)):
    """Change a style's name, type or fields; returns it, or a 404 / 422."""
    row = _get(db, style_id)
    try:
        return rs.as_dict(rs.update(db, row, body.name, body.room_type, body.style))
    except RoomStyleError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.delete("/{style_id}")
def delete_style(style_id: int, db: Session = Depends(get_db)):
    """Delete a style; returns ``{"deleted": id}``, or a 404."""
    db.delete(_get(db, style_id))
    db.commit()
    return {"deleted": style_id}
