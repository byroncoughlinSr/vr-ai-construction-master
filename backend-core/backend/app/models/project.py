from sqlalchemy import Column, Integer, String, Text, DateTime, Float
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from ..database import Base


class Project(Base):
    """Project model for construction projects."""

    __tablename__ = "projects"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False)
    description = Column(Text)
    status = Column(String(50), default="planning")  # planning, active, completed, paused

    # Budget and timeline
    budget = Column(Float)
    estimated_cost = Column(Float, default=0.0)
    actual_cost = Column(Float, default=0.0)

    # Dates
    start_date = Column(DateTime(timezone=True))
    end_date = Column(DateTime(timezone=True))
    estimated_completion_date = Column(DateTime(timezone=True))

    # The project's construction plan in pm-mcp (phases, tasks, permits,
    # inspections, budget lines, change orders); set on first use.
    pm_project_id = Column(Integer, index=True)

    # Location
    address = Column(Text)
    latitude = Column(Float)
    longitude = Column(Float)

    # Metadata
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    designs = relationship("Design", back_populates="project", cascade="all, delete-orphan")
    materials = relationship("Material", back_populates="project", cascade="all, delete-orphan")
    ai_generations = relationship("AIGeneration", back_populates="project", cascade="all, delete-orphan")
    floor_plans = relationship(
        "FloorPlan", back_populates="project", cascade="all, delete-orphan",
        order_by="FloorPlan.version", passive_deletes=True,
    )
    labor_resources = relationship("LaborResource", back_populates="current_project")
    equipment = relationship("Equipment", back_populates="assigned_project")
    punch_items = relationship(
        "PunchItem", back_populates="project", cascade="all, delete-orphan", order_by="PunchItem.number",
    )
    # Deleting a project keeps its clients, unlinked.
    clients = relationship("Client", back_populates="project")
    documents = relationship("Document", back_populates="project", cascade="all, delete-orphan")
    labor_assignments = relationship("LaborAssignment", back_populates="project", cascade="all, delete-orphan")
    equipment_assignments = relationship("EquipmentAssignment", back_populates="project", cascade="all, delete-orphan")

    def __repr__(self):
        """A short form for logs and debugging."""
        return f"<Project(id={self.id}, name='{self.name}', status='{self.status}')>"
