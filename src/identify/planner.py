def _count(value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("count must be an integer")
    if not 0 <= value <= 10**9:
        raise ValueError("count outside supported range")
    return value


def _rows(reference, index):
    try:
        if type(index) is not int or index < 0:
            raise ValueError("invalid index")
        probes = reference["sets"][index]
        if len(probes) != 12:
            raise ValueError("probe set must contain 12 slots")
        rows = []
        for group in reference["groups"]:
            values = group["values"]
            rows.append(tuple(values[probe] for probe in probes))
        return rows
    except (AttributeError, KeyError, IndexError, TypeError) as exc:
        raise ValueError("invalid probe reference or set index") from exc


def _entropy_product(rows, slot, viable):
    frequencies = {}
    for i in viable:
        delta = rows[i][slot]
        frequencies[delta] = frequencies.get(delta, 0) + 1
    product = 1
    for n in frequencies.values():
        product *= n ** n
    return product


def collect(reference, index, measure):
    rows = _rows(reference, index)
    baseline = _count(measure(None))
    counts = [baseline] + [None] * 12
    unused = list(range(12))
    exact = [0] * len(rows)
    error = [0] * len(rows)

    while rows:
        remaining = len(unused)
        leader = min(range(len(rows)), key=lambda i: (-exact[i], error[i], i))
        best = exact[leader]
        if best + remaining < 9 or remaining == 0:
            break
        if best >= 9 and all(
            best > hits + remaining
            for i, hits in enumerate(exact)
            if i != leader
        ):
            break

        viable = [
            i for i, hits in enumerate(exact)
            if hits + remaining >= max(9, best)
        ]
        slot = min(unused, key=lambda s: (_entropy_product(rows, s, viable), s))
        count = _count(measure(slot))
        counts[slot + 1] = count
        unused.remove(slot)
        delta = count - baseline
        for i, row in enumerate(rows):
            distance = abs(row[slot] - delta)
            exact[i] += distance == 0
            error[i] += distance

    return counts


def validate(reference, index, counts):
    if not isinstance(counts, (list, tuple)) or len(counts) != 13:
        raise ValueError("expected a baseline and 12 probe slots")
    trace = list(counts)

    def replay(slot):
        position = 0 if slot is None else slot + 1
        if trace[position] is None:
            raise ValueError(f"missing required count at position {position}")
        return trace[position]

    observed = collect(reference, index, replay)
    if any(actual is None and supplied is not None
           for actual, supplied in zip(observed, trace)):
        raise ValueError("trace includes a probe outside the adaptive schedule")
    return True
