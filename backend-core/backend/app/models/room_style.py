from sqlalchemy import JSON, Column, DateTime, Integer, String
from sqlalchemy.sql import func
from ..database import Base


class RoomStyle(Base):
    """A saved look for one kind of room, shared by every house.

    ``room_type`` is one of ``room_style_service.ROOM_TYPES`` and decides which fields
    ``style`` holds (``room_style_service.TYPE_FIELDS``): cabinetry for a kitchen,
    upholstery and wood for a living room, paint for every room, and the pieces the
    designer picked (``items``). A room whose plan names the style
    (``furniture["styles"]``) is furnished and painted in it.
    """

    __tablename__ = "room_styles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(80), nullable=False, unique=True)
    room_type = Column(String(20), nullable=False)
    style = Column(JSON, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        """A short form for logs and debugging."""
        return f"<RoomStyle(id={self.id}, name='{self.name}', room_type='{self.room_type}')>"
