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
