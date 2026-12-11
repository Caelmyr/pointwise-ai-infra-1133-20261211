import hashlib
import json
import re
from fractions import Fraction

P = 65537
KEY = re.compile(r"[a-z][a-z0-9-]{0,39}\Z")


class Fault(Exception):
    def __init__(self, code, detail, status=409, extra=None):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status
        self.extra = extra or {}

    def payload(self):
        payload = {"error": self.code, "detail": self.detail}
        payload.update(self.extra)
        return payload


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def require(condition, code, detail, status=400):
    if not condition:
        raise Fault(code, detail, status)


def key(value, field):
    require(isinstance(value, str) and KEY.fullmatch(value), "key", f"Invalid {field}")
    return value


def integer(value, field, high, low=0):
    require(
        type(value) is int and low <= value <= high,
        "integer",
        f"{field} must be an integer from {low} to {high}",
    )
    return value


def fields(value, names):
    require(
        isinstance(value, dict) and value.keys() == set(names.split()),
        "fields",
        f"Expected fields {names}",
    )
    return value


def ratio(value):
    require(
        type(value) is int or isinstance(value, str), "rational", "Expected exact scalar"
    )
    try:
        return Fraction(value)
    except (ValueError, ZeroDivisionError):
        raise Fault("rational", "Invalid exact scalar", 400) from None


def scalar(value):
    value = Fraction(value)
    return value.numerator if value.denominator == 1 else str(value)
