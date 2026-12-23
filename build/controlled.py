"""Build a controlled tokenizer comparison report from pinned local assets."""

from itertools import combinations

from build.extended import CARRIERS, digest, load_member, measure, minimum_cover


def controlled_group(repos, sources, cache, tokenizer_class):
    loaded = [load_member(repo, sources[repo], cache, tokenizer_class) for repo in repos]
    pair_indices = list(combinations(range(len(loaded)), 2))
    panels = {}
    markers = set()
    for i, j in pair_indices:
        _, first, first_encoder = loaded[i]
        _, second, second_encoder = loaded[j]
        if first_encoder is None or second_encoder is None:
            continue
        panel = {
            marker
            for marker in first.keys() | second.keys()
            if first.get(marker) != second.get(marker)
        }
        panels[i, j] = panel
        markers.update(panel)

    controls = {marker: marker[:1] + " " + marker[1:] for marker in markers}
    probes = sorted(markers.union(controls.values()))
    marker_hashes = {marker: digest(marker.encode("utf-8")) for marker in markers}
    readings = {}
    observable = {}
    for i, (metadata, _, encoder) in enumerate(loaded):
        if encoder is None or not probes:
            continue
        try:
            baselines, deltas = measure(encoder, probes)
        except Exception:
            metadata["encoder_status"] = "measurement_failed"
            continue
        metadata["baseline_counts"] = baselines
        readings[i] = deltas
        observable[i] = {
            marker
            for marker, control in controls.items()
            if all(a != b for a, b in zip(deltas[marker], deltas[control]))
        }

    masks = {}
    pairs = []
    for index, (i, j) in enumerate(pair_indices):
        pair = {"members": [i, j], "separated": False}
        pairs.append(pair)
        if any(loaded[k][0]["encoder_status"] != "available" for k in (i, j)):
            pair["reason"] = "encoder_unavailable"
            continue

        panel = panels[i, j]
        counts = [0] * len(CARRIERS)
        both = 0
        pair_bit = 1 << (3 * index)
        for marker in panel:
            differences = [
                a != b for a, b in zip(readings[i][marker], readings[j][marker])
            ]
            for carrier, differs in enumerate(differences):
                counts[carrier] += differs
            if all(differences):
                both += 1
                mask = pair_bit
                for offset, origin in enumerate((i, j), start=1):
                    if marker in observable[origin]:
                        mask |= pair_bit << offset
                key = marker_hashes[marker]
                masks[key] = masks.get(key, 0) | mask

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
    lookup = {key: marker for marker, key in marker_hashes.items()}
    selected = [lookup[key] for key in selection]
    for i, (metadata, _, _) in enumerate(loaded):
        if metadata["encoder_status"] == "available":
            metadata["selected_deltas"] = [readings[i][marker] for marker in selected]
            metadata["selected_control_deltas"] = [
                readings[i][controls[marker]] for marker in selected
            ]
        else:
            metadata["selected_deltas"] = None
            metadata["selected_control_deltas"] = None

    for index, pair in enumerate(pairs):
        pair_bit = 1 << (3 * index)
        pair["witness_hashes"] = [key for key in selection if masks[key] & pair_bit]
        # Direction lists follow the origin order in pair["members"].
        pair["directional_witness_hashes"] = [
            [key for key in selection if masks[key] & (pair_bit << offset)]
            for offset in (1, 2)
        ]

    return {
        "members": [metadata for metadata, _, _ in loaded],
        "selected_marker_hashes": list(selection),
        "selected_count": len(selection),
        "pairs": pairs,
    }

if __name__ == "__main__":
    from build.extended import main
    main(compare=controlled_group)
