from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from pydantic import BaseModel

from gc_lead_engine.exporters import (
    write_contacts_csv,
    write_crm_csv,
    write_rejected_contacts_csv,
    write_result_json,
)
from gc_lead_engine.models import DeepProbeQueueItem, RunResult


@dataclass(frozen=True)
class StoredRunPaths:
    run_dir: Path
    result_json: Path
    contacts_csv: Path
    rejected_contacts_csv: Path
    crm_csv: Path
    trace_jsonl: Path
    page_visits_jsonl: Path
    failures_jsonl: Path


class LocalStorage:
    _locks: dict[Path, Lock] = {}
    _locks_guard = Lock()

    def __init__(self, root: str | Path = ".", *, write_aggregate_indexes: bool = True) -> None:
        self.root = Path(root)
        self.storage_dir = self.root / ".storage"
        self.runs_dir = self.root / "runs"
        self.write_aggregate_indexes = write_aggregate_indexes
        self._storage_lock = self._lock_for(self.storage_dir.resolve())

    def persist_run_result(
        self,
        result: RunResult,
        *,
        website: str = "",
        country: str = "",
    ) -> StoredRunPaths:
        run_dir = self._run_dir(result)
        run_dir.mkdir(parents=True, exist_ok=True)

        if self.write_aggregate_indexes:
            self.storage_dir.mkdir(parents=True, exist_ok=True)
            with self._storage_lock:
                self._append_jsonl(self.storage_dir / "runs.jsonl", result)
                for contact in result.contacts:
                    self._append_jsonl(self.storage_dir / "contacts.jsonl", contact)
                for contact in result.rejected_contacts:
                    self._append_jsonl(self.storage_dir / "rejected_contacts.jsonl", contact)
                for event in result.trace:
                    self._append_jsonl(self.storage_dir / "traces.jsonl", event)
                for visit in result.page_visits:
                    self._append_jsonl(self.storage_dir / "page_visits.jsonl", visit)
                for failure in result.failures:
                    self._append_jsonl(self.storage_dir / "failures.jsonl", failure)
                if result.needs_deep_probe:
                    self._append_jsonl(
                        self.storage_dir / "deep_probe_queue.jsonl",
                        DeepProbeQueueItem(
                            institution_id=result.institution_id,
                            institution_name=result.institution_name,
                            homepage_url=website or None,
                            reason="No approved contacts found during run.",
                            failure_summary=(
                                f"{len(result.failures)} failures, "
                                f"{len(result.page_visits)} pages visited."
                            ),
                        ),
                    )

        paths = StoredRunPaths(
            run_dir=run_dir,
            result_json=run_dir / "result.json",
            contacts_csv=run_dir / "contacts.csv",
            rejected_contacts_csv=run_dir / "rejected_contacts.csv",
            crm_csv=run_dir / "crm_contacts.csv",
            trace_jsonl=run_dir / "trace.jsonl",
            page_visits_jsonl=run_dir / "page_visits.jsonl",
            failures_jsonl=run_dir / "failures.jsonl",
        )
        write_result_json(result, paths.result_json)
        write_contacts_csv(result, paths.contacts_csv)
        write_rejected_contacts_csv(result, paths.rejected_contacts_csv)
        write_crm_csv(result, paths.crm_csv, website=website, country=country)
        self._write_jsonl(paths.trace_jsonl, result.trace)
        self._write_jsonl(paths.page_visits_jsonl, result.page_visits)
        self._write_jsonl(paths.failures_jsonl, result.failures)
        return paths

    def load_run_result(self, run_id: str) -> RunResult:
        result_path = self.find_run_result_path(run_id)
        if result_path is not None:
            return RunResult.model_validate_json(result_path.read_text(encoding="utf-8"))

        runs_jsonl = self.storage_dir / "runs.jsonl"
        if runs_jsonl.exists():
            for line in runs_jsonl.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                result = RunResult.model_validate_json(line)
                if result.run_id == run_id:
                    return result
        raise FileNotFoundError(f"Run result not found: {run_id}")

    def find_run_result_path(self, run_id: str) -> Path | None:
        if not self.runs_dir.exists():
            return None
        matches = sorted(self.runs_dir.glob(f"*/{run_id}/result.json"))
        return matches[-1] if matches else None

    def export_run_result(
        self,
        run_id: str,
        *,
        output_dir: str | Path | None = None,
        format: str = "csv",
        website: str = "",
        country: str = "",
    ) -> Path:
        result = self.load_run_result(run_id)
        destination = Path(output_dir) if output_dir else self._run_dir(result)
        format_normalized = format.strip().lower()
        if format_normalized == "json":
            return write_result_json(result, destination / "result.json")
        if format_normalized == "csv":
            return write_contacts_csv(result, destination / "contacts.csv")
        if format_normalized == "crm":
            return write_crm_csv(result, destination / "crm_contacts.csv", website=website, country=country)
        raise ValueError("format must be one of: csv, json, crm")

    def load_deep_probe_queue(self) -> list[DeepProbeQueueItem]:
        queue_path = self.storage_dir / "deep_probe_queue.jsonl"
        if not queue_path.exists():
            return []
        items: list[DeepProbeQueueItem] = []
        for line in queue_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append(DeepProbeQueueItem.model_validate_json(line))
        return sorted(items, key=lambda item: (-item.priority, item.attempt_count, item.institution_name))

    def write_deep_probe_queue(self, items: list[DeepProbeQueueItem]) -> Path:
        queue_path = self.storage_dir / "deep_probe_queue.jsonl"
        with self._storage_lock:
            self._write_jsonl(queue_path, items)
        return queue_path

    def claim_deep_probe_items(self, limit: int) -> list[DeepProbeQueueItem]:
        with self._storage_lock:
            queue = self.load_deep_probe_queue()
            selected = queue[:limit]
            remaining = queue[limit:]
            self._write_jsonl(self.storage_dir / "deep_probe_queue.jsonl", remaining)
            return selected

    def rebuild_aggregate_indexes(self) -> None:
        """Future rebuild hook; per-run artifacts are already the source of truth."""
        raise NotImplementedError("aggregate index rebuilding is not implemented yet")

    def _run_dir(self, result: RunResult) -> Path:
        date_part = result.started_at.date().isoformat()
        return self.runs_dir / date_part / result.run_id

    @staticmethod
    def _append_jsonl(path: Path, model: BaseModel) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(model.model_dump_json())
            handle.write("\n")

    @staticmethod
    def _write_jsonl(path: Path, models: list[BaseModel]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(f"{path.suffix}.tmp")
        with temp_path.open("w", encoding="utf-8") as handle:
            for model in models:
                handle.write(model.model_dump_json())
                handle.write("\n")
        temp_path.replace(path)

    @classmethod
    def _lock_for(cls, path: Path) -> Lock:
        with cls._locks_guard:
            lock = cls._locks.get(path)
            if lock is None:
                lock = Lock()
                cls._locks[path] = lock
            return lock
