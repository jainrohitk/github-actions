import json
import math
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts import canary_guard
from scripts.canary_guard import check_canary, metric_value


def sample(value: str) -> dict[str, object]:
    return {
        "status": "success",
        "data": {"resultType": "vector", "result": [{"value": [0, value]}]},
    }


def test_canary_accepts_exact_thresholds() -> None:
    check_canary(100, 99, 0.5)
    assert metric_value(sample("100")) == 100


@pytest.mark.parametrize(
    "values",
    [
        (99, 99, 0.1),
        (100, 98, 0.1),
        (100, 100, 0.501),
        (100, 101, 0.1),
        (100, 100, math.nan),
        (100, -1, 0.1),
    ],
)
def test_canary_blocks_failed_thresholds_and_bad_data(values: tuple[float, float, float]) -> None:
    with pytest.raises(ValueError):
        check_canary(*values)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"status": "error"},
        {"status": "success", "data": {}},
        {"status": "success", "data": {"resultType": "vector", "result": []}},
        sample("NaN"),
        sample("Inf"),
        sample("-1"),
        sample("garbage"),
    ],
)
def test_missing_or_invalid_telemetry_never_passes(payload: object) -> None:
    with pytest.raises(ValueError):
        metric_value(payload)


def test_guard_queries_share_one_evaluation_time(monkeypatch) -> None:
    values = iter(["100", "99", "0.5"])
    clock = iter([1.0, 2.0, 3.0])
    parameters: list[dict[str, list[str]]] = []

    def fake_urlopen(url: str, timeout: int) -> BytesIO:
        parameters.append(parse_qs(urlsplit(url).query))
        return BytesIO(json.dumps(sample(next(values))).encode())

    monkeypatch.setattr(canary_guard, "urlopen", fake_urlopen)
    monkeypatch.setattr(canary_guard.time, "time", lambda: next(clock))
    canary_guard.run_guard("https://prometheus.example.com", "dev", "green")
    assert len(parameters) == 3
    assert all("time" in query for query in parameters)
    assert len({query["time"][0] for query in parameters}) == 1
