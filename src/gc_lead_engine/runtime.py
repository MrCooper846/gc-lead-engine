from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class RuntimeContext:
    """Live execution resources that should not be serialized into graph state."""

    storage: Any | None = None
    artifact_writer: Any | None = None
    logger: Any | None = None
    http_client: Any | None = None
    async_http_client: Any | None = None
    http_semaphore: Any | None = None
    playwright_semaphore: Any | None = None
    llm_semaphore: Any | None = None
    domain_limiters: dict[str, Any] = field(default_factory=dict)
    run_settings: dict[str, Any] = field(default_factory=dict)
