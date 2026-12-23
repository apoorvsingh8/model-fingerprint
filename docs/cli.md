# Identify CLI

Use `identify` to collect token counts from an authorized endpoint, rank tokenizer reference groups, and check for changes between runs. A match or a **no change** result does not establish that two endpoints use the same model.

## Install

You need Python 3.11 or later and `pipx`. From the root of the checked-out repository, run

```sh
pipx install .
```

The CLI uses only the Python standard library at runtime.

## Configure the endpoint

Use only endpoints you’re authorized to query. Set these environment variables in the shell where you’ll run `identify`.

```sh
export OPENAI_BASE_URL="https://api.example.com/v1"
export OPENAI_MODEL="your-model-name"
```

Replace the example values with your endpoint and model name. The base URL must end in `/v1` and use HTTPS. HTTP is allowed only for loopback addresses.

If the endpoint requires authentication, supply `OPENAI_API_KEY` through the environment. Use a secret manager or a hidden input prompt to populate it. Keep the key out of commands and files.

## Collect and compare two runs

Collect a baseline and inspect its report.

```sh
identify run --set 4 > a.json
identify report a.json
```

Later, repeat the collection with the same set and options, then compare the two results.

```sh
identify run --set 4 > b.json
identify compare a.json b.json
```

Here, `a.json` is the baseline and `b.json` is the current result. To collect a fresh result and compare it with the baseline in one step, run

```sh
identify drift a.json
```

`drift` reuses the baseline’s set and collection options. It writes a JSON wrapper containing the comparison and the fresh result under `current`. To reuse that result as a CLI or browser input, save the `current` object alone as a JSON file. The wrapper itself is not a result file.

## Choose collection options

`identify run` defaults to set `4`. Choose a set from `0` through `49` with `--set`. Use the same set and collection options for runs you plan to compare.

| Option | Count requests |
| --- | ---: |
| Full run (default) | 13, including the baseline count |
| `--adaptive` | 5–13, including the baseline count |
| `--templates` | 8 additional requests |
| `--prefill` with `--templates` | 2 more requests |
| `--tools` with `--templates` | 2 more requests |

Adaptive collection lets the planner decide which slots to measure. Template collection checks two chat-template variants. See [template details](chat-templates.md) for the individual measurements.

### Request limits

`run` and `drift` send count requests serially with `max_tokens` set to `1`. Requests are spaced at least 3.5 seconds apart. The timeout is 15 seconds per socket, so it does not cap the duration of the whole run.

The CLI never follows redirects. It retries only HTTP `429` and `503` responses, with at most three attempts total per request. If a `Retry-After` value is not a finite number of seconds between 0 and 8, the request fails without another attempt.

## Read a report

`identify report a.json` ranks tokenizer groups using the observed counts and the reference data. The baseline count is `counts[0]`. For each measured slot, the report subtracts that baseline from the raw count before comparing it with the reference.

Each entry in `ref.groups` has a `name` and a `values` array. The 12 indices in `ref.sets[set]` select the expected entries from each group’s `values` array in slot order. Unobserved slots contribute no evidence.

The report ranks groups by the following criteria, in order.

1. Most exact matches.
2. Smallest sum of absolute errors across measured slots.
3. Earliest appearance in `ref.groups`.

The report returns a group only if it has at least 9 exact matches. A group identifies a match to a tokenizer reference pattern. It cannot identify the model serving the endpoint.

## Interpret a comparison

`compare` and `drift` check raw counts, including the baseline count. This means a change can trigger review even if subtracting the baseline leaves the same pattern in both reports.

The comparison uses these rules in order.

1. **Insufficient evidence** if the sets or collection options differ.
2. **Review recommended** if any comparable raw count changes or the adaptive runs measured different slots. A change takes precedence even when template measurements are unstable or a report has fewer than 9 exact matches.
3. **Insufficient evidence** if either result has fewer than 9 exact tokenizer matches or a template variant’s `user` and `repeat` counts differ.
4. **No change** if the results agree, the measurements are stable, and both results have enough evidence.

An adaptive mask records which slots were measured. A difference in masks warrants review even when all slots measured in both runs agree.

### Exit codes

| Code | Meaning |
| ---: | --- |
| `0` | Success, or no change in a comparison |
| `1` | Failure |
| `2` | Review recommended |
| `3` | Insufficient evidence |

## Result file format

Each result file must be a single JSON object no larger than 64 KiB (65,536 bytes). Validation is strict. Extra fields are rejected at every level.

| Field | Required value |
| --- | --- |
| `version` | Integer `1` |
| `reference` | String equal to `ref.version` |
| `set` | Integer from `0` through `49` |
| `counts` | Array of exactly 13 entries, with the raw baseline count first and 12 raw counts in slot order |
| `adaptive` | Optional. When present, its only valid value is `true` |
| `templates` | Optional. An array of exactly two template variant objects |

Every measured count must be an integer from `0` through `1,000,000,000`, inclusive. In a full run, all 13 entries in `counts` must be integers. In an adaptive run, the baseline is still required. Unobserved slots must be `null`, and the planner verifies that the pattern of measured and unobserved slots is valid.

Each template variant object must contain exactly these six fields.

| Fields | Values |
| --- | --- |
| `user`, `system`, `multi`, `repeat` | Raw integer counts |
| `prefill`, `tools` | Raw integer counts when measured, otherwise `null` |

For each of `prefill` and `tools`, both variants must have the same availability. A field measured in one variant must also be measured in the other. Keep unmeasured fields present with `null` values. Never substitute zero or an estimated count for a missing measurement.

## Compare CLI results in the browser

Open **Compare CLI results** and load `a.json` as **A** (baseline) and `b.json` as **B** (current). Use the individual result files from `identify run` or the extracted `current` object from `identify drift`.

Saving the baseline is opt-in. Choose **Save A** to keep it in browser storage, **Load saved A** to restore it, or **Delete saved A** to remove it. Other pages served from the same origin can access the saved baseline in that browser profile. The origin consists of the scheme, host, and port.

For later reimport, export an individual result as a **Download A JSON** or **Download B JSON** file. Use **CSV** for spreadsheet analysis, a **bundle** to keep the comparison together, or **Print** for a readable copy. Bundles are not valid result inputs for the browser or CLI.

See the [paired replay results and limitations](../eval/results/2026-12-23-cli.md) for measured and synthetic comparisons.
