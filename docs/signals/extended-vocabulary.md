# Extended vocabulary

Two tokenizer references can produce the same prompt counts for ordinary text and still handle a particular string differently. If an ordinary probe leaves several references tied, a marker probe can help narrow that group. The result tells you which references are compatible with the observed counts. It cannot establish the deployed model’s weights, size or exact checkpoint.

## What can differ between references

**Added tokens** are strings a tokenizer can recognize as units. Two references can have the same number of added tokens but differ in which strings they recognize or how they match them. The [reference builder](../extended.md) compares each string and its matching properties, ignoring token IDs. A change in ID alone need not change the count.

**Special tokens** can mark boundaries or serve other roles in formatted input. A tokenizer may list a string as both an added token and a special token. Recognizing that string in user text is a separate behavior from inserting it automatically.

A **postprocessor** can add special tokens after encoding, for example at the beginning or end of a sequence. The [pinned tokenizer comparisons](../../research/tokenizers.md) describe differences in special-token and postprocessor configurations. Different configuration hashes give you a reason to investigate. They do not show whether prompt counts will differ.

## How a marker probe works

A marker is a literal string selected from the added-token definitions. The [marker selection method](../extended.md) tests it in two contexts, called carriers. One places the marker inside a quoted phrase. The other places it between two newlines. For each carrier, subtract the prompt count without the marker from the count with it.

For example, suppose inserting a marker adds one token in the quoted phrase for one reference and three for another. If the two references give the same delta between newlines, that marker does not separate the pair. Its definition must differ, and its deltas must differ on **both carriers**. Offline measurements disable automatic special-token insertion, padding and truncation.

## How to read matched controls

The [matched control](../extended.md#matched-controls) inserts one ASCII space after the marker’s first Unicode code point. For an illustrative marker `<tag>`, the control is `< tag>`. Compare two repeated prompt counts for each of the baseline, control and literal probe on each carrier.

| Outcome | What the counts show |
|---|---|
| Neutralized | The literal and spaced control have equal counts on both carriers. This alone cannot tell you whether the text was escaped. |
| Rejected | The literal is repeatedly rejected on both carriers while controls remain valid and stable. |
| Observable | Stable literal counts differ from the control on both carriers, and both literal deltas match an available reference. |
| Inconclusive | Observations are missing, unstable, mixed or unrecognized. |

Only observable markers narrow the group. To exclude an alternative, a single marker must disagree with it on both carriers. Even one remaining candidate can be inconclusive if an encoder was unavailable or the evidence falls short of that rule.

## Chat versus raw completion

A chat route can wrap a user message in a template. A raw completion route takes a prompt string. The same marker may therefore appear next to different text or special tokens.

Follow the [paired study protocol](../paired-study.md#protocol) and calculate deltas separately for each route. For example, compare a chat probe with its chat baseline and a raw completion probe with its raw baseline. If the marker is observable in chat and neutralized in completion, report both outcomes. The completion counts provide no additional evidence for narrowing the group.
