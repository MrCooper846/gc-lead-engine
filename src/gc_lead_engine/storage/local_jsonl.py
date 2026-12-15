from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any, ClassVar

from pydantic import BaseModel

from gc_lead_engine.exporters import (
    write_contacts_csv,
    write_crm_csv,
    write_extraction_diagnostics_csv,
    write_odoo_staging_csv,
    write_rejected_contacts_csv,
    write_result_json,
)
from gc_lead_engine.models import (
    Contact,
    ContactGraphState,
    DeepProbeQueueItem,
    FailureRecord,
    FailureType,
    PageVisit,
    RunResult,
)


@dataclass(frozen=True)
class StoredRunPaths:
    run_dir: Path
    result_json: Path
    contacts_csv: Path
    rejected_contacts_csv: Path
    crm_csv: Path
    odoo_staging_csv: Path
    extraction_diagnostics_csv: Path
    trace_jsonl: Path
    page_visits_jsonl: Path
    failures_jsonl: Path


class LocalStorage:
    _locks: ClassVar[dict[Path, Lock]] = {}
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
                        _deep_probe_queue_item(result, homepage_url=website or None),
                    )

        paths = StoredRunPaths(
            run_dir=run_dir,
            result_json=run_dir / "result.json",
            contacts_csv=run_dir / "contacts.csv",
            rejected_contacts_csv=run_dir / "rejected_contacts.csv",
            crm_csv=run_dir / "crm_contacts.csv",
            odoo_staging_csv=run_dir / "odoo_staging_contacts.csv",
            extraction_diagnostics_csv=run_dir / "extraction_diagnostics.csv",
            trace_jsonl=run_dir / "trace.jsonl",
            page_visits_jsonl=run_dir / "page_visits.jsonl",
            failures_jsonl=run_dir / "failures.jsonl",
        )
        write_result_json(result, paths.result_json)
        write_contacts_csv(result, paths.contacts_csv)
        write_rejected_contacts_csv(result, paths.rejected_contacts_csv)
        write_crm_csv(result, paths.crm_csv, website=website, country=country)
        write_odoo_staging_csv(result, paths.odoo_staging_csv, website=website, country=country)
        write_extraction_diagnostics_csv(result, paths.extraction_diagnostics_csv)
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

    def load_previous_trace(self, institution_id: str) -> dict[str, list[str]]:
        failed_urls: set[str] = set()
        page_visits_path = self.storage_dir / "page_visits.jsonl"
        if page_visits_path.exists():
            for line in page_visits_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                visit = PageVisit.model_validate_json(line)
                if visit.institution_id != institution_id:
                    continue
                if _is_failed_page_visit(visit):
                    failed_urls.add(visit.url)

        failures_path = self.storage_dir / "failures.jsonl"
        if failures_path.exists():
            for line in failures_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                failure = FailureRecord.model_validate_json(line)
                if failure.institution_id == institution_id and failure.url:
                    failed_urls.add(failure.url)

        return {"failed_urls": sorted(failed_urls)}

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
            return write_crm_csv(
                result, destination / "crm_contacts.csv", website=website, country=country
            )
        if format_normalized == "odoo-staging":
            return write_odoo_staging_csv(
                result,
                destination / "odoo_staging_contacts.csv",
                website=website,
                country=country,
            )
        if format_normalized == "extraction-diagnostics":
            return write_extraction_diagnostics_csv(
                result, destination / "extraction_diagnostics.csv"
            )
        raise ValueError(
            "format must be one of: csv, json, crm, odoo-staging, extraction-diagnostics"
        )

    def load_deep_probe_queue(self) -> list[DeepProbeQueueItem]:
        queue_path = self.storage_dir / "deep_probe_queue.jsonl"
        if not queue_path.exists():
            return []
        items: list[DeepProbeQueueItem] = []
        for line in queue_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                items.append(DeepProbeQueueItem.model_validate_json(line))
        return sorted(
            items, key=lambda item: (-item.priority, item.attempt_count, item.institution_name)
        )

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

    def write_deep_probe_in_progress(self, item: DeepProbeQueueItem) -> Path:
        path = (
            self.storage_dir
            / "deep_probe_in_progress"
            / f"{_safe_filename(item.institution_id)}.json"
        )
        payload = {
            "claimed_at": datetime.now(UTC).isoformat(),
            "item": _jsonable(item),
        }
        self._write_json(path, payload)
        return path

    def clear_deep_probe_in_progress(self, item: DeepProbeQueueItem) -> None:
        path = (
            self.storage_dir
            / "deep_probe_in_progress"
            / f"{_safe_filename(item.institution_id)}.json"
        )
        if path.exists():
            path.unlink()

    def write_run_checkpoint(
        self,
        state: ContactGraphState,
        *,
        node_name: str,
        sequence: int,
    ) -> Path:
        run_id = state.get("run_id")
        if not run_id:
            raise ValueError("cannot checkpoint state before run_id is initialised")
        started_at = _checkpoint_started_at(state.get("started_at"))
        run_dir = self.runs_dir / started_at.date().isoformat() / run_id
        checkpoints_dir = run_dir / "checkpoints"
        institution = state.get("institution")
        payload = {
            "run_id": run_id,
            "institution_id": getattr(institution, "id", None),
            "institution_name": getattr(institution, "name", None),
            "node_name": node_name,
            "sequence": sequence,
            "created_at": datetime.now(UTC).isoformat(),
            "state": _jsonable(state),
        }
        checkpoint_path = checkpoints_dir / f"{sequence:03d}_{_safe_filename(node_name)}.json"
        self._write_json(checkpoint_path, payload)
        self._write_json(checkpoints_dir / "latest.json", payload)
        return checkpoint_path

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

    @staticmethod
    def _write_json(path: Path, payload: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(f"{path.suffix}.tmp")
        temp_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        temp_path.replace(path)

    @classmethod
    def _lock_for(cls, path: Path) -> Lock:
        with cls._locks_guard:
            lock = cls._locks.get(path)
            if lock is None:
                lock = Lock()
                cls._locks[path] = lock
            return lock


def _deep_probe_queue_item(result: RunResult, *, homepage_url: str | None) -> DeepProbeQueueItem:
    named_emailless_leads = _named_emailless_leads(result)
    if named_emailless_leads:
        preview = "; ".join(_format_named_lead(contact) for contact in named_emailless_leads[:5])
        extra = (
            "" if len(named_emailless_leads) <= 5 else f"; +{len(named_emailless_leads) - 5} more"
        )
        reason = f"Named leads found without email: {preview}{extra}."
        priority = 80
        suggested_next_strategy = "Run deep probe with LLM/search enabled and target staff/profile pages for the named leads."
    else:
        reason = "No approved email contacts found during run."
        priority = 50
        suggested_next_strategy = None

    return DeepProbeQueueItem(
        institution_id=result.institution_id,
        institution_name=result.institution_name,
        homepage_url=homepage_url,
        reason=reason,
        priority=priority,
        failure_summary=(
            f"{len(result.failures)} failures, {len(result.page_visits)} pages visited, "
            f"{len(result.contacts)} contacts retained."
        ),
        suggested_next_strategy=suggested_next_strategy,
    )


def _checkpoint_started_at(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value:
        return datetime.fromisoformat(value)
    return datetime.now(UTC)


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _is_failed_page_visit(visit: PageVisit) -> bool:
    if visit.status_code is not None and visit.status_code >= 400:
        return True
    return visit.failure_type not in {FailureType.NONE, FailureType.LOW_VALUE_PAGE}


def _safe_filename(value: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in {"-", "_"} else "-" for char in str(value))
    return "-".join(part for part in cleaned.split("-") if part) or "item"


def _named_emailless_leads(result: RunResult) -> list[Contact]:
    seen: set[tuple[str, str]] = set()
    leads: list[Contact] = []
    for contact in [*result.contacts, *result.rejected_contacts]:
        if not _is_probeable_named_emailless_contact(contact):
            continue
        key = (contact.name.lower(), contact.role.lower())
        if key in seen:
            continue
        seen.add(key)
        leads.append(contact)
    return leads


def _is_probeable_named_emailless_contact(contact: Contact) -> bool:
    if contact.email or not contact.name or not contact.role:
        return False
    if contact.confidence < 0.45:
        return False
    text = " ".join(str(value or "").strip().lower() for value in (contact.name, contact.role))
    return not any(
        term in text
        for term in (
            "email:",
            "results for",
            "sort filter",
            "where 0 match",
        )
    )


def _format_named_lead(contact: Contact) -> str:
    return f"{contact.name} ({contact.role})"
