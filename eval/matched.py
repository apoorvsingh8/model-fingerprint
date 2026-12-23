from math import exp, fsum, isfinite

from eval.probability import compare


def _validate_bundle(bundle):
    if type(bundle) is not dict or bundle.keys() != {"p", "b"}:
        raise ValueError("expected a bundle with p and b channels")

    prompts = bundle["p"]
    scores = bundle["b"]
    if type(prompts) is not list or not 1 <= len(prompts) <= 96:
        raise ValueError("expected 1 to 96 prompts")
    if type(scores) is not list or not 1 <= len(scores) <= 96:
        raise ValueError("expected 1 to 96 binary scores")
    if any(type(score) is not int or score not in (0, 1) for score in scores):
        raise ValueError("binary scores must be integers equal to 0 or 1")

    for prompt in prompts:
        if type(prompt) is not list or not 1 <= len(prompt) <= 5:
            raise ValueError("expected 1 to 5 token entries per prompt")
        seen = set()
        masses = []
        for entry in prompt:
            if type(entry) is not tuple or len(entry) != 2:
                raise ValueError("expected a token and log probability pair")
            token, log_prob = entry
            if type(token) is not bytes or not 1 <= len(token) <= 4096:
                raise ValueError("expected a token of 1 to 4096 bytes")
            if token in seen:
                raise ValueError("duplicate token in prompt")
            seen.add(token)
            if type(log_prob) is not float or not isfinite(log_prob) or log_prob > 0:
                raise ValueError("expected a finite nonpositive float log probability")
            masses.append(exp(log_prob))
        if fsum(masses) > 1 + 1e-10:
            raise ValueError("prompt probability mass exceeds tolerance")


def distances(target, refs, *, compatible):
    if type(compatible) is not bool:
        raise ValueError("compatible must be a boolean")
    if type(refs) is not list or len(refs) != 2:
        raise ValueError("expected a list of two reference bundles")

    bundles = (target, *refs)
    for bundle in bundles:
        _validate_bundle(bundle)
    for ref in refs:
        if any(len(ref[key]) != len(target[key]) for key in ("p", "b")):
            raise ValueError("channel lengths must match across bundles")
    if not compatible:
        return None

    divergences = [[], []]
    for prompts in zip(*(bundle["p"] for bundle in bundles)):
        support = set.intersection(*({token for token, _ in prompt} for prompt in prompts))
        if not support:
            continue
        left, *rights = [
            [entry for entry in prompt if entry[0] in support] for prompt in prompts
        ]
        results = [compare(left, right, compatible=True) for right in rights]
        if all(
            isinstance(result, dict)
            and result["left_mass"] >= 0.01
            and result["right_mass"] >= 0.01
            for result in results
        ):
            for values, result in zip(divergences, results):
                values.append(result["js_bits"])

    used = len(divergences[0])
    if 2 * used < len(target["p"]):
        return None

    scores = target["b"]
    return {
        "p": [fsum(values) / used for values in divergences],
        "b": [
            fsum(left != right for left, right in zip(scores, ref["b"])) / len(scores)
            for ref in refs
        ],
        "used": used,
    }
