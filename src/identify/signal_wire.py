"""Validate and extract top-token byte sequences from a parsed chat response."""

import math


def top_bytes(data):
    """Return ordered [hex bytes, logprob] pairs, or None for absent logprobs."""
    invalid = "Malformed response"

    if type(data) is not dict or "error" in data or "errors" in data:
        raise ValueError(invalid)

    choices = data.get("choices")
    if type(choices) is not list or len(choices) != 1:
        raise ValueError(invalid)

    choice = choices[0]
    if type(choice) is not dict or "error" in choice or "errors" in choice:
        raise ValueError(invalid)
    if choice.get("finish_reason") not in ("stop", "length"):
        raise ValueError(invalid)

    logprobs = choice.get("logprobs")
    if logprobs is None:
        return None
    if type(logprobs) is not dict:
        raise ValueError(invalid)

    content = logprobs.get("content")
    if type(content) is not list or len(content) != 1 or type(content[0]) is not dict:
        raise ValueError(invalid)

    entries = content[0].get("top_logprobs")
    if type(entries) is not list or not 1 <= len(entries) <= 5:
        raise ValueError(invalid)

    result = []
    seen = set()
    masses = []
    for entry in entries:
        if type(entry) is not dict:
            raise ValueError(invalid)

        octets = entry.get("bytes")
        if type(octets) is not list or not 1 <= len(octets) <= 4096:
            raise ValueError(invalid)
        if any(type(octet) is not int or not 0 <= octet <= 255 for octet in octets):
            raise ValueError(invalid)

        sequence = bytes(octets)
        if sequence in seen:
            raise ValueError(invalid)
        seen.add(sequence)

        value = entry.get("logprob")
        if type(value) not in (int, float) or value > 0:
            raise ValueError(invalid)
        try:
            logprob = float(value)
        except OverflowError:
            raise ValueError(invalid) from None
        if not math.isfinite(logprob):
            raise ValueError(invalid)

        masses.append(math.exp(logprob))
        result.append([sequence.hex(), logprob])

    if math.fsum(masses) > 1 + 1e-10:
        raise ValueError(invalid)
    return result
