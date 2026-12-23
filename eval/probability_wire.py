import json
import math
from decimal import Decimal, DecimalException


def _byte_decoder():
    direct = set(range(33, 127)) | set(range(161, 173)) | set(range(174, 256))
    decoder = {chr(b): b for b in direct}
    decoder.update(
        (chr(256 + i), b)
        for i, b in enumerate(b for b in range(256) if b not in direct)
    )
    return decoder


_BYTE_DECODER = _byte_decoder()


def _object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError
        obj[key] = value
    return obj


def _reject_constant(_):
    raise ValueError


def _parse(body, vocab, k):
    if type(k) is not int or not 1 <= k <= 10:
        raise ValueError
    if not isinstance(body, bytes) or len(body) > 1 << 20:
        raise ValueError

    response = json.loads(
        body.decode("utf-8"),
        object_pairs_hook=_object,
        parse_float=Decimal,
        parse_constant=_reject_constant,
    )
    if not isinstance(response, dict) or "error" in response:
        raise ValueError

    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError
    choice = choices[0]
    if not isinstance(choice, dict) or choice.get("finish_reason") not in (
        "stop",
        "length",
    ):
        raise ValueError
    if not isinstance(choice.get("text"), str):
        raise ValueError

    logprobs = choice.get("logprobs")
    if logprobs is None:
        return None
    if not isinstance(logprobs, dict):
        raise ValueError
    content = logprobs.get("content")
    if not isinstance(content, list) or len(content) != 1:
        raise ValueError
    if not isinstance(content[0], dict):
        raise ValueError
    alternatives = content[0].get("top_logprobs")
    if not isinstance(alternatives, list) or len(alternatives) != k:
        raise ValueError

    result = []
    seen_ids = set()
    seen_symbols = set()
    for alternative in alternatives:
        if not isinstance(alternative, dict):
            raise ValueError
        token_id = alternative["id"]
        symbol = alternative["token"]
        score = alternative["logprob"]
        if type(token_id) is not int or token_id < 0 or token_id in seen_ids:
            raise ValueError
        if not isinstance(symbol, str) or not 1 <= len(symbol) <= 4096:
            raise ValueError
        if symbol in seen_symbols or vocab.get(token_id) != symbol:
            raise ValueError
        if type(score) not in (int, Decimal) or score > 0:
            raise ValueError
        logprob = float(score)
        if not math.isfinite(logprob):
            raise ValueError

        token_bytes = bytes(_BYTE_DECODER[ch] for ch in symbol)
        result.append((token_bytes, logprob))
        seen_ids.add(token_id)
        seen_symbols.add(symbol)

    if math.fsum(math.exp(score) for _, score in result) > 1 + 1e-6:
        raise ValueError
    return result


def parse_top(body, vocab, *, k=5):
    """Return ordered token bytes and log probabilities, or None if unavailable."""
    try:
        return _parse(body, vocab, k)
    except (ValueError, KeyError, OverflowError, RecursionError, DecimalException):
        pass
    raise ValueError("Invalid completion evidence")
