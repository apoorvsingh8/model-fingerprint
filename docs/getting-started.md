# Five-minute quickstart

Use Model Fingerprint to compare token counts from an authorized endpoint with stored tokenizer patterns. Choose the browser or CLI to collect a real measurement, or try the [offline replay](#offline-replay) without making API calls.

A full measurement sends 13 requests, including one baseline request. Your provider may charge for them. Only query endpoints you have permission to use.

## Generate a script in the browser

1. Open the [app](https://ai.apoorvsingh.com/identify/) and select **Generate probe set**. Choose Bash or Python for a full comparison.
2. Review the generated script. Set `BASE_URL` to your endpoint’s HTTPS API base URL ending in `/v1` and `MODEL` to a model identifier your endpoint accepts.
3. Run the script locally. Leave `API_KEY` unset to enter your key at the hidden prompt.
4. Copy the entire output line beginning with `IDENTIFY v1` and paste it into the app. Keep the fields in their original order. Select **Identify tokenizer**.

The script sends requests to your endpoint. The browser scores the counts you paste back. Keep your API key out of the browser input and shared logs.

## Collect a measurement with the CLI

With Python 3.11 or later and `pipx` installed, run this command from the repository root.

```sh
pipx install .
```

In the same shell, set `OPENAI_BASE_URL` to your authorized HTTPS API base URL ending in `/v1` and `OPENAI_MODEL` to the model identifier. If authentication is required, use a secret manager or hidden prompt to set `OPENAI_API_KEY` in the environment.

Collect set 4 and inspect the saved result.

```sh
identify run --set 4 > measurement.json
identify report measurement.json
```

`identify run` contacts the endpoint. `identify report` scores the saved counts locally. See the [CLI guide](cli.md) for collection options and instructions for comparing runs.

## Offline replay

This example combines a synthetic baseline of 20 with the stored probe deltas for set 4 in [reference version `4aeade0033`](../data/reference.json). It illustrates scoring without live inference.

**Browser** — Paste this single line into the app’s results input.

```text
IDENTIFY v1 set=4aeade0033-4 base=20 p01=26 p02=30 p03=30 p04=33 p05=27 p06=27 p07=28 p08=27 p09=27 p10=23 p11=23 p12=24
```

**CLI** — The exact `identify run --set 4` output for these fixture counts is shown below. Save it as `replay.json` and run `identify report replay.json` to score it offline.

```json
{"version":1,"reference":"4aeade0033","set":4,"counts":[20,26,30,30,33,27,27,28,27,27,23,23,24]}
```

### Expected result

The [browser matcher](../site/matcher.mjs) ranks **Meta Muse Glimmer / Spark · Llama 4** first with a **Strong match**.

| Reference group | Exact probe matches | Total error |
| --- | ---: | ---: |
| Meta Muse Glimmer / Spark · Llama 4 | 12 of 12 | 0 |
| Qwen4 | 6 of 12 | 8 |

The matcher compares each probe count with the baseline subtracted. For example, `p01` gives `26 − 20 = 6`. Qwen4 expects the following deltas in probe order.

```text
[7,10,7,13,8,8,8,7,7,4,3,5]
```

A strong match means the counts closely resemble a stored pattern. Models can share a tokenizer, and endpoint behavior can affect counts. The [loopback test](../tests/test_docs_example.py) reproduces the CLI output without a model. This checks the software. Identification accuracy requires a separate evaluation. See [Tokenizer signals](signals/tokenizer.md) for how to interpret a real measurement.
