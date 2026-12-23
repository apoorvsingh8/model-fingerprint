# Custom references

Import a local reference to compare its token-count deltas with an IDENTIFY v1 or v2 line or the files in **Compare CLI results**. You can import before or after matching. Scores appear separately under **Custom references**. They never affect adaptive probe selection, the built-in verdict, or drift status.

Names and source metadata are unverified. Even an exact match across all probes proves neither model identity nor file provenance.

## Import and manage references

1. Open **Custom references**.
2. Under **Import type**, choose the option for a saved profile, a single CLI result, or a `tokenizer.json` file.
3. Enter a **Display name** unless you selected a saved profile. Use **Local JSON file** to select the file. For a tokenizer downloaded from the Hub, also enter **Repository ID** and **Pinned revision** as described below.
4. Select **Import**. Wait for the import to finish before starting another. Each import times out after 60 seconds.
5. Review the separate **Custom references** results. If you imported before matching, paste the result line and select **Identify tokenizer** or compare CLI results to see scores.

You can keep up to 16 profiles at once. Importing a profile with the same name replaces the existing profile.

- **Export JSON** saves an individual profile for later import.
- **Remove** deletes one profile from the page.
- **Clear all** removes every custom profile from the page.

**Reloading the page loses all custom profiles.** Export any profiles you want to reuse before reloading. Saving a baseline is opt-in and excludes custom profiles.

### File requirements

All files must be strictly valid UTF-8 JSON. Invalid byte sequences are rejected.

| Input | Maximum file size | Requirements |
| --- | ---: | --- |
| Saved profile | 64 KiB | `local-reference-v1` for the loaded reference version |
| CLI result | 64 KiB | One individual [CLI](cli.md) result, not a comparison bundle |
| `tokenizer.json` | 32 MiB | A supported byte-level BPE configuration |

### Use a tokenizer from the Hub

1. Open the repository at the exact commit you want to compare.
2. Manually download `tokenizer.json` from that commit.
3. In **Custom references**, choose **User-fetched Hub tokenizer.json**, enter a **Display name** under **Import type** and select the downloaded file under **Local JSON file**.
4. Enter **Repository ID** in `owner/name` form and **Pinned revision** as the full 40-character lowercase hexadecimal commit ID.
5. Select **Import**.

The importer reads the local file. It does not fetch files from the Hub or use a proxy. The repository and revision record what you entered. They do not establish where the file came from.

Open **Custom references** while online. The worker requires the same-origin static JavaScript modules and reference data to finish loading. Once they have loaded, you can disconnect and continue locally.

### Tokenizer compatibility

The importer supports only a narrow set of byte-level BPE configurations. Of 39 `tokenizer.json` files checked, 8 were accepted and reproduced all 960 probe deltas across those files. The other 31 files were unsupported. Three additional catalog entries had no `tokenizer.json` to check.

The accepted files in the [pinned catalog](../data/sources.json) were Qwen2.5-7B-Instruct, Qwen3-8B, Phi-4, OLMo-2-1124-7B, gpt-oss-20b, Muse-Glimmer-1.5-30B, the MLX Muse-Spark-Open-816B-A42B-oQ3e snapshot and the Unsloth Llama-4-Scout-17B-16E-Instruct snapshot. Reproducing the tested deltas cannot establish which models are distinguishable. Different revisions can use different file layouts.

If your configuration is unsupported, use the [CLI](cli.md) to produce an individual result and import that JSON file.

## Read the scores

Each score compares a profile with one result. For CLI results A/B, read each side independently. A probe contributes to exact matches and absolute error only when both the result and the profile have a measured delta for it.

| Field | Meaning |
| --- | --- |
| `observed` | Number of probes measured in the result |
| `compared` | Number of measured probes shared by the result and profile |
| `exact` | Number of shared probes with equal deltas |
| `error` | Sum of absolute differences across shared probes |
| `complete` | Whether the profile covers every probe observed in the result |

Completeness is relative to the result. A profile can be complete for a result that measured only a few of the 12 probes in its set.

For example, suppose a result has deltas `[3, -1, 4, 2]` on its only four observed probes. A profile has `[3, null, 1, 2]` at those positions. The score has `observed = 4`, `compared = 3`, `exact = 2`, and `error = 3` because the absolute differences are `0 + 3 + 0`. The profile is incomplete. The missing second delta contributes nothing to either score.

When there is no overlap, the page shows dashes for exact matches and error. The exported zeros are empty sums. They do not indicate agreement.

Results sort by complete profiles first, then greater overlap, more exact matches, lower absolute error, and finally name.

## Exports

Individual CLI JSON exports are unchanged. CSV, print, and comparison bundles include unverified custom names and scores when profiles are present. CSV output escapes spreadsheet formula prefixes.

Without custom profiles, the comparison bundle remains version 1 and is unchanged. With profiles, version 2 adds a `local` object with this shape, shown in type notation.

```ts
type Score = {
  name: string
  source: 'tokenizer' | 'cli'
  observed: number
  compared: number
  exact: number
  error: number
  complete: boolean
}

type Local = {
  baseline: Score[]
  current: Score[] | null
}
```

`local.current` is `null` when there is no current result. The bundle contains scores. Use **Export JSON** on an individual profile to save its deltas for reimport.

## Profile format and validation

The existing JavaScript ES modules use the following reference and profile shapes. The array dimensions below specify required lengths.

```text
ref = {
  version: string,
  prefix: string,
  suffix: string,
  probes: string[120],
  sets: number[50][12],
  groups: [{name, models, values}]
}

profile = {
  schema: 'local-reference-v1',
  name: string,
  reference: ref.version,
  source: 'tokenizer' | 'cli',
  repo: string | null,
  revision: string | null,
  sha256: string | null,
  values: (integer | null)[120]
}
```

`reference` must equal the loaded `ref.version`. Each `values[i]` is the **baseline-subtracted token-count delta** for `ref.probes[i]`, never a raw token count. A measured delta must be an integer from −1,000,000,000 through 1,000,000,000 inclusive. Profiles contain no probe or input text.

Trim names before checking their length. A trimmed name must contain 1–80 UTF-16 code units. Reject control characters, bidirectional controls, and ill-formed strings.

| Field | `tokenizer` profile | `cli` profile |
| --- | --- | --- |
| `values` | All 120 deltas required | At least one measured delta required. Preserve `null` for every unmeasured probe. Never substitute zero. |
| `repo`, `revision` | Both `null`, or an `owner/name` repository ID paired with exactly 40 lowercase hexadecimal characters | Both `null` |
| `sha256` | SHA-256 of the original file bytes, encoded as exactly 64 lowercase hexadecimal characters | `null` |

A measured zero means the count did not change from baseline. A `null` means the probe was not measured. Preserving that distinction keeps overlap and completeness accurate.

## Maintenance and trust boundaries

Keep import, validation, ranking, and export logic in the existing JavaScript ES modules. Treat every file and all metadata as unverified input. Keep file processing independent of the DOM and storage. Never interpret imported strings as HTML, use `eval`, execute uploaded regular expressions, or run model repository code. Import processing must require no credentials, network requests, or external actions. Return generic, safe errors without echoing file contents.

| Source | Area |
| --- | --- |
| [custom.mjs](../site/custom.mjs) | Session registry and import flow |
| [profiles.mjs](../site/profiles.mjs) | Profile construction and validation |
| [local-rank.mjs](../site/local-rank.mjs) | Overlap, scoring, and ordering |
| [exports.mjs](../site/exports.mjs) | Export formats and CSV escaping |
