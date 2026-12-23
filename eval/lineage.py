def audit(cases):
    """Validate case metadata and return distinct counts keyed by split."""
    from collections.abc import Mapping

    required = {
        "alias", "split", "checkpoint", "lineage", "tokenizer_lineage",
        "truth", "provenance", "compatible_members",
    }

    def valid_name(value):
        return isinstance(value, str) and bool(value) and value == value.strip() and value.isprintable()

    if isinstance(cases, (Mapping, str, bytes)):
        raise ValueError("expected an iterable of case dictionaries")
    try:
        records = iter(cases)
    except TypeError as exc:
        raise ValueError("expected an iterable of case dictionaries") from exc

    aliases = set()
    checkpoints = {}
    lineage_splits = {}
    tokenizer_labels = {}
    unknown_splits = {}
    by_split = {
        split: {
            "distinct_checkpoints": set(),
            "known_groups": set(),
            "unknown_tokenizer_lineages": set(),
        }
        for split in ("tune", "blind")
    }

    for index, case in enumerate(records):
        if not isinstance(case, dict) or not required.issubset(case):
            raise ValueError(f"case {index} must be a dict with all required fields")

        for key in ("alias", "checkpoint", "lineage", "tokenizer_lineage"):
            if not valid_name(case[key]):
                raise ValueError(f"invalid {key} in case {index}")

        alias = case["alias"]
        if alias in aliases:
            raise ValueError(f"duplicate alias {alias!r}")
        aliases.add(alias)

        split = case["split"]
        if split not in ("tune", "blind"):
            raise ValueError(f"invalid split for {alias!r}")
        if case["provenance"] != "verified":
            raise ValueError(f"truth must be verified for {alias!r}")

        truth = case["truth"]
        known = truth is not None
        if known and not valid_name(truth):
            raise ValueError(f"invalid truth for {alias!r}")

        members = case["compatible_members"]
        if not isinstance(members, list) or bool(members) != known:
            raise ValueError(f"compatible_members conflicts with truth for {alias!r}")
        if any(type(member) is not int or member < 0 for member in members):
            raise ValueError(f"invalid member index for {alias!r}")
        membership = frozenset(members)
        if len(membership) != len(members):
            raise ValueError(f"duplicate member index for {alias!r}")

        checkpoint = case["checkpoint"]
        lineage = case["lineage"]
        tokenizer = case["tokenizer_lineage"]
        signature = (split, lineage, tokenizer, truth, membership)
        if checkpoints.setdefault(checkpoint, signature) != signature:
            raise ValueError(f"inconsistent records for checkpoint {checkpoint!r}")
        if lineage_splits.setdefault(lineage, split) != split:
            raise ValueError(f"checkpoint lineage {lineage!r} spans splits")
        if tokenizer_labels.setdefault(tokenizer, truth) != truth:
            raise ValueError(f"conflicting labels for tokenizer {tokenizer!r}")

        counts = by_split[split]
        counts["distinct_checkpoints"].add(checkpoint)
        if known:
            counts["known_groups"].add(truth)
        else:
            if unknown_splits.setdefault(tokenizer, split) != split:
                raise ValueError(f"unknown tokenizer lineage {tokenizer!r} spans splits")
            counts["unknown_tokenizer_lineages"].add(tokenizer)

    for split, groups in by_split.items():
        if not groups["known_groups"] or not groups["unknown_tokenizer_lineages"]:
            raise ValueError(f"{split} requires both known and unknown cases")

    return {
        split: {key: len(values) for key, values in groups.items()}
        for split, groups in by_split.items()
    }
