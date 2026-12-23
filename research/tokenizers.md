# Tokenizer reference comparisons

## Scope

These observations compare pinned Hugging Face references for models sharing ordinary probe counts. Equal counts can hide differences in token IDs, added tokens, special-token handling and postprocessing. The strongest candidates for further validation are **Qwen3.5 versus Qwen3.6** and **the three Llama 3 references**.

The [source manifest](../data/sources.json) pins the files. The [reference](../data/reference.json) groups 26 entries into 11 multi-model groups. The inventory below covers these entries only. License tags reflect the Hub metadata captured at download time. No tokenizer files are redistributed.

## Validation priorities

| Priority | References | Evidence and next check |
|---|---|---|
| 1 | Qwen3.5-9B ↔ Qwen3.6-35B-A3B | Both have 26 added tokens and matching prefixes for both components. Compare complete vocabularies, merge rules and encoded token IDs. |
| 1 | Llama 3.1 8B ↔ Llama 3.2 3B ↔ Llama 3.1 Nemotron 70B | All three have 256 added tokens and matching prefixes for both components. Validate all three pairs, including special-token mappings and chat templates. |
| 2 | Glimmer ↔ Spark | Two of three local marker deltas agree. The audio marker separates them, and both component fingerprints differ. Repeat with controlled wrapper variations. |
| 2 | Mistral 7B v0.3 ↔ Mistral Large 2411 | Both have 771 added tokens and the same postprocessor prefix. Compare the differing added-token definitions. |
| 2 | DeepSeek-V3 ↔ DeepSeek-R1 | Both have 818 added tokens and the same postprocessor prefix. Identify which added-token entries differ and probe them directly. |
| 3 | Mistral Nemo ↔ NVIDIA Nemotron 3 Nano | Both have 1,000 added tokens. Both component fingerprints differ. Check whether ordinary count agreement extends to token boundaries. |
| 3 | GLM-4-9B ↔ GLM-4.5 | The earlier reference lacks comparable component observations. Establish encoder coverage before assessing similarity. |

Priority reflects the value of resolving ambiguity in the supplied observations. It does not estimate the probability of shared tokenizer identity.

## Local marker evidence

For each marker, encode the exact wrapper with the marker between the guillemets and subtract the encoded length of `Repeat after me: «»`. Automatic special-token insertion is off. The column labels stand for the literal strings `<|start|>`, `<|audio|>` and `<|fim_prefix|>` respectively. These measurements describe local files only.

| Reference | `start` | `audio` | `fim_prefix` |
|---|---:|---:|---:|
| Glimmer | 1 | 4 | 5 |
| Spark | 1 | 1 | 5 |
| Scout | 4 | 4 | 1 |

- **Glimmer and Spark** agree on `start` and `fim_prefix`. The `audio` delta differs by three.
- **Glimmer and Scout** agree only on `audio`.
- **Spark and Scout** differ on all three markers.

For this trio, `start` and `audio` together distinguish all three observed profiles. The `fim_prefix` measurement provides an additional check for Scout.

A delta of one does not establish that the literal marker is a registered special token. Wrapper boundaries and encoder settings can affect the result. Repeat the measurements with the same baseline, then vary adjacent whitespace and compare token IDs and offsets where available.

## Pinned reference inventory

Each model name links to its Hugging Face model page. Commit prefixes identify the supplied observations. The two fingerprint columns contain 12-character SHA-256 prefixes for the sorted JSON representations of added tokens and the postprocessor, respectively.

`unknown` means the observation was unavailable through the encoder or supplied metadata. An unavailable count does not mean zero.

### Muse and Scout

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [Muse-Glimmer-1.5-30B](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B/tree/4bc2b4050e6e7ea0d989131dbe55d7eb5b1a72aa) | `4bc2b4050e6e` | `license:apache-2.0` | 2048 | `c2013e7b49ad` | `21b73b32921d` |
| [Muse-Spark-Open-816B-A42B-oQ3e](https://huggingface.co/mlx-community/Muse-Spark-Open-816B-A42B-oQ3e/tree/b4ce3d89d009b5a76ee8466717f708b327e3de75) | `b4ce3d89d009` | `license:other` | 1818 | `cabea3433548` | `c5744370ff11` |
| [Llama-4-Scout-17B-16E-Instruct](https://huggingface.co/unsloth/Llama-4-Scout-17B-16E-Instruct/tree/afd8e498c87bda51c7ea8ec68ea2f7c066e6340b) | `afd8e498c87b` | `license:other` | 1135 | `0993da8d34d2` | `0fec071b746e` |

All three added-token counts differ, as do both sets of component fingerprints. Glimmer and Spark merit the closest follow-up because their local marker profiles overlap most.

### Qwen

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/tree/a09a35458c702b33eeacc393d103063234e8bc28) | `a09a35458c70` | `license:apache-2.0` | 22 | `a95fd7921aef` | `b200775b6b58` |
| [Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B/tree/b968826d9c46dd6066d109eabc6255188de91218) | `b968826d9c46` | `license:apache-2.0` | 26 | `ba36e4a57940` | `b200775b6b58` |
| [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B/tree/c202236235762e1c871ad0ccb60c8ee5ba337b9a) | `c20223623576` | `license:apache-2.0` | 26 | `5c1302c4ee7e` | `b200775b6b58` |
| [Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B/tree/345d467b117d1fd5eda9b879a5988de9ae5f47a7) | `345d467b117d` | `license:apache-2.0` | 26 | `5c1302c4ee7e` | `b200775b6b58` |

All four share a postprocessor prefix. Qwen3.5 and Qwen3.6 also share the added-token fingerprint. Qwen3 provides a useful comparison because its added-token count agrees with both while its fingerprint differs. Qwen2.5 has four fewer added tokens.

### Llama 2 and Phi-3

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [Llama-2-7b-hf](https://huggingface.co/NousResearch/Llama-2-7b-hf/tree/8efe6c9b93655b934e27bd9981e3ec13e55aee9d) | `8efe6c9b9365` | `unknown` | 3 | `0d28e84a7eb2` | `c512bd3ada73` |
| [Phi-3-mini-4k-instruct](https://huggingface.co/microsoft/Phi-3-mini-4k-instruct/tree/f39ac1d28e925b323eae81227eaba4464caced4e) | `f39ac1d28e92` | `license:mit` | 14 | `864b978d49ba` | `46e25c178055` |

Both measured components differ. Compare ordinary text with special-token insertion disabled, then repeat with insertion enabled to isolate any postprocessing contribution.

### Llama 3

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [Meta-Llama-3.1-8B-Instruct](https://huggingface.co/unsloth/Meta-Llama-3.1-8B-Instruct/tree/a2856192dd7c25b842431f39c179a6c2c2f627d1) | `a2856192dd7c` | `license:llama3.1` | 256 | `e73821517cfc` | `7ea7883e0733` |
| [Llama-3.2-3B-Instruct](https://huggingface.co/unsloth/Llama-3.2-3B-Instruct/tree/006f5dcd1393c3add266de40994ba96225e9689d) | `006f5dcd1393` | `license:llama3.2` | 256 | `e73821517cfc` | `7ea7883e0733` |
| [Llama-3.1-Nemotron-70B-Instruct-HF](https://huggingface.co/nvidia/Llama-3.1-Nemotron-70B-Instruct-HF/tree/031d4042f36adc1a52cca51b331d25cbe3cf1022) | `031d4042f36a` | `license:llama3.1` | 256 | `e73821517cfc` | `7ea7883e0733` |

This is the largest group with matching observations across all three tokenizer fields. Compare the complete tokenizer configurations pairwise. Evaluate chat formatting separately because these component fingerprints do not establish template equivalence.

### Mistral and Nemotron 3 Nano

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [Mistral-7B-Instruct-v0.3](https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.3/tree/c170c708c41dac9275d15a8fff4eca08d52bab71) | `c170c708c41d` | `license:apache-2.0` | 771 | `d91cf9f5f568` | `c512bd3ada73` |
| [Mistral-Large-Instruct-2411](https://huggingface.co/mistralai/Mistral-Large-Instruct-2411/tree/d1490ce9ce24d80866a4d7269f1b67fc0c07829f) | `d1490ce9ce24` | `license:other` | 771 | `d5172b7078d9` | `c512bd3ada73` |
| [Mixtral-8x7B-Instruct-v0.1](https://huggingface.co/mistralai/Mixtral-8x7B-Instruct-v0.1/tree/602298b38fe326f77cfaa480a57cd0494aaf3bfb) | `602298b38fe3` | `license:apache-2.0` | 3 | `d95e551b88e7` | `c512bd3ada73` |
| [Mistral-Nemo-Instruct-2407](https://huggingface.co/mistralai/Mistral-Nemo-Instruct-2407/tree/04d8a90549d23fc6bd7f642064003592df51e9b3) | `04d8a90549d2` | `license:apache-2.0` | 1000 | `a30edbba3df6` | `6aa1e86c21aa` |
| [NVIDIA-Nemotron-3-Nano-30B-A3B-BF16](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16/tree/bf77c3174f68ad409e1c2aa60daeb46e32d1c606) | `bf77c3174f68` | `license:other` | 1000 | `a3b0c3daf9dc` | `c5744370ff11` |

The first three share a postprocessor prefix with Llama 2. The two 771-token references are the closest pair within this section. Mixtral also merits comparison with Llama 2 because their added-token counts agree. Nemo and Nemotron 3 Nano share an added-token count but differ on both fingerprints.

### Phi-4 and OLMo 2

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [phi-4](https://huggingface.co/microsoft/phi-4/tree/2db69c1c3e91a05d2c64a3185acfbaf36f744e25) | `2db69c1c3e91` | `license:mit` | 96 | `8e2a0cde15b6` | `74234e98afe7` |
| [OLMo-2-1124-7B](https://huggingface.co/allenai/OLMo-2-1124-7B/tree/7df9a82518afdecae4e8c026b27adccc8c1f0032) | `7df9a82518af` | `license:apache-2.0` | 22 | `85f0577db7b7` | `74234e98afe7` |

Only the postprocessor prefix agrees. Inspect the serialized postprocessor value before assigning significance to this match. Compare added-token behavior separately.

### DeepSeek

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [DeepSeek-V3](https://huggingface.co/deepseek-ai/DeepSeek-V3/tree/e815299b0bcbac849fa540c768ef21845365c9eb) | `e815299b0bcb` | `unknown` | 818 | `6de6e909d12a` | `c5744370ff11` |
| [DeepSeek-R1](https://huggingface.co/deepseek-ai/DeepSeek-R1/tree/56d4cbbb4d29f4355bab4b9a39ccb717a14ad5ad) | `56d4cbbb4d29` | `license:mit` | 818 | `bd656887511a` | `c5744370ff11` |
| [DeepSeek-V4-Flash](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/tree/60d8d70770c6776ff598c94bb586a859a38244f1) | `60d8d70770c6` | `license:mit` | 1283 | `d9fadc302188` | `c5744370ff11` |

V3 and R1 are the closest pair. V4-Flash has 465 more added tokens. All three share a postprocessor prefix that also appears for Spark and Nemotron 3 Nano, limiting its usefulness as a standalone discriminator.

### GLM

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [glm-4-9b-chat](https://huggingface.co/THUDM/glm-4-9b-chat/tree/bd8234fe5e0c09c48637a92abb0c797cb5fa0e73) | `bd8234fe5e0c` | `license:other` | unknown | `unknown` | `unknown` |
| [GLM-4.5](https://huggingface.co/zai-org/GLM-4.5/tree/cbb2c7cfb52fa128a9660cb1a7a78e017899e115) | `cbb2c7cfb52f` | `license:mit` | 36 | `112940255d8b` | `af93e0670c46` |

The supplied encoder observations cannot establish component agreement or disagreement for this pair. Determine which tokenizer representation the earlier reference exposes and whether comparable fields can be extracted.

### Command

| Model | Commit | License tag | Added | Added SHA-256 | Postprocessor SHA-256 |
|---|---|---|---:|---|---|
| [c4ai-command-r-v01-4bit](https://huggingface.co/mlx-community/c4ai-command-r-v01-4bit/tree/ffa5be21a2cb3fbcd0f3cedc0a60ada8fae98c73) | `ffa5be21a2cb` | `unknown` | 37 | `c32f9b1cb247` | `42525e38ac32` |
| [c4ai-command-a-03-2025-4bit](https://huggingface.co/mlx-community/c4ai-command-a-03-2025-4bit/tree/a4c0a1f6fd2a921bdb5f3a77f855ee9f44850fb5) | `a4c0a1f6fd2a` | `license:cc-by-nc-4.0` | 41 | `c5de1a600a24` | `42525e38ac32` |

The postprocessor prefixes agree. Command A has four more added tokens. Compare the complete entry sets to determine whether existing entries also changed.

## Recommended validation procedure

1. **Verify provenance.** Resolve each selected commit prefix to its full revision. Verify cited file hashes before using local artifacts. Record the tokenizer implementation, version and encoder settings.
2. **Compare complete components.** Reproduce the supplied serialization consistently and compare full SHA-256 digests. Inspect differing JSON entries for token content, IDs, normalization, whitespace handling and special-token flags.
3. **Check the base tokenizer.** Compare vocabulary mappings, merge rules or equivalent model data, normalizers, pre-tokenizers and decoders.
4. **Test observable differences.** Run identical offline probes covering ordinary text, whitespace boundaries, Unicode, punctuation and literal markers. Record counts, token IDs, decoded text and offsets where supported.
5. **Separate formatting effects.** Repeat with special-token insertion enabled and disabled. Compare rendered chat templates independently of raw text encoding.
6. **Document remaining ambiguity.** Report the exact components and probes that agree, the first reproducible difference and any fields the encoder cannot expose.

## Limits and licensing

- Matching truncated fingerprints support further comparison. They do not establish complete component equality or tokenizer identity.
- Different fingerprints establish a difference in the supplied serialized representations. The behavioral significance requires inspection.
- Agreement is limited to the ordinary probes measured. An endpoint may escape or reject literal markers, or apply a different tokenizer.
- The observations apply to the listed repository revisions. Equivalence with upstream repositories, other conversions or later revisions remains unknown.
- License tags are metadata. They do not guarantee redistribution rights. Review the applicable license texts, upstream terms and artifact-specific conditions before redistribution.
- No live inference behavior, deployed model identity or serving configuration can be inferred from these observations.

## Reproduce the file checks

After rebuilding the [pinned reference](INDEX.md), run `.venv/bin/python tests/check_inventory.py` from the repository root. The verifier checks 26 table entries and the JSON components of 25 tokenizers. GLM-4-9B uses a separate encoder file, so its JSON component columns remain unknown. The verifier reproduced a six-token wrapper baseline for each of the three marker examples. These observations measure the downloaded reference files, without querying a model endpoint.
