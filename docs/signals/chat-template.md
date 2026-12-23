# Chat-template signals

A chat template turns a list of messages into the text a model receives. Role markers, separators, and a prompt for the next assistant turn can all contribute tokens beyond the message text. This **message overhead** can change with the order and number of turns.

The comparison uses `usage.prompt_tokens` to check which public references fit an endpoint’s reported counts. Keep this evidence separate from tokenizer evidence. Different templates can use the same tokenizer, and a server can override a model’s default template. The [research protocol](../../research/templates.md) describes these limits and the proposed study design.

## What the structure probes measure

The [comparison guide](../chat-templates.md) describes eight default requests. For each of two sets of message text, called fixtures, the probe sends four requests.

| Request | What to look for |
| --- | --- |
| Single user message | The baseline count for this fixture |
| System message followed by a user message | How much the count changes when a system message is added |
| Multi-turn conversation | How the count changes with conversation history and role transitions |
| Repeat of the single user message | Whether identical input gives the same count |

Subtracting the baseline from another count gives the cost of the whole change. Adding a system message adds both its text and any formatting the template applies. The difference alone cannot tell you how many tokens the role marker costs.

## Compare the counts

For each measured case, subtract the reference count from the endpoint count. A compatible reference must cover every measurement and give the same difference across both fixtures.

Suppose a reference counts 100 tokens for a user message and 124 for a system-plus-user exchange. An endpoint reports 107 and 131. The differences are `107 − 100 = 7` and `131 − 124 = 7`. Both also give the same increase of 24 tokens when the system message is added.

Now suppose the multi-turn reference count is 160 and the endpoint reports 169. The difference is `169 − 160 = 9`. That conflicts with the earlier offset of seven, even though the first two cases agree.

A constant offset could reflect a hidden prompt or a difference in what the usage counter includes. Even if every difference is seven, the counts alone cannot establish that the endpoint inserts a seven-token system message.

## When optional probes help

The `--tools` option adds an inert tool definition to a request for each fixture. Compare the count with tools against the corresponding baseline. If two references tie on message structure but add different numbers of tokens for the same schema, this measurement can distinguish them. The probe never executes a tool. An unchanged count leaves open whether the endpoint ignored the field.

The `--prefill` option tests continuation of a final assistant message. Use either option only when you know the endpoint honors the relevant fields. Check the [optional measurement instructions](../chat-templates.md#optional-measurements) before collecting counts.

## How callers should interpret the evidence

Check the repeated controls first. If either repeat differs from its original, treat the run as **invalid** and investigate count stability before comparing references.

For a stable run, report **insufficient evidence** when a reference lacks a measured case. Report a **conflict** when covered counts disagree on the offset. Keep every fully covered reference with a constant offset as **compatible**.

The panel assigns no numeric confidence score. If several references fit, report the tie. Even a single compatible reference establishes only that its count pattern fits the measured requests. The active template, serving engine, and model weights remain uncertain.
