# Compare chat templates

The optional **Compare chat templates** panel checks whether an endpoint’s reported prompt token counts are compatible with chat formats in a public reference catalog. It works independently of the ordinary tokenizer workflow. You can run either comparison on its own.

Chat templates turn messages, roles, and optional tool definitions into the text a model receives. Different templates can produce different token counts for the same conversation. A match tells you which reference formats fit your measurements. It cannot identify model weights or establish how a hosted service is configured.

## Run a comparison

1. Open **Compare chat templates** on the public site and download [template_probe.py](../site/template_probe.py). Run it locally with Python 3.11 or later. Use only endpoints you’re authorized to test.
2. Set `BASE_URL` to the API base URL ending in `/v1`. Use HTTPS. HTTP is allowed only for a literal loopback address. Set `MODEL` to the model name accepted by the endpoint.
3. Set `API_KEY` in your environment or leave it unset to enter the key at a hidden prompt.
4. From the download directory, run `python3 template_probe.py`. Wait for the collection to finish.
5. Copy the exact compact line beginning with `TEMPLATE v1`. Paste the entire line into the panel and select **Compare templates**. Keep your API key out of the panel.

The default run sends eight requests. For each of two fixtures, it sends a single user message, a system message followed by a user message, a multi-turn conversation, and a repeat of the single-user request. The repeats check whether the endpoint reports consistent counts for identical input.

The probe requests one completion token per call, waits 3.5 seconds between calls, and never retries. It reads `usage.prompt_tokens` from each JSON response and uses fixed error messages. The endpoint must report prompt token counts for the comparison to work.

### Optional measurements

Use these flags only when you know the server honors the corresponding request fields. A server may accept a field and silently ignore it.

- `--tools` adds two requests with inert tool definitions. The probe never executes a tool.
- `--prefill` adds two assistant continuation requests with `continue_final_message` set to `true` and `add_generation_prompt` set to `false`.

## Interpret the results

The panel compares available counts. For a reference to match, it must cover every measured count, and the difference between the endpoint count and the reference count must stay constant across all measured cases and both fixture variants.

For example, if every endpoint count is seven tokens higher than its reference count, the reference is compatible. If the difference changes from seven to nine on the multi-turn conversation, the counts conflict. A constant offset alone does not prove that the server adds a hidden system prompt.

Missing reference coverage means **insufficient** evidence. Disagreement among covered counts means a **conflict**. If a repeated user control differs from its original measurement, the comparison is invalid. Check that identical requests produce stable counts before collecting a new run.

Several references can fit the same measurements. The panel assigns no numeric confidence score. Optional measurements can help distinguish tied references when both the endpoint and the catalog support the feature.

## How the public catalog is built

The chat template catalog is separate from the ordinary tokenizer reference. Of 42 pinned source entries, 33 have usable repeated user controls, six have no template, and three are unsupported. Some features are ignored or unavailable even among the 33 usable entries. The public `template-reference.json` contains repository identifiers, revisions, status labels, derived counts and deltas.

The builder prefers the pinned standalone template. Otherwise it looks for an inline template or a named default in the tokenizer configuration. See [the research protocol](../research/templates.md) for limitations. To reproduce the catalog, use Transformers 5.27.1, tokenizers 0.23.3, and Jinja2 3.1.6. Run `python -m build.template_catalog --sources data/sources.json --cache build/cache --trusted-assets` only on reviewed files. Never execute untrusted templates.

## Troubleshooting

If the script stops, verify the base URL, credentials, model name and support for system messages. Retry without optional flags if your server does not support those features. The script never combines results from different runs. If the browser rejects a line, copy the original output without a shell prompt, line breaks or edits. Leave skipped fields as printed. Your provider may charge for each call, even if a later request fails.

## What the measurements showed

### Offline tool comparison

Without tools, Muse Glimmer and Muse Spark tied after the fixed offset was removed. Their user baselines were 155 and 147 tokens respectively. Adding the same inert tool schema increased counts by 491 tokens for Muse Glimmer, 461 for Muse Spark, and 572 for Llama 4 Scout. Each increase held across both fixtures. An independent check reproduced the results. These were local, offline measurements. No live instances of those three models were tested.

### Separate local experiment

This experiment held the known tokenizer fixed for each checkpoint. The lab-only candidate set contained three deliberately distinct original wrappers plus the native template where available. Each checkpoint also ran with one unlisted wrapper as a negative control.

| Split | Checkpoint | Configured format |
| --- | --- | --- |
| Development | Pythia 410M | Plain |
| Development | Salamandra 2B Instruct | Native |
| Evaluation | Qwen2.5 1.5B Instruct | Native |
| Evaluation | Phi 1.5 | Bracket |

Eight local MLX launches each ran three full default collections, totaling 192 requests without tools or prefill. The lab comparison uniquely recovered all four configured families. All four negative controls had no compatible entry. Results were identical across the three repeats, which were not independent trials.

With the same counts, the public catalog matched only Qwen2.5 1.5B Instruct’s native format. It pointed to the Qwen2.5 7B Instruct reference because their measured counts fit the same pattern. This does not establish identical formatting or weights. The other seven configurations had insufficient coverage.

These results do not establish generalization beyond the tested configurations. Synthetic tests of variable overhead and constant prefixes were separate from the 192 requests.

See the [dated evaluation](../eval/results/2026-12-23-templates.md) and its count records.
