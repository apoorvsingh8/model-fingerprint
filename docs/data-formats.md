# Model Fingerprint data formats

This reference describes the JSON records and CSV exports used by Model Fingerprint. See [CLI usage](cli.md) for command documentation and [Custom references](custom-references.md) for guidance on working with local profiles.

## Format overview

| Format | Version identifier | Purpose |
| --- | --- | --- |
| CLI result | `version: 1` | Token counts for one probe set |
| Signal summary | `schema: "identify.signal-comparison.v1"` | Scores and votes for a comparison between A and B |
| Evidence bundle | `version: 1` | Evidence, summaries and an optional comparison |
| Evidence bundle with local rankings | `version: 2` | Evidence bundle extended with local profile rankings |
| Custom profile | `schema: "local-reference-v1"` | Reference deltas for local ranking |
| CSV export | Header row | Tabular evidence, template measurements and optional local rankings |

The format version and the reference version serve different purposes. The `version` or `schema` field identifies the record format. The `reference` field identifies the reference data used to interpret measurements.

## CLI results

The [CLI report validator](../src/identify/reports.py) accepts a JSON object with four required fields and two optional fields. It rejects unknown fields. The report reader accepts regular files up to 64 KiB.

| Field | Required | Type | Validation |
| --- | --- | --- | --- |
| `version` | Yes | Integer | Exactly `1` |
| `reference` | Yes | String | Must equal the active reference version |
| `set` | Yes | Integer | From `0` through `49` |
| `counts` | Yes | Array | Exactly 13 entries, including the baseline |
| `adaptive` | No | Boolean | Must be `true` when present |
| `templates` | No | Array | Exactly two template variants when present |

A count is an integer from `0` through `1000000000`, inclusive. Boolean values are invalid counts.

The following example uses `example-reference` as an illustrative reference version. An actual result must use the active reference version.

```json
{
  "version": 1,
  "reference": "example-reference",
  "set": 7,
  "counts": [10, 12, 15, 11, 18, 14, 13, 16, 12, 19, 17, 11, 14]
}
```

### Baseline and adaptive measurements

`counts[0]` is the baseline count. It must always contain a measured integer. The remaining 12 entries correspond to probe slots.

When `adaptive` is absent, every slot must contain an integer. When `adaptive` is `true`, an unmeasured probe slot may contain `null`. A measured count of `0` remains distinct from an unmeasured slot.

The [report validator](../src/identify/reports.py) also submits adaptive counts to the planner for trace validation against the reference and set. An array with the correct length and permitted value types can still fail that check.

Omit `adaptive` for a nonadaptive result. An explicit `false` is invalid.

### Template variants

The optional `templates` array contains exactly two objects. Each object must contain all six fields listed below and no others.

| Field | Permitted value |
| --- | --- |
| `user` | Count |
| `system` | Count |
| `multi` | Count |
| `repeat` | Count |
| `prefill` | Count or `null` |
| `tools` | Count or `null` |

The following fragment illustrates the two variants.

```json
{
  "templates": [
    {
      "user": 12,
      "system": 18,
      "multi": 27,
      "repeat": 21,
      "prefill": null,
      "tools": 42
    },
    {
      "user": 14,
      "system": 20,
      "multi": 29,
      "repeat": 23,
      "prefill": null,
      "tools": 44
    }
  ]
}
```

Omitting `templates` leaves template measurements out of the result. Within a variant, `prefill` and `tools` must remain present even when their values are `null`. Their nullability is independent of the `adaptive` flag.

The [template validator](../src/identify/reports.py) checks nullness across the two variants for `prefill` and `tools`. For each optional measurement, both variants must contain integers or both must contain `null`. The two fields can be enabled independently.

## Saved baseline

The [comparison panel](../site/compare-panel.mjs) stores a single validated CLI result when you select **Save A**. The storage key is `model-fingerprint.cli-panel.saved-baseline.v1`. Its value is the JSON serialization of A, with the same version and fields as a count result. It excludes B, the comparison and local profile rankings. **Load saved A** revalidates the size and contents against the active reference. A catalog change can make an older baseline unusable. Save a separate file before switching versions. **Delete saved A** removes the stored copy for the current browser origin.

## Signal profiles

Each [collector](../src/identify/signals.py) output uses schema `identify.signals.v1`. The [offline matcher](../src/identify/signal_match.py) requires exactly these fields in each file. Keep the files local. Hexadecimal encoding can be reversed.

| Field | Constraint |
| --- | --- |
| `schema` | Exact string `identify.signals.v1` |
| `requests` | Integer 76, counting logical requests |
| `length_stops` | Integer from 0 to 12 |
| `p` | 64 ordered rows, each containing one to five distinct token alternatives |
| `b` | 12 integers, each 0 or 1, in question order |

An alternative is a two-element array such as `["2061",-0.75]`. The token uses 2 to 8,192 lowercase hexadecimal characters in whole byte pairs. The natural log probability must decode to a finite, nonpositive floating-point number. For example, encode zero as `0.0`. Total probability in a row may exceed one by at most `1e-10` for rounding. Each of the three input files must be a regular file of at most 4 MiB. The summary is a separate, much smaller record.

## Signal summary

The [signal result parser](../site/signal-result.mjs) accepts a JSON string and passes it to the strict JSON reader with a limit of `16384`. The decoded object must contain exactly seven fields.

| Field | Type | Validation |
| --- | --- | --- |
| `schema` | String | Exactly `identify.signal-comparison.v1` |
| `used` | Integer | `0` or an integer from `32` through `64` |
| `probability` | Score pair or `null` | One score each for A and B |
| `behavior` | Score pair or `null` | Scores constrained to multiples of `1/12` |
| `combined` | Score pair or `null` | Elementwise arithmetic mean of the other two pairs |
| `nearest` | String or `null` | `A`, `B` or `null`, subject to the voting rules |
| `votes` | Integer | From `0` through `8`, subject to the scoring rules |

A score pair is an array of exactly two finite numbers in the inclusive range `[0, 1]`. Index `0` corresponds to A and index `1` to B.

### Scored results

When `used` is between `32` and `64`, all three score pairs are required. For each index `i`, the parser checks both of the following conditions.

- `behavior[i]` must be within `1e-12` of the nearest multiple of `1/12`.
- `combined[i]` must equal `(probability[i] + behavior[i]) / 2` exactly under JavaScript numeric arithmetic.

The [signal validator](../site/signal-result.mjs) applies the following decision rules in order.

| Condition | Required outcome |
| --- | --- |
| Combined scores are equal | `votes` must be `0` and `nearest` must be `null` |
| Combined scores differ and `votes` is below `6` | `nearest` must be `null` |
| Combined scores differ and `votes` is at least `6` | `nearest` must identify the lower combined score |

For example, this record selects A.

```json
{
  "schema": "identify.signal-comparison.v1",
  "used": 48,
  "probability": [0.25, 0.75],
  "behavior": [0.5, 0.75],
  "combined": [0.375, 0.75],
  "nearest": "A",
  "votes": 7
}
```

### Results with no observations

When `used` is `0`, the parser requires `votes` to be `0` and all four score and decision fields to be `null`.

```json
{
  "schema": "identify.signal-comparison.v1",
  "used": 0,
  "probability": null,
  "behavior": null,
  "combined": null,
  "nearest": null,
  "votes": 0
}
```

A `null` decision alone does not establish that observations are absent. A scored comparison can also have a tie or fewer than six votes. Check `used` to distinguish these cases.

## Evidence bundles

The [export implementation](../site/exports.mjs) serializes a baseline result and an optional current result into a JSON bundle. It passes each supplied result through `parseEvidence` with the active reference before generating summaries and comparisons.

The bundle uses `baseline` and `current` to distinguish two evidence records. Each record has its own baseline count at `counts[0]`.

### Version 1

Without local profiles, the exporter produces the following fields.

| Field | Contents |
| --- | --- |
| `version` | Integer `1` |
| `baseline` | Parsed baseline evidence |
| `current` | Parsed current evidence or `null` |
| `comparison` | Result of `compareEvidence` or `null` |
| `summaries.baseline` | Result of `summarize` for the baseline |
| `summaries.current` | Result of `summarize` for the current evidence or `null` |

When only baseline evidence is supplied, `current`, `comparison` and `summaries.current` are all explicitly `null`. The baseline summary is still generated.

The CSV exporter reads `group`, `exact`, `error`, `observed` and `stable` from each summary. It reads `status` from the comparison. The [browser comparison](../site/compare.mjs) also returns `changed_slots` (zero-based indices) and `changed_templates` (variant index and field pairs). Status is `no change`, `review recommended` or `insufficient evidence`. The summary leaves `group` null below nine exact matches.

### Version 2

Supplying at least one local profile changes the bundle version to `2` and adds a `local` object. The version 1 evidence, comparison and summary fields remain present.

| Field | Contents |
| --- | --- |
| `local.baseline` | Local ranking for the baseline set and counts |
| `local.current` | Local ranking for the current set and counts or `null` |

The [exporter](../site/exports.mjs) computes each ranking using the active reference, that side's set and counts, and the supplied profiles. It includes ranking results in the bundle. It does not add a separate collection of the supplied profile objects.

The CSV representation reads `name`, `source`, `observed`, `compared`, `exact`, `error` and `complete` from each ranking entry.

## Custom profiles

The [profile validator](../site/profiles.mjs) accepts an object with exactly eight own data fields. All eight fields are required, including provenance fields whose values may be `null`.

| Field | Type | Validation |
| --- | --- | --- |
| `schema` | String | Exactly `local-reference-v1` |
| `name` | String | Trimmed length from 1 through 80 |
| `reference` | String | Must equal the active reference version |
| `source` | String | `cli` or `tokenizer` |
| `repo` | String or `null` | Depends on `source` |
| `revision` | String or `null` | Depends on `source` |
| `sha256` | String or `null` | Depends on `source` |
| `values` | Array | Exactly 120 deltas |

The validator rejects names containing Unicode control characters, bidirectional control characters or surrogate code points. It trims the name before checking its JavaScript string length.

### Source and provenance

| Source | `repo` | `revision` | `sha256` |
| --- | --- | --- | --- |
| `cli` | `null` | `null` | `null` |
| `tokenizer` without repository metadata | `null` | `null` | 64 lowercase hexadecimal characters |
| `tokenizer` with repository metadata | Repository identifier | 40 lowercase hexadecimal characters | 64 lowercase hexadecimal characters |

For tokenizer profiles, `repo` and `revision` must either both be `null` or both contain valid strings.

A repository identifier has two components separated by `/` and a maximum total length of 193 characters. Each component begins with an ASCII letter, digit, underscore or hyphen. Subsequent characters may also include periods.

For example, the following fragment shows the required provenance fields for a CLI profile.

```json
{
  "source": "cli",
  "repo": null,
  "revision": null,
  "sha256": null
}
```

### Delta values

Each entry in `values` represents a delta. The [profile validator](../site/profiles.mjs) permits integers from `-1000000000` through `1000000000`, inclusive.

- A `cli` profile may contain `null` for missing deltas. At least one entry must be an integer.
- A `tokenizer` profile must contain 120 integers.
- A delta of `0` is an observed value. The validator normalizes negative zero to zero.

For example, `[3, null, -2, 0]` illustrates four possible entries in a CLI profile. A complete `values` array must contain exactly 120 entries.

The validator requires every array index to be an own data property and rejects additional array properties. It returns a frozen copy of the profile and its values. Validation failures produce `Invalid profile data.`

The [profile module](../site/profiles.mjs) declares a 64 KiB profile limit and a 32 MiB tokenizer limit. The profile parser checks the UTF-8 byte length before decoding JSON. The tokenizer loader checks the input byte array before copying it.

See [Custom references](custom-references.md) for the contributor workflow.

## CSV exports

The [CSV exporter](../site/exports.mjs) uses the same preparation step as the JSON bundle exporter. It writes a header followed by count rows, optional template rows and optional local ranking rows.

### Evidence columns

The first eight columns appear in this order.

| Column | Contents |
| --- | --- |
| `slot` | Zero-based count index from `0` through `12` |
| `template_variant` | One-based template variant number |
| `template_field` | Template field name |
| `baseline_count` | Baseline-side measurement |
| `current_count` | Current-side measurement |
| `match_status` | Comparison status |
| `baseline_set` | Baseline probe set |
| `current_set` | Current probe set |

Ten summary columns follow. The exporter writes the baseline group first and the current group second.

| Baseline column | Current column |
| --- | --- |
| `baseline_group` | `current_group` |
| `baseline_exact` | `current_exact` |
| `baseline_error` | `current_error` |
| `baseline_observed` | `current_observed` |
| `baseline_stable` | `current_stable` |

The exporter repeats comparison status, set identifiers and summary fields on every count and template row.

### Row types

| Row type | Identifying columns | Measurements |
| --- | --- | --- |
| Count | `slot` is populated | Counts at the corresponding array index |
| Template | `template_variant` and `template_field` are populated | Counts for the corresponding variant and field |
| Local ranking | `local_side` is populated | Ranking fields, with all evidence columns blank |

There are 13 count rows for a CLI result. Slot `0` contains the baseline measurement for each side.

For templates, the exporter uses the larger variant count across the two sides. It emits six rows per variant in the order `user`, `system`, `multi`, `repeat`, `prefill`, `tools`. If only one side supplies templates, the other side's template measurements are blank.

For example, these are the first five columns of three illustrative rows.

```csv
"slot","template_variant","template_field","baseline_count","current_count"
"0",,,"10","11"
"1",,,"12","14"
,"1","user","12","13"
```

### Local ranking columns

When profiles are supplied, the exporter appends eight columns in this order.

```text
local_side
local_name
local_source
local_observed
local_compared
local_exact
local_error
local_complete
```

Count and template rows leave these columns blank. Ranking rows leave all 18 evidence columns blank. The exporter writes baseline ranking rows before current ranking rows and labels each with `baseline` or `current` in `local_side`.

### Cell encoding and missing values

The [CSV cell encoder](../site/exports.mjs) applies the following rules.

- `null` and `undefined` become empty, unquoted cells.
- All other values are converted to text and enclosed in double quotes.
- Embedded double quotes are doubled.
- Strings with potentially formula-triggering prefixes receive a leading apostrophe. The check covers `=`, `+`, `-`, `@` and their fullwidth equivalents, including certain preceding whitespace and control characters. It also checks for leading tabs and line breaks.
- Rows use CRLF line endings, including the final row.

A numeric zero appears as `"0"`. An empty string appears as `""`. A missing value appears as an unquoted empty cell.

CSV uses the same blank representation for several conditions, including unmeasured adaptive slots, absent current evidence and fields that do not apply to a row type. Use the row identifiers and surrounding evidence to interpret blanks. Use the JSON bundle when a consumer needs to preserve the distinction between absent properties and explicit `null` values.
