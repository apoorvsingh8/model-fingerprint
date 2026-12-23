from paired import compare


def summarize_classes(cases, split, baseline, candidate, groups):
    comparison = compare(cases, split, baseline, candidate, groups)
    checkpoints = {}
    for case in cases:
        if case["split"] != split:
            continue
        repeats = checkpoints.setdefault(case["checkpoint"], {})
        repeat = case.get("repeat")
        if type(repeat) is not int or repeat not in range(3) or repeat in repeats:
            raise ValueError("Invalid checkpoint repeats")
        repeats[repeat] = case

    left = {row["alias"]: row["ranking"] for row in baseline}
    right = {row["alias"]: row["ranking"] for row in candidate}
    transitions = (
        "correct_correct", "correct_wrong", "wrong_correct", "wrong_wrong", "missing"
    )
    classes = {}
    for name in ("known", "unknown"):
        classes[name] = {
            "scheduled_checkpoints": 0,
            "fully_paired_checkpoints": 0,
            "paired_repeats": 0,
            "baseline_correct_repeats": 0,
            "candidate_correct_repeats": 0,
            "individual_losses": 0,
            "individual_gains": 0,
            "baseline_checkpoints_correct_all_3": 0,
            "candidate_checkpoints_correct_all_3": 0,
            "candidate_inconsistent_first_decisions": 0,
            "by_repeat": [dict.fromkeys(transitions, 0) for _ in range(3)],
        }

    for repeats in checkpoints.values():
        if len(repeats) != 3:
            raise ValueError("Invalid checkpoint repeats")
        truth = repeats[0]["truth"]
        totals = classes["unknown" if truth is None else "known"]
        totals["scheduled_checkpoints"] += 1
        paired = base_hits = cand_hits = 0
        decisions = set()
        for repeat, case in repeats.items():
            alias = case["alias"]
            counts = totals["by_repeat"][repeat]
            if alias not in left or alias not in right:
                counts["missing"] += 1
                continue
            base_first = next(iter(left[alias]), None)
            cand_first = next(iter(right[alias]), None)
            base_correct = base_first == truth
            cand_correct = cand_first == truth
            paired += 1
            base_hits += base_correct
            cand_hits += cand_correct
            decisions.add(cand_first)
            before = "correct" if base_correct else "wrong"
            after = "correct" if cand_correct else "wrong"
            counts[f"{before}_{after}"] += 1
            totals["individual_losses"] += base_correct and not cand_correct
            totals["individual_gains"] += cand_correct and not base_correct

        totals["paired_repeats"] += paired
        totals["baseline_correct_repeats"] += base_hits
        totals["candidate_correct_repeats"] += cand_hits
        if paired == 3:
            totals["fully_paired_checkpoints"] += 1
            totals["baseline_checkpoints_correct_all_3"] += base_hits == 3
            totals["candidate_checkpoints_correct_all_3"] += cand_hits == 3
            totals["candidate_inconsistent_first_decisions"] += len(decisions) > 1

    return {
        "classes": classes,
        "comparison": {k: v for k, v in comparison.items() if k != "eligible_for_review"},
    }
