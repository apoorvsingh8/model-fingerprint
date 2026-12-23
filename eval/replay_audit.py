def audit(left, right):
    left_rows, right_rows = left["p"], right["p"]
    left_bits, right_bits = left["b"], right["b"]
    prompts = len(left_rows)
    if prompts != len(right_rows) or prompts not in (32, 64):
        raise ValueError("p lengths must match and be 32 or 64")
    if len(left_bits) != 12 or len(right_bits) != 12:
        raise ValueError("both b lengths must be 12")

    comparable = 0
    identical = 0
    same_support = 0
    max_delta = None
    for left_row, right_row in zip(left_rows, right_rows):
        if not left_row or not right_row:
            continue
        comparable += 1
        identical += left_row == right_row
        left_probs = dict(left_row)
        right_probs = dict(right_row)
        if left_probs.keys() != right_probs.keys():
            continue
        same_support += 1
        delta = max(abs(prob - right_probs[token]) for token, prob in left_probs.items())
        if max_delta is None or delta > max_delta:
            max_delta = delta

    bits_equal = sum(a == b for a, b in zip(left_bits, right_bits))
    return {
        "prompts": prompts,
        "comparable": comparable,
        "identical": identical,
        "same_support": same_support,
        "max_delta": max_delta,
        "bits_equal": bits_equal,
        "replay": same_support == prompts and max_delta <= 1e-6 and bits_equal == 12,
    }
