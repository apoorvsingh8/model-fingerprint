import json
import os
import stat

from .run import collect, parse_json, reference


_LIMIT = 64 * 1024
_REQUIRED = {"version", "reference", "set", "counts"}
_FIELDS = {"user", "system", "multi", "repeat", "prefill", "tools"}


def _read(path):
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > _LIMIT:
                raise ValueError
            with os.fdopen(fd, "rb", closefd=False) as stream:
                raw = stream.read(_LIMIT + 1)
        finally:
            os.close(fd)
        if len(raw) > _LIMIT:
            raise ValueError
        return parse_json(raw)
    except (OSError, ValueError, RecursionError):
        raise ValueError from None


def _count(value):
    return type(value) is int and 0 <= value <= 10**9


def _validate(result, ref):
    if not isinstance(result, dict) or not _REQUIRED <= result.keys():
        raise ValueError
    if result.keys() - (_REQUIRED | {"adaptive", "templates"}):
        raise ValueError
    if type(result["version"]) is not int or result["version"] != 1:
        raise ValueError
    if not isinstance(result["reference"], str) or result["reference"] != ref["version"]:
        raise ValueError
    index = result["set"]
    if type(index) is not int or not 0 <= index < 50:
        raise ValueError
    adaptive = result.get("adaptive", False)
    if "adaptive" in result and adaptive is not True:
        raise ValueError
    counts = result["counts"]
    if not isinstance(counts, list) or len(counts) != 13 or not _count(counts[0]):
        raise ValueError
    if any(not _count(n) and not (adaptive and n is None) for n in counts[1:]):
        raise ValueError
    if adaptive:
        from .planner import validate as check_trace

        check_trace(ref, index, counts)

    if "templates" in result:
        variants = result["templates"]
        if not isinstance(variants, list) or len(variants) != 2:
            raise ValueError
        for variant in variants:
            if not isinstance(variant, dict) or variant.keys() != _FIELDS:
                raise ValueError
            for field, value in variant.items():
                if value is None and field in {"prefill", "tools"}:
                    continue
                if not _count(value):
                    raise ValueError
        for field in ("prefill", "tools"):
            if (variants[0][field] is None) != (variants[1][field] is None):
                raise ValueError
    return result


def _options(result):
    variants = result.get("templates", [])
    return {
        "adaptive": result.get("adaptive", False),
        "templates": bool(variants),
        "tools": bool(variants and variants[0]["tools"] is not None),
        "prefill": bool(variants and variants[0]["prefill"] is not None),
    }


def _rank(result, ref):
    counts = result["counts"]
    slots = ref["sets"][result["set"]]
    observed = [(i, n - counts[0]) for i, n in zip(slots, counts[1:]) if n is not None]
    scores = []
    for group in ref["groups"]:
        errors = [abs(n - group["values"][i]) for i, n in observed]
        scores.append({"group": group["name"], "exact": errors.count(0), "error": sum(errors)})
    scores.sort(key=lambda score: (-score["exact"], score["error"]))
    group = scores[0]["group"] if scores and scores[0]["exact"] >= 9 else None
    return {
        "group": group, "scores": scores, "observed": len(observed),
        "template_controls": ("stable" if _stable(result) else "unstable")
        if "templates" in result else "unmeasured",
    }


def _stable(result):
    return all(v["user"] == v["repeat"] for v in result.get("templates", []))


def _compare(before, after, ref):
    if before["set"] != after["set"] or _options(before) != _options(after):
        return {"status": "insufficient evidence"}, 3

    report = _rank(after, ref)
    report["previous_group"] = _rank(before, ref)["group"]
    changed = [
        i for i, (a, b) in enumerate(zip(before["counts"], after["counts"])) if a != b
    ]
    report["changed_slots"] = changed
    template_changes = [
        [i, field]
        for i, (a, b) in enumerate(zip(before.get("templates", []), after.get("templates", [])))
        for field in sorted(_FIELDS)
        if a[field] != b[field]
    ]
    if template_changes:
        report["changed_templates"] = template_changes
    if changed or template_changes:
        status, code = "review recommended", 2
    elif not (_stable(before) and _stable(after)) or report["group"] is None:
        status, code = "insufficient evidence", 3
    else:
        status, code = "no change", 0
    report["status"] = status
    return report, code


def main(argv):
    if not argv or len(argv) != {"compare": 3, "drift": 2, "report": 2}.get(argv[0]):
        raise ValueError
    ref = reference()
    before = _validate(_read(argv[1]), ref)
    if argv[0] == "report":
        output, code = {"status": "report", **_rank(before, ref)}, 0
    else:
        if argv[0] == "drift":
            after = collect(before["set"], **_options(before))
        else:
            after = _read(argv[2])
        _validate(after, ref)
        output, code = _compare(before, after, ref)
        if argv[0] == "drift":
            output["current"] = after
    print(json.dumps(output, separators=(",", ":")))
    return code
