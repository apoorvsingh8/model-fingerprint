# Performance signals

Timing receives **zero weight** when comparing candidate models. A fast first response or a high token rate can help describe a session, but neither changes which candidate the evidence favors. The [December 23, 2026 timing study](../../eval/results/2026-12-23-timing.md) found that only total latency met all three repeatability criteria in a comparison of two local models.

## What the measurements mean

**Time to first token (TTFT)** measures how long you wait from the start of a request until the first output token arrives. The study used the first nonempty piece of streamed text as a proxy. A server can buffer several tokens before sending visible text, so this measurement can overstate the wait for the first token.

**Tokens per second** describes how quickly output arrives after streaming begins. The study subtracted one from the reported completion token count and divided the result by the seconds from first text to stream completion. Subtracting one accounts for the token assumed to have arrived when the timer started. If the first chunk contains several tokens, the calculation counts some tokens that arrived before the measured interval. End markers and stream framing can also affect the estimate.

**Total latency** measures the full wait from request start to stream completion. It includes the initial delay and the time spent receiving the rest of the response. Two responses can have similar token rates and different total latencies if one is longer.

## How sampling affects comparisons

Changing the sampling temperature can change which tokens a model produces and when it stops. Even with the same prompt and token limit, responses can differ in length. Short responses also give stream framing and buffering more influence over the calculated token rate.

For a useful comparison, keep the prompt, sampling settings and output limit fixed. Record the actual completion token count alongside each timing measurement. The [study protocol](../../eval/results/2026-12-23-timing.md#development-protocol) used temperature zero and a 32-token limit. It did not test how changing temperature affected timing.

## Why timing has zero weight

The study used each model’s first-round measurement for each prompt as a reference. Later observations went to the closer reference. To pass, a metric had to preserve the models’ ordering on all eight prompts, show a median repeat shift smaller than the median gap between references, and match at least 28 of 32 later observations correctly.

In the [dated results](../../eval/results/2026-12-23-timing.md), first text matched 26 of 32 observations and preserved the ordering on six prompts. Its median repeat shift exceeded the median gap. Throughput preserved all eight orderings but matched only 24 of 32 observations. Total latency matched 29 of 32 and passed all three criteria.

Those results cover repeated prompts on two known snapshots on one machine. They leave open how timing performs on unseen prompts, across machines and load levels, or when the model falls outside the candidate set. The [confidence protocol](../../research/confidence-protocol.md) describes proposed methods for gathering independent evidence when models share a tokenizer. The [separate replication](../../eval/results/2026-12-23-replication.md) evaluated a combination of probability and behavior without any timing contribution.
