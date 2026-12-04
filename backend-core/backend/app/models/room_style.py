from sqlalchemy import JSON, Column, DateTime, Integer, String
from sqlalchemy.sql import func
from ..database import Base


class RoomStyle(Base):
    """A saved look for one kind of room (living, family, dining, bedroom, office,
    bathroom), shared by every house: its upholstery, wood, rug and bedding colours,
    the wall paint, and photo models for its key pieces
    (``room_style_service.clean_style`` says what ``style`` holds). A room the plan's
    furniture gives this style (``furniture["styles"]``) is drawn and painted in it.
    Kitchens have their own, richer styles (``KitchenStyle``)."""

    __tablename__ = "room_styles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(80), nullable=False, unique=True)  # what plans call it: "Coastal living room"
    room_type = Column(String(20), nullable=False)  # living | family | dining | bedroom | office | bathroom
    style = Column(JSON, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<RoomStyle(id={self.id}, name='{self.name}', room_type='{self.room_type}')>"
