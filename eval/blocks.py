from eval import matched, study


def extract(target, refs):
    feature = study.features(target, refs)
    block_count = len(target["p"]) // 8
    if feature is None:
        return None, [None] * block_count

    samples = (target, *refs)
    blocks = []
    for start in range(0, 8 * block_count, 8):
        indices = [
            index
            for index in range(start, start + 8)
            if all(sample["p"][index] for sample in samples)
        ]
        if len(indices) < 4:
            blocks.append(None)
            continue

        reduced = [
            {
                "p": [
                    [
                        (bytes.fromhex(token), logprob)
                        for token, logprob in sample["p"][index]
                    ]
                    for index in indices
                ],
                "b": sample["b"].copy(),
            }
            for sample in samples
        ]
        result = matched.distances(reduced[0], reduced[1:], compatible=True)
        blocks.append(result if result is not None and result["used"] >= 4 else None)

    return feature, blocks
