from __future__ import annotations

from pathlib import Path

from gc_lead_engine.models import RunResult


def write_result_json(result: RunResult, output_path: str | Path) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    return path
