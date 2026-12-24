"""Validate the p1 snapshot format used by public/make/recipe-code.js."""
import base64
import json
import re

from .errors import ApiError

FIELDS = ("shell", "tilt", "drop", "dial", "light", "brightness", "paper", "leaf", "bloom", "handle", "power")
LIT = {"shell", "light", "brightness"}
PLANT = {"shell", "leaf", "bloom"}
ALLOWED = {
    "lamp": LIT | {"tilt", "drop", "dial", "paper"},
    "nightlight": LIT, "denim": LIT, "accordion": LIT,
    "moss": PLANT | {"handle"}, "garden": PLANT, "toy": PLANT | {"power"},
    "clock": {"shell", "bloom"}, "frame": {"shell", "bloom"},
    "speaker": {"shell", "dial", "handle"},
}
ITEM_COUNT = 45  # Index range in the fixed p1 item list, independent of catalog sorting.
COLORS = set("""
f4ead5 ffedc4 faf9f4 a1a3a3 c1c7cd 303137 97613f 83543c deac7a 885031 d7ad54
f68a3e f98c49 ffda57 f5aabc d34d73 9f3043 e45445 24468e 88cafa a2ceff 609ae7
ae97dc 28654e 91cfb1 317955 83b869 5eb5b3
""".split())


def field_ok(field, value):
    if field in ("paper", "handle", "power"):
        return isinstance(value, bool)
    if field in ("tilt", "drop"):
        low, high = (-24, 43) if field == "tilt" else (-22, 60)
        return type(value) is int and low <= value <= high
    if field in ("dial", "brightness"):
        low, high = (0, 1.55) if field == "dial" else (0.18, 1)
        return type(value) in (int, float) and low <= value <= high
    if field == "bloom" and value in (None, "#f4b3c2"):
        return True
    if field == "light" and value in ("#ffad52", "#ff823c", "#c7edff"):
        return True
    return isinstance(value, str) and value.startswith("#") and value[1:] in COLORS


def validate_recipe(kind, code):
    def require(test):
        if not test:
            raise ApiError(400, "invalid_recipe")

    require(isinstance(kind, str) and kind in ALLOWED)
    require(isinstance(code, str) and re.fullmatch(r"p1\.[\w-]{8,640}", code, re.ASCII))
    try:
        data = json.loads(base64.urlsafe_b64decode(code[3:] + "==").decode("ascii"))
    except (ValueError, RecursionError):
        raise ApiError(400, "invalid_recipe") from None
    require(isinstance(data, list) and len(data) == 5)
    project, version, designer, edits, items = data
    require(project == kind and type(version) is int and 1 <= version < 10000)
    require(type(designer) is int and -1 <= designer < 6)
    require(isinstance(items, list) and len(items) <= ITEM_COUNT)
    require(all(type(i) is int and 0 <= i < ITEM_COUNT for i in items))
    require(len(set(items)) == len(items))
    require(isinstance(edits, list) and len(edits) <= len(FIELDS))
    seen = set()
    for edit in edits:
        require(isinstance(edit, list) and len(edit) == 2)
        index, value = edit
        require(type(index) is int and 0 <= index < len(FIELDS) and index not in seen)
        seen.add(index)
        field = FIELDS[index]
        require(field in ALLOWED[kind] and field_ok(field, value))
    return data
