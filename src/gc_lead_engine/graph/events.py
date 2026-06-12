from __future__ import annotations

from gc_lead_engine.models import FailureRecord, FailureType, TraceEvent


def trace_event(
    *,
    run_id: str,
    node_name: str,
    message: str,
    institution_id: str | None = None,
    data: dict | None = None,
) -> TraceEvent:
    return TraceEvent(
        run_id=run_id,
        institution_id=institution_id,
        node_name=node_name,
        message=message,
        data=data or {},
    )


def failure_record(
    *,
    run_id: str,
    node_name: str,
    failure_type: FailureType,
    message: str,
    institution_id: str | None = None,
    url: str | None = None,
    recoverable: bool = True,
) -> FailureRecord:
    return FailureRecord(
        run_id=run_id,
        institution_id=institution_id,
        node_name=node_name,
        failure_type=failure_type,
        message=message,
        url=url,
        recoverable=recoverable,
    )
