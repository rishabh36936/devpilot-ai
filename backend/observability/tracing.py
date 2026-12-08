"""OpenTelemetry tracing: FastAPI + httpx auto-instrumentation and explicit spans for agents, RAG, MCP and LLM calls.

Export is OFF unless OTEL_EXPORTER_OTLP_ENDPOINT is set (e.g. Grafana Cloud / Jaeger free tier). Spans carry names,
timings and non-sensitive attributes only; prompts, chain-of-thought and secrets are never attached.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

from backend.core.config import Settings
from backend.core.secrets_scan import redact

_tracer = trace.get_tracer("devpilot")
_configured = False


def setup_tracing(settings: Settings, app: Any = None, *, exporter: SpanExporter | None = None) -> None:
    """Idempotent. `exporter` lets tests capture spans in-memory."""
    global _configured
    if _configured and exporter is None:
        return
    provider = TracerProvider(resource=Resource.create({"service.name": settings.otel_service_name}))
    if exporter is not None:
        provider.add_span_processor(SimpleSpanProcessor(exporter))
    elif settings.otel_exporter_otlp_endpoint:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)))
    trace.set_tracer_provider(provider)
    global _tracer
    _tracer = provider.get_tracer("devpilot")
    if app is not None:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor

        FastAPIInstrumentor.instrument_app(app, excluded_urls="health")
        HTTPXClientInstrumentor().instrument()
    _configured = True


@contextmanager
def span(name: str, **attrs: Any) -> Iterator[Any]:
    """Child span; exceptions are recorded then re-raised. Attribute values are redacted + truncated."""
    with _tracer.start_as_current_span(name) as sp:
        for k, v in attrs.items():
            sp.set_attribute(k, redact(str(v))[:300] if not isinstance(v, int | float | bool) else v)
        try:
            yield sp
        except Exception as e:
            sp.record_exception(e)
            sp.set_status(trace.Status(trace.StatusCode.ERROR, type(e).__name__))
            raise


def current_otel_trace_id() -> str:
    ctx = trace.get_current_span().get_span_context()
    return f"{ctx.trace_id:032x}" if ctx and ctx.is_valid else ""
