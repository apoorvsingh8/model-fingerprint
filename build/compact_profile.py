def compact_profile(profile, vocab, merges, added):
    if type(profile) is not str or profile not in ("glimmer", "phi", "qwen"):
        raise ValueError("unsupported profile")
    if type(vocab) is not list or not 256 <= len(vocab) <= 260000:
        raise ValueError("vocab must be a list of 256 to 260000 entries")
    if not isinstance(merges, (list, tuple)) or len(merges) % 3:
        raise ValueError("merges must be a flat sequence of triples")
    if not isinstance(added, (list, tuple)):
        raise ValueError("added must be a sequence of records")

    # GPT-2 maps the 68 bytes without printable representatives to U+0100..U+0143.
    alphabet = {
        chr(code)
        for start, stop in ((33, 127), (161, 173), (174, 256), (256, 324))
        for code in range(start, stop)
    }
    total_length = 0
    seen_keys = set()
    for token_id, key in enumerate(vocab):
        if type(key) is not str or not 1 <= len(key) <= 4096:
            raise ValueError(f"invalid vocabulary key at id {token_id}")
        total_length += len(key)
        if total_length > 16 * 1024 * 1024:
            raise ValueError("vocabulary exceeds 16 Mi code units")
        if not alphabet.issuperset(key):
            raise ValueError(f"non-byte-alphabet character at id {token_id}")
        if key in seen_keys:
            raise ValueError(f"duplicate vocabulary key at id {token_id}")
        seen_keys.add(key)
    if not alphabet.issubset(seen_keys):
        raise ValueError("vocabulary is missing a single-byte key")

    size = len(vocab)
    known = bytearray(size)
    seeds = []
    flat_merges = list(merges)

    def supply(token_id):
        if not known[token_id]:
            seeds.append([token_id, vocab[token_id]])
            known[token_id] = 1

    for offset in range(0, len(flat_merges), 3):
        left, right, target = flat_merges[offset:offset + 3]
        for token_id in (left, right, target):
            if type(token_id) is not int or not 0 <= token_id < size:
                raise ValueError(f"invalid vocabulary id in merge {offset // 3}")
        if vocab[left] + vocab[right] != vocab[target]:
            raise ValueError(f"target key mismatch in merge {offset // 3}")
        known[target] = 1

    for token_id in range(size):
        supply(token_id)

    added_records = []
    added_literals = set()
    added_ids = set()
    for index, record in enumerate(added):
        if not isinstance(record, (list, tuple)) or len(record) != 4:
            raise ValueError(f"invalid added-token record at index {index}")
        literal, token_id, lstrip, rstrip = record
        if type(literal) is not str or not literal:
            raise ValueError(f"invalid added-token literal at index {index}")
        if type(token_id) is not int or token_id < 0:
            raise ValueError(f"invalid added-token id at index {index}")
        if type(lstrip) is not bool or type(rstrip) is not bool:
            raise ValueError(f"invalid added-token strip flags at index {index}")
        if literal in added_literals or token_id in added_ids:
            raise ValueError(f"duplicate added-token literal or id at index {index}")
        added_literals.add(literal)
        added_ids.add(token_id)
        added_records.append([literal, token_id, lstrip, rstrip])

    return {
        "version": 2,
        "order": "dependency",
        "profile": profile,
        "size": size,
        "seeds": seeds,
        "merges": flat_merges,
        "added": added_records,
    }
