from decimal import Decimal

import pytest

from fixed_income.pricing import price_bond


def bond(**changes: object) -> dict[str, object]:
    return {"face_value": "1000", "coupon_rate": "5", "yield_rate": "5", "years": 10} | changes


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, "1000.00"),
        ({"coupon_rate": 0, "yield_rate": 10, "years": 2}, "826.45"),
        ({"yield_rate": 0, "years": 2}, "1100.00"),
        ({"face_value": "1.005", "coupon_rate": 0, "yield_rate": 0}, "1.00"),
        ({"face_value": "1.015", "coupon_rate": 0, "yield_rate": 0}, "1.02"),
        ({"face_value": "0.01", "coupon_rate": 0, "yield_rate": 0, "years": 100}, "0.01"),
    ],
)
def test_cash_flows(changes: dict[str, object], expected: str) -> None:
    assert price_bond(bond(**changes)) == expected


def test_price_falls_when_yield_rises() -> None:
    assert Decimal(price_bond(bond(yield_rate=8))) < Decimal(price_bond(bond(yield_rate=3)))


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        bond(extra=1),
        bond(years=True),
        bond(years=1.5),
        bond(years=0),
        bond(years=101),
        bond(face_value=True),
        bond(face_value=[]),
        bond(face_value="abc"),
        bond(face_value="NaN"),
        bond(face_value="Infinity"),
        bond(face_value="1" * 33),
        bond(face_value=0),
        bond(face_value=1000000001),
        bond(coupon_rate=-1),
        bond(coupon_rate=101),
        bond(yield_rate=-1),
        bond(yield_rate=101),
        bond(face_value="1e-999999"),
        bond(face_value="1e999999"),
    ],
)
def test_rejects_invalid_inputs(payload: object) -> None:
    with pytest.raises(ValueError):
        price_bond(payload)
