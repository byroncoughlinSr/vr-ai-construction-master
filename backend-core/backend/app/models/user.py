from sqlalchemy import JSON, Boolean, Column, DateTime, Integer, String
from sqlalchemy.sql import func
from ..database import Base


class User(Base):
    """A dashboard login (``auth_service``). New accounts wait for the link in their
    confirmation email before they can sign in; the first account is the admin and
    is confirmed at once."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)  # lower case
    handle = Column(String(60), nullable=False, unique=True)
    password_hash = Column(String(100), nullable=False)  # bcrypt
    permissions = Column(JSON, nullable=False, default=list)  # ["admin"] for the first user
    confirmed = Column(Boolean, nullable=False, default=False)

    last_login = Column(DateTime(timezone=True))
    last_login_email_sent = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<User(id={self.id}, email='{self.email}')>"
