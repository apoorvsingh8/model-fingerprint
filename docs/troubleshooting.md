# Troubleshooting Model Fingerprint

Only query endpoints you’re authorized to use. Keep credentials out of browser input, saved results and shared logs.

## Check which collector you’re using

The [generated scripts](../README.md#run-a-comparison) use `BASE_URL`, `MODEL` and `API_KEY`. Review the Bash, Python or [Adaptive Python](adaptive.md) implementation shown in the app. Paste the complete `IDENTIFY v1` or `IDENTIFY v2` line into the browser with the fields in their original order.

The [CLI](cli.md) uses `OPENAI_BASE_URL`, `OPENAI_MODEL` and `OPENAI_API_KEY`. It writes JSON. Changing a script variable won’t update the CLI configuration.

## Usage counts are missing

If the endpoint returns an answer but collection fails, inspect the response’s `usage` object for `prompt_tokens`. Check whether the provider reports input counts and whether a proxy strips usage data.

For example, if you see only `total_tokens`, don’t substitute that value for the prompt count. Enable prompt usage reporting or choose an authorized endpoint that supplies it. Collect a fresh result.

## The provider rejects requests

The CLI intentionally emits a generic error. Check the HTTP status in authorized provider logs if available. For `401` or `403`, verify authentication and model access in the collector’s environment. For `404`, check the model identifier and confirm the base URL ends in `/v1`. Configure the final HTTPS URL directly because the CLI won’t follow redirects.

## Collection times out or hits a rate limit

The [CLI request implementation and limits](cli.md#request-limits) allow 15 seconds per socket. Requests run serially at least 3.5 seconds apart. A run lasting longer than 15 seconds may still be progressing.

For repeated timeouts, check provider availability and proxy timeout settings. For `429`, wait for the provider’s rate limit to reset. The CLI retries only `429` and `503`, with three attempts total at most. A `Retry-After` value outside 0–8 seconds or in HTTP date format prevents another attempt. Check generated scripts separately for their retry behavior.

## Counts change between runs

Repeat collection with the same set and options. For example, if the baseline used set `4` with adaptive collection, run

```sh
identify run --set 4 --adaptive > baseline.json
identify drift baseline.json > drift.json
```

Check whether a proxy rewrites messages, injects instructions or changes routing. If authorized, compare direct and proxied runs under otherwise identical conditions. Review the [chat-template measurements](chat-templates.md) for formatting differences. A count change alone cannot establish a model change.

## A JSON file won’t load

Check the command’s exit status and whether redirection left an empty file. Test an individual count result with `identify report baseline.json`. For the [drift example](cli.md#collect-and-compare-two-runs), save only the `current` object from `drift.json` before loading it as a result.

## Signal collection or matching fails

[Signal collection](cli.md#compare-signal-profiles) requires temperature zero, `logprobs`, `top_logprobs=5` and exact token bytes. Check provider support using the [prefixes](../eval/replication_prefixes.json) and [questions](../eval/replication_questions.json) used by the collector. Never reconstruct missing bytes from displayed text.

If `match` reports `used` as zero, fewer than 32 prefixes met the shared probability requirements. Verify vocabulary, byte boundaries, rendering and sampling across all three endpoints. Leave the tie unresolved if you can’t establish compatibility.
