import re


_SLUG = re.compile(r"[a-z][a-z0-9-]{0,47}")
_FIELDS = {"case", "condition", "truth", "set", "counts"}


def _select(groups, indices, deltas):
    selected = None
    best = None
    for group in groups:
        errors = [
            abs(group["values"][index] - delta)
            for index, delta in zip(indices, deltas, strict=True)
        ]
        matches = errors.count(0)
        if matches >= 9:
            rank = (-matches, sum(errors))
            if best is None or rank < best:
                best = rank
                selected = group["name"]
    return selected


def summarize(reference, rows):
    if not isinstance(rows, list) or not rows:
        raise ValueError("rows must be a nonempty list")

    groups = reference["groups"]
    sets = reference["sets"]
    names = {group["name"] for group in groups}
    metadata = {}
    cases = {}

    for row in rows:
        if type(row) is not dict or row.keys() != _FIELDS:
            raise ValueError("invalid row fields")

        case = row["case"]
        condition = row["condition"]
        if any(
            not isinstance(value, str) or not _SLUG.fullmatch(value)
            for value in (case, condition)
        ):
            raise ValueError("invalid case or condition")

        truth = row["truth"]
        if truth is not None and (not isinstance(truth, str) or truth not in names):
            raise ValueError("unknown truth group")

        index = row["set"]
        if type(index) is not int or not 0 <= index < len(sets):
            raise ValueError("invalid set index")

        counts = row["counts"]
        if (
            not isinstance(counts, list)
            or len(counts) != 13
            or any(type(n) is not int or not 0 <= n <= 1_000_000_000 for n in counts)
        ):
            raise ValueError("invalid counts")

        if metadata.setdefault(case, (index, truth)) != (index, truth):
            raise ValueError("inconsistent set or truth within case")

        conditions = cases.setdefault(case, {})
        if condition in conditions:
            raise ValueError("duplicate condition within case")

        base = counts[0]
        deltas = tuple(n - base for n in counts[1:])
        conditions[condition] = (base, deltas, _select(groups, sets[index], deltas))

    result = []
    for case in sorted(cases):
        conditions = cases[case]
        if "baseline" not in conditions or len(conditions) < 2:
            raise ValueError("each case requires a baseline and a variant")

        baseline_count, baseline_deltas, baseline_group = conditions["baseline"]
        truth = metadata[case][1]
        for condition in sorted(conditions):
            base, deltas, group = conditions[condition]
            result.append({
                "case": case,
                "condition": condition,
                "group": group,
                "correct": group == truth,
                "changed": sum(a != b for a, b in zip(deltas, baseline_deltas)),
                "offset": base - baseline_count,
                "same_group": group == baseline_group,
            })
    return result
