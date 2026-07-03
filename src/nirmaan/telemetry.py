"""OpenTelemetry export for session events."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from nirmaan.config import TelemetryConfig

logger = logging.getLogger("nirmaan.telemetry")

_tracer = None
_provider = None
_initialized = False


def _resolve_endpoint(config: TelemetryConfig) -> str | None:
    if config.endpoint:
        return config.endpoint
    return os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")


def _resolve_service_name(config: TelemetryConfig) -> str:
    return os.environ.get("OTEL_SERVICE_NAME") or config.service_name


def setup_telemetry(config: TelemetryConfig) -> bool:
    global _tracer, _provider, _initialized
    if not config.enabled:
        return False
    if _initialized:
        return _tracer is not None
    try:
        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        logger.warning(
            "OpenTelemetry not installed — pip install nirmaan[otel]"
        )
        _initialized = True
        return False

    endpoint = _resolve_endpoint(config)
    service_name = _resolve_service_name(config)
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    headers = config.headers or {}
    if endpoint:
        exporter = OTLPSpanExporter(endpoint=endpoint, headers=headers)
        provider.add_span_processor(BatchSpanProcessor(exporter))
    else:
        logger.warning(
            "OpenTelemetry enabled but no endpoint configured "
            "(set telemetry.endpoint or OTEL_EXPORTER_OTLP_ENDPOINT)"
        )
    trace.set_tracer_provider(provider)
    _provider = provider
    _tracer = trace.get_tracer("nirmaan")
    _initialized = True
    logger.info("OpenTelemetry enabled (endpoint=%s)", endpoint or "none")
    return True


def shutdown_telemetry() -> None:
    """Flush pending spans and shut down the tracer provider."""
    global _tracer, _provider, _initialized
    if _provider is not None:
        try:
            _provider.shutdown()
        except Exception as exc:
            logger.debug("Telemetry shutdown: %s", exc)
    _tracer = None
    _provider = None
    _initialized = False


def export_event(event: dict[str, Any]) -> None:
    if _tracer is None:
        return
    kind = str(event.get("kind", "event"))
    data = event.get("data", {})
    with _tracer.start_as_current_span(f"nirmaan.{kind}") as span:
        span.set_attribute("nirmaan.session_id", str(event.get("session_id", "")))
        span.set_attribute("nirmaan.ts", str(event.get("ts", "")))
        if isinstance(data, dict):
            for key, value in data.items():
                attr = f"nirmaan.{key}"
                if isinstance(value, (str, int, float, bool)):
                    span.set_attribute(attr, value)
                elif value is not None:
                    span.set_attribute(attr, json.dumps(value, default=str))
