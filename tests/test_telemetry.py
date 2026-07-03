"""Tests for OpenTelemetry export."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from nirmaan.config import TelemetryConfig
from nirmaan.telemetry import export_event, setup_telemetry, shutdown_telemetry


@pytest.fixture(autouse=True)
def _reset_telemetry():
    shutdown_telemetry()
    yield
    shutdown_telemetry()


def test_setup_telemetry_disabled():
    cfg = TelemetryConfig(enabled=False, endpoint="http://localhost:4318/v1/traces")
    assert setup_telemetry(cfg) is False


def test_setup_telemetry_without_otel_package():
    import nirmaan.telemetry as tele

    tele._initialized = False
    cfg = TelemetryConfig(enabled=True, endpoint="http://localhost:4318/v1/traces")
    real_import = __import__

    def guarded_import(name, *args, **kwargs):
        if name.startswith("opentelemetry"):
            raise ImportError("no otel")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=guarded_import):
        tele._initialized = False
        assert setup_telemetry(cfg) is False


def test_setup_and_export_with_otel():
    pytest.importorskip("opentelemetry")
    cfg = TelemetryConfig(
        enabled=True,
        service_name="nirmaan-test",
        endpoint="http://localhost:4318/v1/traces",
    )
    assert setup_telemetry(cfg) is True
    export_event(
        {
            "ts": "2026-01-01T00:00:00+00:00",
            "session_id": "demo",
            "kind": "tool_call",
            "data": {"name": "read_file", "count": 1, "meta": {"path": "a.py"}},
        }
    )


def test_resolve_endpoint_from_env(monkeypatch):
    pytest.importorskip("opentelemetry")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4318/v1/traces")

    cfg = TelemetryConfig(enabled=True, endpoint=None)
    with patch(
        "opentelemetry.exporter.otlp.proto.http.trace_exporter.OTLPSpanExporter"
    ) as mock_exporter:
        mock_exporter.return_value = MagicMock()
        setup_telemetry(cfg)
        mock_exporter.assert_called_once()
        assert mock_exporter.call_args.kwargs["endpoint"] == "http://collector:4318/v1/traces"
