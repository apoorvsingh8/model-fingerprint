# Chat-template fingerprint study

## Research question

For a fixed model and tokenizer, how does reported prompt token usage change when a single user message becomes a system-plus-user exchange, a multi-turn conversation, an assistant prefill, or a request with tool definitions?

The study compares **observed usage patterns under recorded configurations**. A match supports compatibility with a tested reference. It does not identify an engine, model, or template uniquely. This protocol describes a proposed experiment. It contains no measured template fingerprints.

## What the sources establish

| Server | Documented behavior | Confidence and scope |
|---|---|---|
| llama.cpp | The server can take a template file through `--chat-template-file`, overriding the default from model metadata. [Server README](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) | High for the documented override. The effective template of any particular deployment remains unknown. |
| vLLM | Chat serving requires a chat template. `--chat-template` can supply a file or a literal template string when configuring the server. [OpenAI-compatible server documentation](https://docs.vllm.ai/en/latest/serving/openai_compatible_server/) | High for the documented requirement and override forms. The active configuration remains unknown. |
| SGLang | A DeepSeek-V3 example involving tools passes a Jinja file through `--chat-template`. [DeepSeek-V3 cookbook](https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V3) | High for this example only. General behavior across models and other tool configurations is unverified. |
| TGI | The Messages API documentation describes use with language models that have a chat template. [Messages API documentation](https://huggingface.co/docs/text-generation-inference/messages_api) | High for the documented use case. Template selection and override behavior remain open. |

These pages can change. Their descriptions do not establish behavior for pinned engine releases. None establishes equivalent endpoints, acceptance of the proposed probes, or what a prompt usage counter includes. Verify each separately for every tested build. [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) · [vLLM](https://docs.vllm.ai/en/latest/serving/openai_compatible_server/) · [SGLang](https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V3) · [TGI](https://huggingface.co/docs/text-generation-inference/messages_api)

## Study design

### Keep tokenizer and template evidence separate

Use the project's 27 tokenizer groups as candidate strata. Carry forward every group consistent with the independent tokenizer evidence. Within each retained group, compare the message-level usage patterns against authorized local references. If tokenizer evidence is inconclusive, retain all 27 groups and report any remaining ambiguity.

Record model revision, tokenizer revision and settings, engine build, endpoint, template source, override state, and request options separately. Mark unavailable fields as unknown. A model name alone cannot establish the effective template where an override is possible. [llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) · [vLLM](https://docs.vllm.ai/en/latest/serving/openai_compatible_server/)

Where supported, run both comparisons.

- Hold the engine, model, tokenizer, and request options fixed while changing only the configured template. Confirm the override took effect locally.
- Hold the model, tokenizer, and authorized template fixed across engines where the configuration can be verified. Report remaining differences as unexplained until rendering and accounting can be checked independently.

Keep unverified defaults in a separate observational comparison. Do not infer a general SGLang override mechanism from the [DeepSeek-V3 example](https://docs.sglang.io/cookbook/autoregressive/DeepSeek/DeepSeek-V3) or a TGI override mechanism from the [Messages API guide](https://huggingface.co/docs/text-generation-inference/messages_api).

### Establish eligibility before scoring

Run active requests only from a user-run local script against explicitly authorized targets. Keep the browser view static and limited to imported, sanitized results. Use synthetic messages and inert tool definitions. Execute no tools and include no secrets in fixtures, logs, reports, or browser assets.

For each build and endpoint, first check the accepted request shape, the meaning of assistant continuation, and the availability and documented meaning of a prompt token count. Record the original usage field name. Never substitute total usage or a local estimate for missing reported prompt usage.

| Status | Decision rule |
|---|---|
| Comparable | The intended operation and a comparable prompt count are verified. Include the pair in scoring. |
| Unsupported | A documented limitation or explicit capability rejection establishes that the operation is unavailable for this configuration. Exclude it from scoring. |
| Unverified | The request fails ambiguously, the feature may have been ignored, continuation semantics differ, or usage is missing or unclear. Investigate and exclude it from scoring. |
| Unstable | Identical controls produce different counts. Retain the observations and withhold a match for the affected comparison. |
| Mismatched | A stable, comparable pair disagrees with a candidate's predicted delta. Count this as evidence against that candidate under the tested assumptions. |

An accepted request alone does not establish that the server used a supplied field. Check the effective input locally where authorized. A zero delta alone cannot resolve whether a feature was ignored.

### Paired probes

Use the same final user text `U` throughout each fixture family. Let `S` be a system message, `Q` an earlier user message, `A` its assistant reply, and `P` a partial assistant answer. Fix all unrelated request options within each pair.

| Probe | Control | Variant | Interpretation |
|---|---|---|---|
| Single user | `[user U]` | Identical replay | Establish repeatability and retain the absolute count. |
| System plus user | `[user U]` | `[system S, user U]` | Measure the whole change associated with adding `S`. |
| Multi-turn | `[user U]` | `[user Q, assistant A, user U]` | Measure the whole change associated with adding a completed exchange. |
| Assistant prefill | `[user U]` | Same conversation with `P` supplied through a verified continuation mechanism | Include any change in generation markers in the predicted difference. Treat an ordinary completed assistant turn as a separate operation. |
| Tool definitions | `[user U]` without tools | Same messages with one fixed synthetic tool definition | Keep tool-choice settings equivalent where possible. If another setting must change, label the comparison as combined or exclude it. |

Repeat each control and variant at least three times, interleave their order, and replay the baseline at the beginning and end of each block. Preserve individual counts. If a control drifts, check the build, routing, configuration, and usage semantics before rerunning the block.

Vary content independently of structure. Include short and long text, leading and trailing spaces, newlines, punctuation, and non-ASCII text. For prefill, vary the final characters of `P`. For tools, vary one description while preserving the schema. Reserve separate content and combinations for validation.

## Analysis and limits

For reported prompt count $C$, control $b$, and variant $v$, calculate

$$
\Delta C = C(v)-C(b).
$$

For candidate $j$, render and tokenize both complete inputs offline to obtain $R_j(b)$ and $R_j(v)$. Compare the observed delta with the predicted delta using

$$
e_j = \Delta C-\bigl(R_j(v)-R_j(b)\bigr).
$$

Preserve absolute residuals $C(x)-R_j(x)$ alongside paired residuals. If $C(x)=R_j(x)+k$ for both requests, the constant $k$ cancels exactly. A fixed hidden prefix satisfies this assumption only if its **net token contribution** stays constant. Identical prefix text alone gives no such guarantee.

For tokenizer $T$ and adjacent strings $a,b$, the study must allow for

$$
|T(a \mathbin{\|} b)| \ne |T(a)|+|T(b)|.
$$

A boundary between a prefix and rendered content, or between message text and a delimiter, can therefore affect a delta. Tokenize complete renders and use the boundary variants to test sensitivity. Avoid interpreting a measured difference as a fixed per-role overhead.

A constant residual is consistent with an additive offset but cannot establish a hidden prefix. A nonconstant residual rules out a single additive correction for that candidate over those observations. **Counts alone cannot distinguish causes that produce the same residual pattern.** Possible explanations to test include different rendering, tokenizer settings, hidden input, continuation handling, or accounting rules. Attribution requires independent evidence such as authorized local inspection of rendered input and counted token IDs.

## Offline references and validation

1. Use only authorized local template, tokenizer, and configuration files. Pin revisions and record local identifiers, renderer settings, special-token handling, generation-marker behavior, and tool serialization. Keep templates and rendered prompts private. Publish only sanitized fixture identifiers, configuration labels, counts, deltas, and decisions.
2. Reproduce each candidate's full request rendering offline. Where local inspection is authorized, compare the reference with the server's rendered input and token IDs before interpreting usage discrepancies. Mark unavailable checks explicitly.
3. Split fixtures into development and held-out sets before candidate selection. Hold out entire text families and structural combinations so a replay of development content cannot serve as validation.
4. Freeze candidate configurations, eligibility rules, and required probe coverage before opening the held-out results. Require exact agreement on stable, comparable integer deltas. Report excluded probes and coverage alongside every decision.
5. Report all surviving candidates. If several agree, retain the tie. If none agree, report no reference match. Abstain from identification when coverage is insufficient, controls drift, accounting is unclear, or the surviving candidates cannot be distinguished.

## Confidence and next checks

**Current confidence is high for the narrow documentation claims and unassessed for empirical fingerprints.** No engine ranking, observed offset, or tokenizer-group assignment follows from the linked sources.

Use **strong support** for a reference match only when configuration and accounting are independently verified, controls are stable, and the candidate uniquely passes the preregistered held-out comparisons within the tested set. Use **limited support** for agreement on a narrower verified subset and describe the missing coverage. Abstain from a unique attribution whenever alternatives remain.

The first checks are to pin each build, verify which endpoints expose comparable prompt usage, and determine whether prefill and tools are honored. Then test whether changing only the template changes the observed pattern, whether any absolute offset stays constant across boundary variants, and which of the 27 tokenizer groups remain indistinguishable on held-out fixtures.
