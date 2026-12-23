import json


_MAX_INT = 2**53 - 1
_ROOT = {"id", "system_fingerprint", "model", "object", "created", "choices", "usage"}
_USAGE = {"prompt_tokens", "completion_tokens", "total_tokens"}


def _require(condition):
    if not condition:
        raise ValueError()


def _object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _reject_number(_):
    raise ValueError()


def _keys(value, expected):
    _require(type(value) is dict and value.keys() == expected)


def _uint(value):
    _require(type(value) is int and 0 <= value <= _MAX_INT)
    return value


def _string(value):
    _require(type(value) is str)
    value.encode("utf-8")


def _validate(body, mode):
    _require(type(mode) is str and mode in ("strict", "count-v1"))
    _require(type(body) is bytes and 1 <= len(body) <= 1048576)
    root = json.loads(
        body.decode("utf-8"),
        object_pairs_hook=_object,
        parse_float=_reject_number,
        parse_constant=_reject_number,
    )
    _keys(root, _ROOT)
    for key in ("id", "system_fingerprint"):
        _string(root[key])
        _require(root[key].strip())
    _require(root["model"] == "default_model")
    _require(root["object"] == "chat.completion")
    _uint(root["created"])

    choices = root["choices"]
    _require(type(choices) is list and len(choices) == 1)
    choice = choices[0]
    _keys(choice, {"index", "finish_reason", "message"})
    _require(_uint(choice["index"]) == 0)
    _require(choice["finish_reason"] in ("stop", "length"))
    message = choice["message"]
    _keys(message, {"role", "content"})
    _require(message["role"] == "assistant")
    content = message["content"]
    if content is None:
        _require(mode == "count-v1")
        status = "null"
    else:
        _string(content)
        status = "text" if content else "empty"

    usage = root["usage"]
    _require(type(usage) is dict)
    details = "prompt_tokens_details"
    _keys(usage, _USAGE | {details} if details in usage else _USAGE)
    prompt = _uint(usage["prompt_tokens"])
    completion = _uint(usage["completion_tokens"])
    _require(completion <= 1)
    _require(_uint(usage["total_tokens"]) == prompt + completion)
    if details in usage:
        _keys(usage[details], {"cached_tokens"})
        _require(_uint(usage[details]["cached_tokens"]) <= prompt)
    return prompt, status


def validate(body, *, mode="strict"):
    try:
        return _validate(body, mode)
    except (ValueError, RecursionError):
        pass
    del body, mode
    raise ValueError() from None
