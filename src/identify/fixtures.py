"""Paired probes shared with the downloadable script."""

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
