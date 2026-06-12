from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DeepProbeQueueItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_id: str
    institution_name: str
    homepage_url: str | None = None

    reason: str
    priority: int = Field(default=50, ge=0, le=100)
    attempt_count: int = Field(default=0, ge=0)

    last_attempt_at: datetime | None = None
    next_attempt_at: datetime | None = None

    failure_summary: str | None = None
    suggested_next_strategy: str | None = None
