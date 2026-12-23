from .signal_wire import top_bytes


def _valid_text(value):
    return isinstance(value, str) and 0 < len(value) <= 500


def _completion(response):
    if not isinstance(response, dict) or "error" in response or "errors" in response:
        raise ValueError

    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError

    choice = choices[0]
    if not isinstance(choice, dict) or "error" in choice or "errors" in choice:
        raise ValueError

    reason = choice.get("finish_reason")
    message = choice.get("message")
    if reason not in ("stop", "length") or not isinstance(message, dict):
        raise ValueError
    if message.get("role") != "assistant" or not isinstance(message.get("content"), str):
        raise ValueError
    if message.get("tool_calls") not in (None, []) or message.get("function_call") is not None:
        raise ValueError

    return reason, message["content"]


def collect(endpoint, prefixes, items, scorer):
    try:
        if not isinstance(prefixes, list) or len(prefixes) != 64:
            raise ValueError
        prefixes = tuple(prefixes)
        if not all(_valid_text(prefix) for prefix in prefixes) or len(set(prefixes)) != 64:
            raise ValueError

        if not isinstance(items, list) or len(items) != 12 or not callable(scorer):
            raise ValueError
        seen_ids = []
        probes = []
        for item in items:
            if not isinstance(item, dict) or not _valid_text(item.get("id")) or not _valid_text(item.get("prompt")):
                raise ValueError
            if item["id"] in seen_ids:
                raise ValueError
            seen_ids.append(item["id"])
            probes.append((item, item["prompt"]))

        chat = endpoint.chat
        probabilities = []
        for prefix in prefixes:
            response = chat({
                "messages": [{"role": "user", "content": prefix}],
                "temperature": 0,
                "stream": False,
                "max_tokens": 1,
                "logprobs": True,
                "top_logprobs": 5,
            })
            row = top_bytes(response)
            if row is None:
                raise ValueError
            probabilities.append(row)

        binary = []
        length_stops = 0
        for item, prompt in probes:
            response = chat({
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                "stream": False,
                "max_tokens": 64,
            })
            reason, text = _completion(response)
            if reason == "length":
                length_stops += 1
            binary.append(int(reason == "stop" and bool(text) and bool(scorer(item, text))))

        return {
            "schema": "identify.signals.v1",
            "p": probabilities,
            "b": binary,
            "requests": 76,
            "length_stops": length_stops,
        }
    except Exception:
        pass
    raise ValueError("Signal collection failed") from None
