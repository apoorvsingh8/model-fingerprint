from accounting import summarize


def _require(condition):
    if not condition:
        raise ValueError("Invalid input")


def _name(value):
    return type(value) is str and bool(value.strip())


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _index(rows, plan, groups, is_baseline):
    _require(isinstance(rows, list) and len(rows) <= len(plan))
    totals = summarize(rows, max(1, len(plan)))
    if not plan:
        totals.update(scheduled_runs=0, missing_runs=0)

    index = {}
    for row in rows:
        alias = row["alias"]
        _require(alias in plan and alias not in index)
        _require(not is_baseline or not row["routes"])
        ranking = row.get("ranking")
        _require(isinstance(ranking, list))
        _require(all(_name(group) and group in groups for group in ranking))
        _require(len(set(ranking)) == len(ranking))
        index[alias] = row
    return index, totals


def _metrics(rows, paired, plan):
    top1 = top3 = abstentions = unknown = unknown_correct = requests = 0
    hits = set()
    for alias in paired:
        truth = plan[alias]["truth"]
        ranking = rows[alias]["ranking"]
        abstentions += not ranking
        requests += rows[alias]["requests"]
        if truth is None:
            unknown += 1
            first = three = not ranking
            unknown_correct += first
        else:
            first = bool(ranking) and ranking[0] == truth
            three = truth in ranking[:3]
        if first:
            hits.add(alias)
        top1 += first
        top3 += three

    count = len(paired)
    return {
        "top1": _ratio(top1, count),
        "top3": _ratio(top3, count),
        "abstention": _ratio(abstentions, count),
        "unknown_correctness": _ratio(unknown_correct, unknown),
        "requests_per_paired_case": _ratio(requests, count),
    }, hits


def compare(cases, split, baseline, candidate, groups):
    _require(type(split) is str and split in ("tune", "blind"))
    _require(isinstance(groups, list) and len(groups) >= 2 and all(_name(group) for group in groups))
    allowed = set(groups)
    _require(len(allowed) == len(groups))
    _require(isinstance(cases, list))

    partitions = {}
    seen = set()
    plan = {}
    checkpoints = {}
    for case in cases:
        _require(isinstance(case, dict) and "truth" in case)
        alias = case.get("alias")
        checkpoint = case.get("checkpoint")
        partition = case.get("split")
        truth = case["truth"]
        _require(_name(alias) and alias not in seen and _name(checkpoint))
        _require(type(partition) is str and partition in ("tune", "blind"))
        _require(truth is None or (_name(truth) and truth in allowed))
        _require(partitions.setdefault(checkpoint, (partition, truth)) == (partition, truth))
        seen.add(alias)
        if partition == split:
            plan[alias] = case
            checkpoints.setdefault(checkpoint, set()).add(alias)

    left, base_totals = _index(baseline, plan, allowed, True)
    right, cand_totals = _index(candidate, plan, allowed, False)
    paired = left.keys() & right.keys()
    _require(all(left[a]["counts"] == right[a]["counts"] for a in paired))
    base_scores, base_hits = _metrics(left, paired, plan)
    cand_scores, cand_hits = _metrics(right, paired, plan)
    losses = len(base_hits - cand_hits)
    unknown = sum(plan[a]["truth"] is None for a in paired)
    clean = all(
        totals[route][field] == 0
        for totals in (base_totals, cand_totals)
        for route in ("chat", "raw")
        for field in (
            "invalid_baseline", "invalid_control", "invalid_probe", "quarantined_runs"
        )
    )
    return {
        "scheduled": len(plan),
        "distinct_checkpoints": len(checkpoints),
        "complete_checkpoints": sum(aliases <= paired for aliases in checkpoints.values()),
        "missing_baseline": len(plan) - len(left),
        "missing_candidate": len(plan) - len(right),
        "paired": len(paired),
        "baseline_accounting": base_totals,
        "candidate_accounting": cand_totals,
        "paired_baseline": base_scores,
        "paired_candidate": cand_scores,
        "top1_improvements": len(cand_hits - base_hits),
        "top1_losses": losses,
        "eligible_for_review": (
            split == "blind" and len(paired) == len(plan)
            and 0 < unknown < len(paired) and clean and losses == 0
        ),
    }
