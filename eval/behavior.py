"""Bounded response scoring and per-category aggregation."""

import ast
import json
import unicodedata
import warnings


_CATEGORIES = frozenset(
    "reasoning code multilingual instruction json knowledge ambiguity consistency".split()
)
_FIELDS = {"id", "category", "prompt", "rule", "expected"}
_SLUG = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")


def _invalid():
    raise ValueError("invalid input") from None


def _scalar_text(value):
    return type(value) is str and not any(
        "\ud800" <= char <= "\udfff" for char in value
    )


def _fits(text, limit):
    if len(text) > limit:
        return False
    try:
        return len(text.encode("utf-8")) <= limit
    except UnicodeEncodeError:
        return False


def _normal(text):
    return unicodedata.normalize("NFC", text.strip())


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        _invalid()
    return result


def _reject_number(_):
    _invalid()


def _json_key(value, active):
    kind = type(value)
    if value is None or kind is bool or kind is int:
        return kind, value
    if kind is str and _scalar_text(value):
        return kind, value
    if kind not in (dict, list) or id(value) in active:
        _invalid()
    active.add(id(value))
    try:
        if kind is list:
            return kind, tuple(_json_key(child, active) for child in value)
        if not all(_scalar_text(key) for key in value):
            _invalid()
        return kind, {key: _json_key(child, active) for key, child in value.items()}
    finally:
        active.remove(id(value))


def _expression(text):
    if type(text) is not str or not _fits(text, 1024):
        _invalid()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(text.strip(), mode="eval")
    pending = [(tree, 1)]
    while pending:
        node, depth = pending.pop()
        if depth > 80:
            _invalid()
        pending.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    return ast.dump(tree, include_attributes=False)


_ERRORS = (ValueError, SyntaxError, RecursionError, OverflowError)


def _prepare(item):
    if type(item) is not dict or not all(type(k) is str for k in item) or item.keys() != _FIELDS:
        _invalid()
    slug, category, prompt, rule, expected = (item[k] for k in (
        "id", "category", "prompt", "rule", "expected"
    ))
    if type(slug) is not str or not 1 <= len(slug) <= 40 or any(c not in _SLUG for c in slug):
        _invalid()
    if type(category) is not str or category not in _CATEGORIES:
        _invalid()
    if type(prompt) is not str or len(prompt) > 500 or not prompt.strip() or not _scalar_text(prompt):
        _invalid()
    if type(rule) is not str:
        _invalid()
    try:
        if rule in ("exact", "fold") and _scalar_text(expected) and expected.strip():
            target = _normal(expected)
            return rule, target.casefold() if rule == "fold" else target
        if rule == "python":
            return rule, _expression(expected)
        if rule == "json" and type(expected) is dict:
            return rule, _json_key(expected, set())
    except _ERRORS:
        pass
    _invalid()


def _evaluate(prepared, response):
    if response is None:
        return None
    if type(response) is not str:
        _invalid()
    if not _fits(response, 4096):
        return False
    rule, target = prepared
    try:
        if rule == "json":
            parsed = json.loads(response, object_pairs_hook=_object,
                                parse_float=_reject_number, parse_constant=_reject_number)
            return _json_key(parsed, set()) == target
        if rule == "python":
            return _expression(response) == target
        text = _normal(response)
        return (text.casefold() if rule == "fold" else text) == target
    except _ERRORS:
        return False


def score(item, response):
    """Score one response, returning None for a missing answer."""
    return _evaluate(_prepare(item), response)


def summarize(items, responses):
    """Count observed answers, correct answers, and matching complete pairs."""
    if type(items) is not list or not items or type(responses) is not dict:
        _invalid()
    if len(responses) != len(items) or not all(type(k) is str for k in responses):
        _invalid()
    seen = set()
    result = {}
    for item in items:
        prepared = _prepare(item)
        slug = item["id"]
        if slug in seen or slug not in responses:
            _invalid()
        seen.add(slug)
        pair = responses[slug]
        if type(pair) is not list or len(pair) != 2:
            _invalid()
        counts = result.setdefault(item["category"], dict(
            observed=0, correct=0, missing=0, pairs=0, consistent=0
        ))
        for answer in pair:
            outcome = _evaluate(prepared, answer)
            if outcome is None:
                counts["missing"] += 1
            else:
                counts["observed"] += 1
                counts["correct"] += outcome
        left, right = pair
        if left is not None and right is not None:
            counts["pairs"] += 1
            counts["consistent"] += left == right or _normal(left) == _normal(right)
    return result
