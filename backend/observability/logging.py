"""Structured JSON logging with trace IDs and secret redaction."""

from __future__ import annotations

import logging
import sys
import uuid
from contextvars import ContextVar
from typing import Any

import structlog

from backend.core.secrets_scan import redact

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")


def new_trace_id() -> str:
    return uuid.uuid4().hex[:16]


def _add_trace(_: Any, __: str, event: Any) -> Any:
    event.setdefault("trace_id", trace_id_var.get())
    from backend.observability.tracing import current_otel_trace_id

    if otel := current_otel_trace_id():
        event.setdefault("otel_trace_id", otel)
    return event


def _redact_processor(_: Any, __: str, event: Any) -> Any:
    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return redact(v)
        if isinstance(v, dict):
            return {k: ("[REDACTED]" if _sensitive_key(k) else walk(x)) for k, x in v.items()}
        if isinstance(v, list | tuple):
            return [walk(x) for x in v]
        return v

    return {k: ("[REDACTED]" if _sensitive_key(k) else walk(v)) for k, v in event.items()}


def _sensitive_key(k: Any) -> bool:
    k = str(k).lower()
    return (
        any(s in k for s in ("authorization", "api_key", "apikey", "password", "secret", "token", "cookie"))
        and not k.startswith("tokens_")
        and k not in ("tokens", "total_tokens", "prompt_tokens", "completion_tokens", "max_tokens")
    )


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level.upper(), force=True)
    for noisy in ("httpx", "httpcore", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            _add_trace,
            _redact_processor,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        cache_logger_on_first_use=False,
    )


def get_logger(name: str = "devpilot") -> Any:
    return structlog.get_logger(name)
