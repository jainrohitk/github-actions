import logging

import pytest

from fixed_income.app import create_app


@pytest.fixture
def app():
    application = create_app()
    application.config["TESTING"] = True
    yield application
    application.extensions["tracer_provider"].shutdown()


def test_health_and_headers(app) -> None:
    client = app.test_client()
    for path in ("/health/live", "/health/ready"):
        response = client.get(path)
        assert response.json == {"status": "ok"}
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Request-ID"]


def test_price_and_metrics(app, caplog) -> None:
    client = app.test_client()
    with caplog.at_level(logging.INFO):
        response = client.post(
            "/api/v1/bonds/price",
            json={"face_value": "1000", "coupon_rate": 5, "yield_rate": 5, "years": 5},
        )
    assert response.status_code == 200
    assert response.json["price"] == "1000.00"
    assert response.json["currency"] == "USD"
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    assert '"event": "http_request"' in caplog.text
    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    expected = 'http_requests_total{method="POST",route="/api/v1/bonds/price",status="200"} 1.0'
    assert expected in metrics.text
    assert "http_request_duration_seconds_bucket" in metrics.text


@pytest.mark.parametrize(
    ("kwargs", "status"),
    [
        ({"json": {}}, 400),
        ({"data": "{", "content_type": "application/json"}, 400),
        ({"data": "not json", "content_type": "text/plain"}, 415),
        ({"data": "x" * 17000, "content_type": "application/json"}, 413),
    ],
)
def test_invalid_requests_are_explicit(app, kwargs, status, caplog) -> None:
    with caplog.at_level(logging.WARNING):
        response = app.test_client().post("/api/v1/bonds/price", **kwargs)
    assert response.status_code == status
    assert response.json["error"]
    assert response.json["request_id"] == response.headers["X-Request-ID"]
    if kwargs == {"json": {}}:
        assert '"event": "invalid_price_request"' in caplog.text


def test_unknown_route_and_method(app) -> None:
    client = app.test_client()
    assert client.get("/missing").status_code == 404
    assert client.get("/api/v1/bonds/price").status_code == 405
    assert 'route="unmatched"' in client.get("/metrics").text


def test_optional_otlp_exporter(monkeypatch) -> None:
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318/")
    application = create_app()
    assert application.test_client().get("/health/ready").status_code == 200
    application.extensions["tracer_provider"].shutdown()
