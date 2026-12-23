# Model Fingerprint FAQ

## What can a match tell me?

A match tells you which reference groups have token counts closest to yours. Several models can share a tokenizer. If two models belong to the same group, even a perfect match leaves both possibilities open. See the [research index](../research/INDEX.md) for reference coverage and reproduction instructions.

## What does my endpoint need to support?

Use an endpoint you have permission to test. It must accept chat completion requests and report prompt token counts. Set `BASE_URL` to the API base URL ending in `/v1` and `MODEL` to an identifier the endpoint accepts. Use HTTPS. Adaptive Python allows HTTP only for literal loopback addresses.

Follow the [quick start](../README.md#run-a-comparison) to generate and review the Bash or Python script before running it locally.

## What goes into the browser?

Paste only the output line beginning with `IDENTIFY v1` or `IDENTIFY v2`. Keep the fields in their original order. The browser scores the counts. The generated script sends the probes to your configured endpoint.

If you leave `API_KEY` unset, the script prompts for it with hidden input. Keep keys out of the browser, screenshots and shared logs.

## Why does a full comparison take 13 requests?

One request measures a baseline. The other 12 measure probes. Subtracting the baseline helps account for a fixed amount of formatting added to every request.

For example, suppose the baseline uses 8 prompt tokens and a probe uses 15. The difference is 7. If the server adds 3 tokens to both requests, the difference stays 7.

## How much will it cost and how long will it take?

Check your provider’s rates for input and output tokens. Request count alone won’t give you a price. The [CLI](cli.md#request-limits) requests at most one output token per count request and spaces requests at least 3.5 seconds apart. A full run has 12 gaps, so spacing alone accounts for at least 42 seconds. Responses and retries can add time.

## When should I stop?

Choose [Adaptive Python](adaptive.md) to let the planner stop after 5–13 requests, including the baseline. Paste the complete line it produces. Choose a full run if you want all 12 probe measurements.

If a shared group answers your question, stop there. To investigate a tie, [compare signal profiles](cli.md#compare-signal-profiles) only if you control two compatible references. Three profiles cost 228 requests before retries. Leave the tie unresolved if you can’t verify compatibility.

## Can I compare against my own tokenizer?

Yes. Open [Custom references](custom-references.md) and import a `tokenizer.json` file, a single CLI result or a saved profile. For example, import yesterday’s CLI result, give it a display name and paste today’s result line. Look under **Custom references** for the separate score.

Profiles stay in the current tab. Export any you want to reuse. Imports leave adaptive probe selection, built-in results and drift status unchanged.

See the [documentation index](README.md) and [project source](../README.md) for the available comparison methods and their implementations.
