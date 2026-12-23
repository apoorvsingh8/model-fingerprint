import socket
import json
import unittest
from email.message import Message
from unittest.mock import Mock, patch

import collect


PRIVATE = "PRIVATE_DATA_8f73a2"
MAX_SAFE = (1 << 53) - 1
MAX_BODY = 1_048_576


def valid_result(count=7):
    return {
        "usage": {"prompt_tokens": count},
        "choices": [{
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": PRIVATE},
        }],
    }


def encode(value):
    return json.dumps(value, separators=(",", ":")).encode("utf-8")


def make_headers(length):
    headers = Message()
    headers["Content-Type"] = "application/json"
    headers["Content-Length"] = str(length)
    return headers


class FakeResponse:
    def __init__(self, body):
        self.body = body
        self.headers = make_headers(len(body))
        self.status = 200
        self.offset = 0
        self.chunk_size = 65536
        self.read_sizes = []
        self.entered = 0
        self.exited = 0
        self.read_error = None

    def __enter__(self):
        self.entered += 1
        return self

    def __exit__(self, *args):
        self.exited += 1
        return False

    def read1(self, size):
        self.read_sizes.append(size)
        if self.read_error is not None:
            raise self.read_error
        end = self.offset + min(size, self.chunk_size)
        block = self.body[self.offset:end]
        self.offset += len(block)
        return block


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.reference = {
            "prefix": PRIVATE + "-prefix-",
            "suffix": "-suffix-" + PRIVATE,
            "probes": [f"{PRIVATE}-probe-{i}-é" for i in range(12)],
            "sets": [[8, 2, 11, 0, 5, 7, 1, 10, 4, 3, 9, 6]],
        }
        self.aliases = [PRIVATE + "_A", PRIVATE + "_B", PRIVATE + "_C"]
        self.port = 65432
        self.reset_scenario()

        connection_patch = patch(
            "collect.http.client.HTTPConnection",
            side_effect=self.make_connection,
        )
        clock_patch = patch(
            "collect.time.monotonic",
            side_effect=lambda: self.now,
        )
        self.factory = connection_patch.start()
        self.addCleanup(connection_patch.stop)
        self.clock = clock_patch.start()
        self.addCleanup(clock_patch.stop)

    def reset_scenario(self):
        self.now = 100.0
        self.connections = []
        self.responses = []
        self.audit = Mock()
        self.configure = lambda ordinal, connection, response: None
        if hasattr(self, "factory"):
            self.factory.reset_mock()

    def make_connection(self, host, port, *, timeout):
        ordinal = len(self.connections) + 1
        connection = Mock()
        connection.timeout = timeout
        connection.sock = Mock()
        response = FakeResponse(encode(valid_result(ordinal)))
        connection.getresponse.return_value = response
        self.connections.append(connection)
        self.responses.append(response)
        self.configure(ordinal, connection, response)
        return connection

    def invoke(self):
        return collect.collect(
            self.port,
            self.reference,
            self.aliases,
            audit=self.audit,
        )

    def assert_audit(self, scheduled, attempted, sent, received, validated,
                     stage, reason):
        expected = {
            "scheduled": scheduled,
            "attempted": attempted,
            "sent": sent,
            "received": received,
            "validated": validated,
            "failed": attempted - validated,
            "unattempted": scheduled - attempted,
            "stage": stage,
            "reason": reason,
            "ordinal": attempted,
        }
        self.audit.assert_called_once_with(expected)
        actual = self.audit.call_args.args[0]
        self.assertNotIn(PRIVATE, repr(actual))
        for key, value in expected.items():
            self.assertIs(type(actual[key]), type(value))

    def assert_cleanup(self):
        for connection, response in zip(self.connections, self.responses):
            connection.close.assert_called_once_with()
            self.assertEqual(response.exited, response.entered)
            self.assertIn(response.entered, (0, 1))

    def assert_failure(self, ordinal, stage, reason, *, sent=None,
                       received=None, validated=None, scheduled=39):
        if sent is None:
            sent = ordinal
        if received is None:
            received = ordinal
        if validated is None:
            validated = max(0, ordinal - 1)

        sentinel = object()
        result = sentinel
        with self.assertRaises(collect.CollectionError) as caught:
            result = self.invoke()

        self.assertIs(result, sentinel)
        error = caught.exception
        self.assertEqual(error.args, ("Collection failed",))
        self.assertNotIn(PRIVATE, str(error))
        self.assertNotIn(PRIVATE, repr(error))
        self.assertEqual(vars(error), {})
        self.assertIsNone(error.__cause__)
        self.assertIsNone(error.__context__)
        self.assert_audit(
            scheduled, ordinal, sent, received, validated, stage, reason,
        )
        self.assertEqual(self.factory.call_count, ordinal)
        self.assertEqual(len(self.connections), ordinal)
        self.assert_cleanup()

    def set_body(self, response, body):
        response.body = body
        response.headers = make_headers(len(body))

    def fail_with_body(self, body, stage, reason, ordinal=1):
        def configure(number, connection, response):
            if number == ordinal:
                self.set_body(response, body)

        self.configure = configure
        self.assert_failure(ordinal, stage, reason)
        self.assertEqual(self.responses[-1].entered, 1)

    def test_success_order_payloads_boundaries_and_cleanup(self):
        counts = [0, MAX_SAFE] + list(range(3, 40))

        def configure(number, connection, response):
            value = valid_result(counts[number - 1])
            if number % 2 == 0:
                value["choices"][0]["finish_reason"] = "length"
                value["choices"][0]["message"]["content"] = ""
            self.set_body(response, encode(value))
            response.chunk_size = 17
            response.headers.replace_header(
                "Content-Type", ' Application/JSON ; Charset = "UTF-8" \t',
            )
            response.headers["Content-Encoding"] = " Identity "

        self.configure = configure
        result = self.invoke()
        self.assertEqual(result, [
            {
                "alias": alias,
                "counts": counts[i * 13:(i + 1) * 13],
                "requests": 13,
            }
            for i, alias in enumerate(self.aliases)
        ])
        self.assert_audit(39, 39, 39, 39, 39, "complete", "ok")
        self.assertEqual(self.factory.call_count, 39)
        literals = [""] + [
            self.reference["probes"][i] for i in self.reference["sets"][0]
        ]
        for i, (connection, response) in enumerate(
            zip(self.connections, self.responses)
        ):
            args, kwargs = self.factory.call_args_list[i]
            self.assertEqual(args, (socket.inet_ntoa(socket.INADDR_LOOPBACK.to_bytes(4, "big")), self.port))
            self.assertEqual(kwargs, {"timeout": 10.0})
            connection.connect.assert_called_once_with()
            connection.getresponse.assert_called_once_with()
            connection.request.assert_called_once()
            args, kwargs = connection.request.call_args
            self.assertEqual(args, ("POST", "/v1/chat/completions"))
            self.assertEqual(kwargs["headers"], {
                "Content-Type": "application/json",
                "Connection": "close",
            })
            self.assertIsInstance(kwargs["body"], bytes)
            payload = json.loads(kwargs["body"].decode("ascii"))
            self.assertEqual(payload, {
                "model": "default_model",
                "messages": [{
                    "role": "user",
                    "content": (
                        self.reference["prefix"]
                        + literals[i % 13]
                        + self.reference["suffix"]
                    ),
                }],
                "temperature": 0,
                "max_tokens": 1,
                "stream": False,
            })
            self.assertEqual(response.entered, 1)
            self.assertEqual(response.offset, len(response.body))
            self.assertGreater(len(response.read_sizes), 1)
            self.assertTrue(all(0 < size <= 65536 for size in response.read_sizes))
            for timeout_call in connection.sock.settimeout.call_args_list:
                self.assertEqual(timeout_call.args, (10.0,))
        self.assert_cleanup()

    def test_failure_at_first_middle_and_last_never_returns_partial_results(self):
        for ordinal in (1, 20, 39):
            with self.subTest(ordinal=ordinal):
                self.reset_scenario()
                value = valid_result()
                value["choices"][0]["message"]["content"] = None
                self.fail_with_body(
                    encode(value), "content", "invalid_content", ordinal,
                )

    def test_duplicate_literals_rejected_before_any_request(self):
        self.reference["probes"][11] = self.reference["probes"][2]
        self.assert_failure(
            0, "input", "invalid_input", scheduled=0, sent=0, received=0,
        )
        self.factory.assert_not_called()

    def test_invalid_inputs_fail_before_transport(self):
        cases = [
            ("port", 0),
            ("port", 65536),
            ("port", True),
            ("aliases", ["A", "A", "B"]),
            ("aliases", ["A", "B", "C" * 65]),
            ("aliases", ["A", "B", "bad alias"]),
            ("aliases", ["A", "B"]),
            ("indices", list(range(11)) + [0]),
            ("indices", list(range(11)) + [12]),
            ("indices", [False] + list(range(1, 12))),
            ("indices", list(range(11))),
        ]
        original_port = self.port
        original_aliases = self.aliases
        original_indices = self.reference["sets"][0]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                self.reset_scenario()
                self.port = value if field == "port" else original_port
                self.aliases = value if field == "aliases" else original_aliases
                self.reference["sets"][0] = (
                    value if field == "indices" else original_indices
                )
                self.assert_failure(
                    0, "input", "invalid_input", scheduled=0,
                    sent=0, received=0,
                )
                self.factory.assert_not_called()

    def test_bad_usage(self):
        for usage in (
            None, [], {}, {"error": PRIVATE, "prompt_tokens": 1},
            *({"prompt_tokens": count} for count in (
                True, False, -1, MAX_SAFE + 1, 1.0, "7", None,
            )),
        ):
            with self.subTest(usage=usage):
                self.reset_scenario()
                value = valid_result()
                value["usage"] = usage
                self.fail_with_body(encode(value), "usage", "invalid_usage")

    def test_malformed_json_and_duplicate_keys(self):
        valid = encode(valid_result())
        bodies = [
            b'{"private":"' + PRIVATE.encode() + b'"',
            b"\xff",
            valid + b" trailing",
            valid.replace(b'"prompt_tokens":7', b'"prompt_tokens":7,"prompt_tokens":8'),
            valid.replace(b'"usage":', b'"usage":{},"usage":'),
            valid.replace(b'"prompt_tokens":7', b'"prompt_tokens":7,"prompt_\\u0074okens":8'),
            *(
                valid[:-1] + b',"extra":' + literal + b"}"
                for literal in (b"NaN", b"Infinity", b"-Infinity", b"1e999")
            ),
        ]
        for body in bodies:
            with self.subTest(body=body):
                self.reset_scenario()
                self.fail_with_body(body, "json", "malformed_json")

    def test_response_and_choice_rejections(self):
        for value in (None, [], {"error": PRIVATE}, dict(valid_result(), error=None)):
            with self.subTest(value=value):
                self.reset_scenario()
                self.fail_with_body(
                    encode(value), "response", "invalid_response",
                )

        choice = valid_result()["choices"][0]
        message = choice["message"]
        for choices in (
            None, [], [choice, choice], [None],
            [dict(choice, error=PRIVATE)],
            [dict(choice, finish_reason="content_filter")],
            [dict(choice, finish_reason=None)],
            [dict(choice, message=None)],
            [dict(choice, message=dict(message, role="user"))],
            [dict(choice, message=dict(message, error=PRIVATE))],
        ):
            with self.subTest(choices=choices):
                self.reset_scenario()
                value = dict(valid_result(), choices=choices)
                self.fail_with_body(encode(value), "choice", "invalid_choice")

    def test_http_rejection_does_not_read_body(self):
        for status in (201, 302, 429, 500):
            with self.subTest(status=status):
                self.reset_scenario()

                def configure(number, connection, response):
                    response.status = status
                    response.body = PRIVATE.encode()

                self.configure = configure
                self.assert_failure(1, "status", "rejected_status", received=0)
                self.assertEqual(self.responses[0].read_sizes, [])
                self.assertEqual(self.responses[0].entered, 1)

    def test_invalid_headers(self):
        cases = [
            ("Content-Type", []),
            ("Content-Type", ["application/json", "application/json"]),
            ("Content-Type", ["text/plain"]),
            ("Content-Type", ["application/json; charset=latin-1"]),
            ("Content-Type", ["application/json; extra=" + PRIVATE]),
            ("Content-Encoding", ["gzip"]),
            ("Content-Encoding", ["identity", "identity"]),
            ("Transfer-Encoding", ["chunked"]),
            ("Transfer-Encoding", [""]),
            ("Content-Length", []),
            ("Content-Length", ["10", "10"]),
            ("Content-Length", ["0"]),
            ("Content-Length", ["-1"]),
            ("Content-Length", ["+1"]),
            ("Content-Length", ["1.0"]),
            ("Content-Length", ["١٢"]),
            ("Content-Length", [str(MAX_BODY + 1)]),
        ]
        for name, values in cases:
            with self.subTest(name=name, values=values):
                self.reset_scenario()

                def configure(number, connection, response):
                    del response.headers[name]
                    for value in values:
                        response.headers[name] = value

                self.configure = configure
                self.assert_failure(1, "headers", "invalid_headers", received=0)
                self.assertEqual(self.responses[0].read_sizes, [])
                self.assertEqual(self.responses[0].entered, 1)

    def test_maximum_body_and_read_size_boundary(self):
        def configure(number, connection, response):
            if number == 1:
                self.set_body(response, response.body.ljust(MAX_BODY, b" "))

        self.configure = configure
        result = self.invoke()
        self.assertEqual(result[0]["counts"][0], 1)
        self.assertEqual(self.responses[0].read_sizes, [65536] * 16)
        self.assert_audit(39, 39, 39, 39, 39, "complete", "ok")
        self.assert_cleanup()

    def test_transport_errors_and_timeouts_by_stage(self):
        for exception_type in (TimeoutError, OSError):
            for stage in ("connect", "send", "headers", "body"):
                with self.subTest(exception=exception_type, stage=stage):
                    self.reset_scenario()

                    def configure(number, connection, response):
                        if number != 20:
                            return
                        error = exception_type(PRIVATE)
                        if stage == "connect":
                            connection.connect.side_effect = error
                        elif stage == "send":
                            connection.request.side_effect = error
                        elif stage == "headers":
                            connection.getresponse.side_effect = error
                        else:
                            response.read_error = error

                    self.configure = configure
                    reason = (
                        "timeout" if exception_type is TimeoutError
                        else "transport_error"
                    )
                    sent = 19 if stage in ("connect", "send") else 20
                    self.assert_failure(
                        20, stage, reason, sent=sent, received=19,
                    )
                    self.assertEqual(
                        self.responses[-1].entered, int(stage == "body"),
                    )

    def test_deadline_expiration_after_operations(self):
        for stage in ("connect", "send", "headers", "body"):
            with self.subTest(stage=stage):
                self.reset_scenario()

                def expire():
                    self.now += 10.0

                def configure(number, connection, response):
                    if stage == "connect":
                        connection.connect.side_effect = expire
                    elif stage == "send":
                        connection.request.side_effect = lambda *a, **kw: expire()
                    elif stage == "headers":
                        def delayed_headers():
                            expire()
                            return response

                        connection.getresponse.side_effect = delayed_headers
                    else:
                        original_read = response.read1

                        def delayed_read(size):
                            block = original_read(size)
                            expire()
                            return block

                        response.read1 = delayed_read

                self.configure = configure
                self.assert_failure(
                    1, stage, "timeout",
                    sent=0 if stage == "connect" else 1,
                    received=0,
                )
                self.assertEqual(
                    self.responses[0].entered,
                    int(stage in ("headers", "body")),
                )

    def test_deadline_is_shared_across_stages_and_reads(self):
        def configure(number, connection, response):
            def advance(seconds):
                self.now += seconds

            connection.connect.side_effect = lambda: advance(2)
            connection.request.side_effect = lambda *a, **kw: advance(3)

            def getresponse():
                advance(1)
                return response

            connection.getresponse.side_effect = getresponse
            response.chunk_size = 5
            original_read = response.read1

            def read(size):
                block = original_read(size)
                advance(2)
                return block

            response.read1 = read

        self.configure = configure
        self.assert_failure(1, "body", "timeout", received=0)
        timeouts = [
            call.args[0]
            for call in self.connections[0].sock.settimeout.call_args_list
        ]
        self.assertEqual(timeouts, [8.0, 5.0, 4.0, 2.0])
        self.assertEqual(len(self.responses[0].read_sizes), 2)

    def test_short_read_never_validates_even_if_available_json_is_valid(self):
        def configure(number, connection, response):
            if number == 39:
                response.chunk_size = 11
                response.headers.replace_header(
                    "Content-Length", str(len(response.body) + 1),
                )

        self.configure = configure
        self.assert_failure(39, "body", "truncated", received=38)
        response = self.responses[-1]
        self.assertEqual(response.offset, len(response.body))
        self.assertEqual(response.read_sizes[-1], 1)
        self.assertEqual(response.entered, 1)

    def test_audit_failure_suppresses_complete_results(self):
        self.audit.side_effect = RuntimeError(PRIVATE)
        self.assert_failure(
            39, "complete", "ok", sent=39, received=39, validated=39,
        )

    def test_audit_failure_preserves_original_failure_summary(self):
        self.audit.side_effect = RuntimeError(PRIVATE)
        self.fail_with_body(b"{" + PRIVATE.encode(), "json", "malformed_json", 20)


if __name__ == "__main__":
    unittest.main()
