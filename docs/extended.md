## Extended tokenizer references

From the repository root, after downloading the pinned files into the build cache, run this command with tokenizers 0.22.2 installed.

```bash
python3 build/extended.py --output extended.json
```

The builder reads trusted local manifests and tokenizer JSON files. It checks each asset against its SHA-256 pin before decoding. A changed file stops the build. A missing file, unavailable runtime or failed measurement leaves the affected pair unresolved. Check every encoder status before using the output. Use a new output path because the command replaces its destination.

For each reference group containing multiple repositories, the builder compares added-token definitions by literal and properties, ignoring token IDs. The special-token and postprocessor hashes describe artifacts. They do not establish that input counts differ.

Each test inserts a marker into two carriers, a quoted phrase and a pair of newlines. For each carrier, subtract the count without the marker. Automatic special-token insertion, padding and truncation are disabled. A marker witnesses a pair only when its definition differs and both carrier deltas differ between the two references.

The builder chooses the smallest set covering all witnessed pairs within each group. It uses exact dynamic programming over pair masks with sorted hash order to settle ties. Cost can grow exponentially with the number of pairs. Use this for small groups only.

Member indices are zero-based in sorted repository order. Repository hashes use the SHA-256 of the ASCII JSON string, including quotation marks. Marker hashes use raw UTF-8. To resolve a marker locally, hash the content of each added-token entry from the pinned group. The report omits the literals. Each member's selected_deltas follows selected_marker_hashes order, with two signed integers per marker. Null means unavailable. An empty list means no marker was selected for that available member.

Equal counts on this panel leave candidates tied. A missing panel gives no evidence. Different local counts do not establish the deployed tokenizer, wrapper settings or model weights. These are offline measurements with no accuracy estimate.

### Matched controls

To select markers that also distinguish a literal from a spaced control, run the following from the repository root.

```bash
python3 -m build.controlled --output controlled.json
```

The control inserts one ASCII space after the first Unicode code point. Each pair retains its original separation requirement. For each member, the builder adds a directional requirement whenever a separating marker also differs from its spaced control on both carriers for that member. The minimum set covers all attainable requirements. This can take more markers than the original panel. The two lists in `directional_witness_hashes` follow the pair's member order. An empty list means that direction lacks a witness. The member's `selected_control_deltas` follows the same ordering as its marker deltas.

The offline `classify(group, observations)` function in `site/extended.mjs` expects observations in selected hash order. Each entry contains `hash` and `carriers`. Each of the two carriers has two repeated samples containing `base`, `control` and `probe` prompt counts. Use null for missing counts and the string `rejected` only for explicit content rejection of the probe.

- **Rejected** requires repeated rejection with valid stable controls on both carriers.
- **Neutralized** means the probe and control counts agree on both carriers. Counts alone cannot establish whether text was escaped.
- **Observable** requires stable counts, a difference from the control on both carriers, and an exact match to an available reference's two deltas.
- **Inconclusive** covers missing, unstable, mixed and unrecognized observations.

Only observable rows narrow candidates. Conflicting rows can yield no match. An unavailable encoder prevents a unique decision. Both unique and ambiguous decisions require observable evidence and all encoders available. Each excluded alternative needs one marker that disagrees on both carriers. Two markers that each disagree on only one carrier do not satisfy this rule. Even a single remaining candidate can therefore be inconclusive. It identifies a compatible reference within this group only. These controls do not establish which model weights a service uses.

### Check a local fixture

Use a local server you control with an OpenAI-compatible API. This workflow requires Node.js 24, Python 3 on macOS or Linux and the pinned tokenizer cache. Run it from the repository root after building the controlled report. The report and cache must be trusted local inputs. The resolver rejects symlink paths and parent traversal.

```bash
node build/fixture.mjs controlled.json list
```

Choose a zero-based group index with a nonzero marker count. For example, the following uses group zero. Replace the port and model with the values for your own local fixture. Both generated scripts use plain HTTP on numeric loopback addresses only. They do not send credentials or follow redirects.

```bash
GROUP=0
export LOCAL_HOST="$(python3 -c 'import ipaddress; print(ipaddress.IPv4Address(2130706433))')"
export LOCAL_PORT=8080
export LOCAL_MODEL=fixture
node build/fixture.mjs controlled.json generate "$GROUP" chat > chat.py
node build/fixture.mjs controlled.json generate "$GROUP" raw > raw.py
```

Use new file names to avoid overwriting existing scripts. Review each generated script before running it. The resolver reads and verifies the pinned tokenizer files, then passes the ordered literals directly to the script. Keep that pipe intact to avoid printing or saving the literals.

```bash
set -eo pipefail
for route in chat raw; do
  python3 -m build.resolve_markers --report controlled.json --group "$GROUP" --sources data/sources.json --cache build/cache |
    python3 "$route.py" |
    node build/fixture.mjs controlled.json score "$GROUP"
done
```

Each route sends 12 serial requests per marker. Two carriers, two repeats and three inputs per repeat give 24 requests per marker across both routes. Each request allows one generated token. Chat uses a single user message. Raw completions use the prompt directly. A rate limit, unexpected HTTP error, timeout or malformed response stops the script without retrying. Check the local server and route support before rerunning. Only explicit input errors coded `content_filter` or `content_policy_violation` count as rejections. A missing usage count or filtered output supplies no measurement.

A usable response contains exactly one choice with a finish reason of `stop` or `length`. Chat requires an assistant message with string content. Raw completions require a text string. A usage count alone is insufficient. Duplicate JSON keys or ambiguous error responses abort the run.

Read the reports separately. The first covers chat and the second covers raw completions. A difference between routes can reflect template processing. Treat the decision as authoritative. The candidate list includes exact matches and unavailable references. Even a single listed candidate is insufficient when the decision is inconclusive. A tie, conflict or inconclusive result does not identify a model. A unique result only applies to this reference group under the tested conditions.
