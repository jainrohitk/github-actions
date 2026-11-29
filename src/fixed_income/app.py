import json
import logging
import os
import time
from uuid import uuid4

from flask import Flask, Response, g, jsonify, request
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from werkzeug.exceptions import HTTPException

from fixed_income.pricing import price_bond

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def create_app() -> Flask:
    app = Flask(__name__)
    for handler in app.logger.handlers:
        handler.setFormatter(logging.Formatter("%(message)s"))
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024

    provider = TracerProvider(resource=Resource.create({"service.name": "fixed-income-api"}))
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    if endpoint:
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces"))
        )
    app.extensions["tracer_provider"] = provider
    tracer = provider.get_tracer(__name__)

    registry = CollectorRegistry()
    requests = Counter(
        "http_requests_total", "HTTP requests", ["method", "route", "status"], registry=registry
    )
    latency = Histogram(
        "http_request_duration_seconds", "HTTP latency", ["route"], registry=registry
    )

    @app.before_request
    def start_request() -> None:
        g.started = time.monotonic()
        g.request_id = str(uuid4())

    @app.after_request
    def finish_request(response: Response) -> Response:
        route = request.url_rule.rule if request.url_rule else "unmatched"
        duration = time.monotonic() - g.started
        requests.labels(request.method, route, str(response.status_code)).inc()
        latency.labels(route).observe(duration)
        response.headers["X-Request-ID"] = g.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "request_id": g.request_id,
                    "method": request.method,
                    "route": route,
                    "status": response.status_code,
                    "duration_seconds": round(duration, 6),
                    "trace_id": g.get("trace_id"),
                }
            )
        )
        return response

    @app.errorhandler(HTTPException)
    def http_error(error: HTTPException) -> tuple[Response, int]:
        return jsonify(error=error.description, request_id=g.request_id), error.code or 500

    @app.get("/health/live")
    @app.get("/health/ready")
    def health() -> Response:
        return jsonify(status="ok")

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)

    @app.post("/api/v1/bonds/price")
    def bond_price() -> tuple[Response, int]:
        with tracer.start_as_current_span("price_bond") as span:
            g.trace_id = f"{span.get_span_context().trace_id:032x}"
            try:
                price = price_bond(request.get_json())
            except ValueError as error:
                span.set_status(trace.Status(trace.StatusCode.ERROR, str(error)))
                logger.warning(
                    json.dumps(
                        {
                            "event": "invalid_price_request",
                            "request_id": g.request_id,
                            "error": str(error),
                        }
                    )
                )
                return jsonify(error=str(error), request_id=g.request_id), 400
            return jsonify(price=price, currency="USD", request_id=g.request_id), 200

    return app
