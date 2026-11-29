from decimal import Decimal, InvalidOperation, localcontext


def price_bond(payload: object) -> str:
    """Price annual coupon cash flows; rates are percentages, not fractions."""
    if not isinstance(payload, dict):
        raise ValueError("Request must be a JSON object")
    required = {"face_value", "coupon_rate", "yield_rate", "years"}
    if set(payload) != required:
        raise ValueError("Provide exactly face_value, coupon_rate, yield_rate and years")

    years = payload["years"]
    if isinstance(years, bool) or not isinstance(years, int) or not 1 <= years <= 100:
        raise ValueError("years must be an integer between 1 and 100")

    numbers: dict[str, Decimal] = {}
    for name in ("face_value", "coupon_rate", "yield_rate"):
        value = payload[name]
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"{name} must be a finite number")
        if len(str(value)) > 32:
            raise ValueError(f"{name} exceeds the supported precision")
        try:
            number = Decimal(str(value))
        except InvalidOperation as error:
            raise ValueError(f"{name} must be a finite number") from error
        if not number.is_finite():
            raise ValueError(f"{name} must be a finite number")
        minimum = Decimal("0.01") if name == "face_value" else Decimal(0)
        maximum = Decimal("1000000000") if name == "face_value" else Decimal(100)
        if not minimum <= number <= maximum:
            raise ValueError(f"{name} must be between {minimum} and {maximum}")
        numbers[name] = number

    with localcontext() as context:
        context.prec = 40
        face = numbers["face_value"]
        coupon = face * numbers["coupon_rate"] / 100
        discount = 1 + numbers["yield_rate"] / 100
        price = sum((coupon / discount**year for year in range(1, years + 1)), Decimal(0))
        price += face / discount**years
        return format(price.quantize(Decimal("0.01")), "f")
