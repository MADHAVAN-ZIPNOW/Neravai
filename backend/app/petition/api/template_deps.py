"""Shared FastAPI dependencies for the template endpoints."""
import os
from typing import Iterator

from fastapi import Depends, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.api.auth import current_user

DOWNLOAD_ROLES = ("admin", "uploader")  # viewers can choose a template but cannot download the file
_session_factory = None


def session_factory() -> sessionmaker:
    """The shared factory (psycopg 3 driver, same database as the rest of the API). Also used by background builds."""
    global _session_factory
    if _session_factory is None:
        url = os.environ["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://").replace(
            "postgresql://", "postgresql+psycopg://", 1)
        _session_factory = sessionmaker(bind=create_engine(url, pool_pre_ping=True), expire_on_commit=False)
    return _session_factory


def get_session() -> Iterator[Session]:
    """One SQLAlchemy session per request."""
    with session_factory()() as session:
        yield session


def require_template_reader(user: dict = Depends(current_user)) -> dict:
    """Downloading a template file needs the admin or uploader role."""
    if user["role"] not in DOWNLOAD_ROLES:
        raise HTTPException(status_code=403, detail="Downloading templates needs the admin or uploader role")
    return user
