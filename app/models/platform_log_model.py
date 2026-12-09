# app\models\platform_log_model.py
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class PlatformLog(SQLModel, table=True):
    __tablename__ = "platform_logs"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    actor_id: Optional[uuid.UUID] = Field(default=None, index=True)
    actor_name: Optional[str] = Field(default=None, max_length=255)
    actor_email: Optional[str] = Field(default=None, max_length=255)
    category: str = Field(index=True, max_length=50)
    action: str = Field(index=True, max_length=50)
    target_type: Optional[str] = Field(default=None, max_length=50)
    target_id: Optional[str] = Field(default=None, max_length=100)
    message: str
    ip_address: Optional[str] = Field(default=None, max_length=64)
    metadata_json: Optional[dict[str, Any]] = Field(
        default=None,
        sa_column=Column(JSONB, nullable=True),
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        index=True,
    )
