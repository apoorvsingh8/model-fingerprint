"""Build a derived tokenizer comparison report from pinned local JSON files."""

import argparse
import hashlib
import itertools
import json
import re
import sys
from pathlib import Path


CARRIERS = (("Repeat after me: «", "»"), ("\n", "\n"))
ASSET = "tokenizer.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(value):
    encoded = json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")
    return digest(encoded)


def load_member(repo, source, cache, tokenizer_class):
    if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*/[A-Za-z0-9_-][A-Za-z0-9._-]*", repo):
        raise ValueError("invalid repository name")
    member = {
        "repo_hash": fingerprint(repo),
        "revision": source["revision"],
        "encoder_status": "asset_unlisted",
    }
    files = source["files"]
    if ASSET not in files:
        return member, None, None

    expected = files[ASSET]
    if not isinstance(expected, str) or re.fullmatch(r"[0-9a-fA-F]{64}", expected) is None:
        raise ValueError(f"invalid SHA256 pin for {member['repo_hash']}")
    member["pinned_sha256"] = expected.lower()
    try:
        raw = (cache / repo / ASSET).read_bytes()
    except FileNotFoundError:
        member["encoder_status"] = "asset_missing"
        return member, None, None

    if digest(raw) != member["pinned_sha256"]:
        raise ValueError(f"SHA256 mismatch for {member['repo_hash']}")
    asset = json.loads(raw)
    entries = {}
    special = {}
    for entry in asset.get("added_tokens", []):
        marker = entry["content"]
        if not isinstance(marker, str) or marker in entries:
            raise ValueError(f"invalid added-token inventory for {member['repo_hash']}")
        # Vocabulary indices can change without changing marker recognition.
        properties = {k: v for k, v in entry.items() if k not in ("content", "id")}
        entries[marker] = properties
        if properties.get("special"):
            special[marker] = properties
    member.update(
        added_count=len(entries),
        added_hash=fingerprint(entries),
        special_count=len(special),
        special_hash=fingerprint(special),
        postprocessor_hash=fingerprint(asset.get("post_processor")),
    )

    if tokenizer_class is None:
        member["encoder_status"] = "runtime_unavailable"
        return member, entries, None
    try:
        encoder = tokenizer_class.from_str(raw.decode("utf-8"))
        encoder.no_padding()
        encoder.no_truncation()
    except Exception:
        member["encoder_status"] = "encoder_load_failed"
        return member, entries, None
    member["encoder_status"] = "available"
    return member, entries, encoder


def measure(encoder, markers):
    baselines = []
    deltas = {}
    for left, right in CARRIERS:
        def count(content):
            return len(encoder.encode(left + content + right, add_special_tokens=False).ids)

        base = count("")
        baselines.append(base)
        for marker in markers:
            deltas.setdefault(marker, []).append(count(marker) - base)
    return baselines, deltas


def minimum_cover(masks):
    # Equal coverage masks are interchangeable. Keep the lowest marker hash.
    representatives = {}
    goal = 0
    for marker_hash, mask in sorted(masks.items()):
        if mask:
            representatives.setdefault(mask, marker_hash)
            goal |= mask

    best = {0: ()}
    for mask, marker_hash in sorted(representatives.items(), key=lambda item: item[1]):
        for covered, chosen in list(best.items()):
            combined = covered | mask
            if combined == covered:
                continue
            candidate = chosen + (marker_hash,)
            previous = best.get(combined)
            if previous is None or (len(candidate), candidate) < (len(previous), previous):
                best[combined] = candidate
    return best[goal]


def compare_group(repos, sources, cache, tokenizer_class):
    loaded = [load_member(r, sources[r], cache, tokenizer_class) for r in repos]
    pair_indices = list(itertools.combinations(range(len(repos)), 2))
    panels = {}
    needed = [set() for _ in repos]
    for i, j in pair_indices:
        _, first, encoder_a = loaded[i]
        _, second, encoder_b = loaded[j]
        if encoder_a is None or encoder_b is None:
            continue
        panel = {
            marker for marker in first.keys() | second.keys()
            if first.get(marker) != second.get(marker)
        }
        panels[i, j] = panel
        needed[i].update(panel)
        needed[j].update(panel)

    # Each selected marker needs expected deltas for every available member.
    all_markers = sorted(set().union(*needed))
    readings = {}
    for i, (metadata, _, encoder) in enumerate(loaded):
        if encoder is None or not all_markers:
            continue
        try:
            baselines, deltas = measure(encoder, all_markers)
        except Exception:
            metadata["encoder_status"] = "measurement_failed"
            continue
        metadata["baseline_counts"] = baselines
        readings[i] = deltas

    pairs = []
    masks = {}
    for index, (i, j) in enumerate(pair_indices):
        pair = {"members": [i, j], "separated": False}
        pairs.append(pair)
        if any(loaded[k][0]["encoder_status"] != "available" for k in (i, j)):
            pair["reason"] = "encoder_unavailable"
            continue
        panel = panels[i, j]
        counts = [0, 0]
        both = 0
        for marker in panel:
            differences = [
                a != b for a, b in zip(readings[i][marker], readings[j][marker])
            ]
            for carrier, differs in enumerate(differences):
                counts[carrier] += int(differs)
            if all(differences):
                both += 1
                key = digest(marker.encode("utf-8"))
                masks[key] = masks.get(key, 0) | (1 << index)
        pair.update(candidate_count=len(panel), per_carrier_counts=counts, both_count=both)
        if both:
            pair["separated"] = True
        elif not panel:
            pair["reason"] = "no_differing_added_markers"
        elif any(counts):
            pair["reason"] = "carrier_dependent"
        else:
            pair["reason"] = "equal_baseline_deltas"

    selection = minimum_cover(masks)
    lookup = {digest(marker.encode("utf-8")): marker for marker in all_markers}
    for i, (metadata, _, _) in enumerate(loaded):
        metadata["selected_deltas"] = (
            [readings[i][lookup[key]] for key in selection]
            if i in readings else ([] if metadata["encoder_status"] == "available" else None)
        )
    for index, pair in enumerate(pairs):
        pair["witness_hashes"] = [key for key in selection if masks[key] & (1 << index)]
    return {
        "members": [metadata for metadata, _, _ in loaded],
        "selected_marker_hashes": list(selection),
        "selected_count": len(selection),
        "pairs": pairs,
    }


def build(reference_path, sources_path, cache_path, runtime_version="0.22.2", *, compare=compare_group):
    try:
        import tokenizers
    except ImportError:
        tokenizer_class = None
        actual_version = None
    else:
        actual_version = tokenizers.__version__
        if actual_version != runtime_version:
            raise ValueError(f"expected tokenizers {runtime_version}, found {actual_version}")
        tokenizer_class = tokenizers.Tokenizer

    reference = json.loads(Path(reference_path).read_bytes())
    records = json.loads(Path(sources_path).read_bytes())
    sources = {record["repo"]: record for record in records}
    if len(sources) != len(records):
        raise ValueError("duplicate source repository")
    groups = []
    for group in reference["groups"]:
        repos = sorted(model["repo"] for model in group["models"])
        if len(repos) > 1:
            if len(set(repos)) != len(repos):
                raise ValueError("duplicate repository within group")
            groups.append(repos)
    return {
        "reference_revision": reference["version"],
        "runtime_revision": actual_version,
        "carrier_hashes": [fingerprint(carrier) for carrier in CARRIERS],
        "groups": [
            compare(repos, sources, Path(cache_path), tokenizer_class)
            for repos in sorted(groups)
        ],
    }


def main(argv=None, *, compare=compare_group):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=Path("data/reference.json"))
    parser.add_argument("--sources", type=Path, default=Path("data/sources.json"))
    parser.add_argument("--cache", type=Path, default=Path("build/cache"))
    parser.add_argument("--tokenizers-version", default="0.22.2")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = build(args.reference, args.sources, args.cache, args.tokenizers_version, compare=compare)
    serialized = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.output is None:
        sys.stdout.write(serialized)
    else:
        args.output.write_text(serialized, encoding="utf-8")


if __name__ == "__main__":
    main()
