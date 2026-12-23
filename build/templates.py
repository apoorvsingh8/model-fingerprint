"""Build local count evidence from paired chat prompts without retaining rendered text."""

PROBES = ("user", "system", "multi", "prefill", "tools")


def _validate_variant(variant):
    if isinstance(variant, bool) or not isinstance(variant, int) or variant not in (0, 1):
        raise ValueError("variant must be 0 or 1")


def fixture(kind, variant=0):
    _validate_variant(variant)
    if kind not in PROBES:
        raise ValueError("unknown probe kind")

    if variant == 0:
        user, system, question, answer, prefill = " Ué ", "\tSé", "Qé\n", " Aé", "Pé "
    else:
        user, system, question, answer, prefill = "\tU雪\n", " S雪", "Q雪 ", "\nA雪", "P雪\t"

    messages = []
    if kind == "system":
        messages.append({"role": "system", "content": system})
    elif kind == "multi":
        messages.extend([
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ])
    messages.append({"role": "user", "content": user})
    if kind == "prefill":
        messages.append({"role": "assistant", "content": prefill})

    tools = None
    if kind == "tools":
        tools = [{
            "type": "function",
            "function": {
                "name": "noop",
                "description": "Return null without taking any action.",
                "parameters": {"type": "object", "properties": {}},
            },
        }]

    return {
        "messages": messages,
        "tools": tools,
        "add_generation_prompt": kind != "prefill",
        "continue_final_message": kind == "prefill",
    }


def _sample(render, encode, kind, variant):
    text = render(**fixture(kind, variant))
    if not isinstance(text, str) or not text:
        raise ValueError("invalid render")
    ids = encode(text)
    if not isinstance(ids, list) or not ids:
        raise ValueError("invalid token list")
    tokens = tuple(ids)
    if any(isinstance(i, bool) or not isinstance(i, int) or i < 0 for i in tokens):
        raise ValueError("invalid token ID")
    return text, tokens


def profile(render, encode, variant=0):
    _validate_variant(variant)
    results = {}
    user_text = None
    user_count = None

    for kind in PROBES:
        count = delta = None
        try:
            first = _sample(render, encode, kind, variant)
            second = _sample(render, encode, kind, variant)
            if first != second:
                status = "unstable"
            elif kind != "user" and first[0] == user_text:
                status = "ignored"
            else:
                status = "ok"
                count = len(first[1])
                if kind == "user":
                    user_text, user_count = first[0], count
                if user_count is not None:
                    delta = count - user_count
        except Exception:
            status = "unavailable"
        results[kind] = {"status": status, "count": count, "delta": delta}

    return results
