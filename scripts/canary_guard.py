import json
import math
import re
import sys
import time
from urllib.parse import urlencode
from urllib.request import urlopen


def metric_value(payload: object) -> float:
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise ValueError("Prometheus query failed")
    data = payload.get("data")
    if not isinstance(data, dict) or data.get("resultType") != "vector":
        raise ValueError("Expected a Prometheus instant vector")
    results = data.get("result")
    if not isinstance(results, list) or len(results) != 1:
        raise ValueError("Missing or ambiguous canary telemetry")
    result = results[0]
    if not isinstance(result, dict) or not isinstance(result.get("value"), list):
        raise ValueError("Invalid metric sample")
    sample = result["value"]
    if len(sample) != 2:
        raise ValueError("Invalid metric sample shape")
    value = float(sample[1])
    if not math.isfinite(value) or value < 0:
        raise ValueError("Metric must be finite and nonnegative")
    return value


def check_canary(total: float, non_errors: float, latency: float) -> None:
    if not all(math.isfinite(value) and value >= 0 for value in (total, non_errors, latency)):
        raise ValueError("Invalid canary measurements")
    if total < 100:
        raise ValueError("Canary needs at least 100 pricing requests in the last 5 minutes")
    if non_errors > total:
        raise ValueError("Inconsistent canary request counts")
    if (total - non_errors) / total > 0.01:
        raise ValueError("Canary 5xx error rate exceeds 1%")
    if latency > 0.5:
        raise ValueError("Canary p95 latency exceeds 500ms")


def run_guard(endpoint: str, namespace: str, slot: str) -> None:
    if not re.fullmatch(r"dev|qa|uat|staging|production", namespace) or slot not in {
        "blue",
        "green",
    }:
        raise ValueError("Invalid namespace or slot")
    if not endpoint.startswith(("https://", "http://")):
        raise ValueError("Prometheus endpoint must use HTTP(S)")
    labels = f'namespace="{namespace}",slot="{slot}",route="/api/v1/bonds/price"'
    evaluation_time = time.time()

    def query(expression: str) -> float:
        parameters = urlencode({"query": expression, "time": str(evaluation_time)})
        url = f"{endpoint.rstrip('/')}/api/v1/query?{parameters}"
        with urlopen(url, timeout=15) as response:  # noqa: S310  # nosec B310 - HTTP(S) validated above
            return metric_value(json.load(response))

    total = query(f"sum(increase(http_requests_total{{{labels}}}[5m]))")
    non_errors = query(f'sum(increase(http_requests_total{{{labels},status!~"5.."}}[5m]))')
    latency = query(
        "histogram_quantile(0.95, sum by (le) "
        f"(rate(http_request_duration_seconds_bucket{{{labels}}}[5m])))"
    )
    check_canary(total, non_errors, latency)
    print(f"Canary passed: requests={total:.0f}, non_5xx={non_errors:.0f}, p95={latency:.3f}s")


if __name__ == "__main__":
    run_guard(*sys.argv[1:4])
