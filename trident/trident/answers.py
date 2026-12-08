"""Spotlight instant answers: arithmetic ("12*7+3", "15% of 80") and unit conversion ("5 km in mi", "70f to c", "2 gb in mb").
Pure functions; no network. answer(q) -> (shown text, text to copy) or None."""
import re

# factor to the base unit of each kind
UNITS = {
    "length": {"mm": .001, "cm": .01, "m": 1, "km": 1000, "in": .0254, "inch": .0254, "inches": .0254, "ft": .3048, "foot": .3048, "feet": .3048, "yd": .9144, "yard": .9144, "yards": .9144, "mi": 1609.344, "mile": 1609.344, "miles": 1609.344},
    "mass": {"mg": .001, "g": 1, "kg": 1000, "oz": 28.349523125, "lb": 453.59237, "lbs": 453.59237, "pound": 453.59237, "pounds": 453.59237, "st": 6350.29318, "t": 1e6, "ton": 1e6},
    "volume": {"ml": .001, "l": 1, "liter": 1, "litre": 1, "liters": 1, "tsp": .00492892, "tbsp": .0147868, "cup": .2365882365, "cups": .2365882365, "pt": .473176473, "qt": .946352946, "gal": 3.785411784, "gallon": 3.785411784, "gallons": 3.785411784, "floz": .0295735295625},
    "data": {"b": 1, "byte": 1, "bytes": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12, "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3, "tib": 1024 ** 4},
    "time": {"ms": .001, "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1, "min": 60, "mins": 60, "minute": 60, "minutes": 60, "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600, "day": 86400, "days": 86400, "week": 604800, "weeks": 604800, "year": 31557600, "years": 31557600},
    "speed": {"mph": .44704, "kph": 1 / 3.6, "kmh": 1 / 3.6, "km/h": 1 / 3.6, "m/s": 1, "knot": .514444, "knots": .514444},
}
TEMP = {"c": "c", "°c": "c", "celsius": "c", "f": "f", "°f": "f", "fahrenheit": "f", "k": "k", "kelvin": "k"}
CONV = re.compile(r"^\s*(-?[\d.,]+)\s*([a-z°/]+)\s+(?:in|to|as|=)\s+([a-z°/]+)\s*$")


def fmt(x):
    if abs(x) >= 1e15 or (x and abs(x) < 1e-6): return f"{x:.6g}"
    s = f"{x:,.6f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def convert(q):
    m = CONV.match(q.lower())
    if not m: return None
    n, a, b = float(m.group(1).replace(",", "")), m.group(2), m.group(3)
    if a in TEMP and b in TEMP:
        c = {"c": n, "f": (n - 32) * 5 / 9, "k": n - 273.15}[TEMP[a]]
        r = {"c": c, "f": c * 9 / 5 + 32, "k": c + 273.15}[TEMP[b]]
        return f"{fmt(n)} {a.upper()} = {fmt(r)} {b.upper()}", fmt(r)
    for table in UNITS.values():
        if a in table and b in table:
            r = n * table[a] / table[b]
            return f"{fmt(n)} {a} = {fmt(r)} {b}", fmt(r)
    return None


def calc(q):
    s = q.strip().lower().replace(",", "")
    m = re.match(r"^([\d.]+)\s*%\s*of\s*([\d.]+)$", s)
    if m: r = float(m.group(1)) / 100 * float(m.group(2)); return f"{m.group(1)}% of {m.group(2)} = {fmt(r)}", fmt(r)
    if not re.search(r"\d", s) or not re.search(r"[-+*/^×÷%()]|sqrt|sin|cos|tan|log", s) or re.fullmatch(r"[\d.]+", s): return None   # a bare number isn't a question
    from trident.apps.small import calc_eval
    try: r = calc_eval(s)
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError, KeyError): return None
    if isinstance(r, complex): return None
    return f"{q.strip()} = {fmt(r)}", fmt(r)


def answer(q):
    return convert(q) or calc(q) if q and len(q) <= 120 else None


if __name__ == "__main__":
    assert answer("5 km in mi")[1] == "3.106856", answer("5 km in mi")
    assert answer("212 f to c")[1] == "100"
    assert answer("2 gb in mb")[1] == "2,000"
    assert answer("12*7+3")[1] == "87"
    assert answer("15% of 80")[1] == "12"
    assert answer("1/0") is None and answer("firefox") is None and answer("42") is None
    assert answer("__import__('os')") is None
    print("answers selftest ok")
