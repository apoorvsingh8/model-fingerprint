# Model families, tokenizer similarity and training lineage

## What do shared tokenizer IDs tell us about model ancestry?

Muse Glimmer, Muse Spark and Llama 4 Scout have the same 200,000 base vocabulary entries at the same IDs in the three revisions below. Their added tokens differ considerably. The shared base alone cannot tell us how the weights were trained.

| Pinned pair | Identical base IDs | Shared added token strings |
| --- | ---: | ---: |
| Glimmer and Spark | 200,000 | 15 |
| Glimmer and Scout | 200,000 | 9 |
| Spark and Scout | 200,000 | 9 |

The pinned Glimmer file has 2,048 distinct added strings, Spark has 1,818 and Scout has 1,135. Added strings may overlap the base vocabulary. These figures do not imply a server will accept special tokens. The [paired template study](../eval/results/2026-12-23-templates.md) explores a separate signal.

## Three distinct kinds of relationship

| Relationship | Evidence that supports it | Limits of the inference |
| --- | --- | --- |
| Model family | Publisher descriptions, release documentation and architecture configurations | A family name can span architectures, training runs and tokenizer revisions. Membership alone establishes no parent. |
| Tokenizer similarity | Pinned tokenizer artifacts, vocabulary and token-ID comparisons, encoding behavior and controlled probe counts | Shared tokenization can arise through reuse or independent implementation. Matching counts can conceal different token sequences. |
| Training lineage | Explicit, revision-pinned documentation identifying a source checkpoint and the operation performed on it, corroborated by configuration and release evidence | Architecture compatibility and tokenizer similarity alone cannot establish weight inheritance, direction of descent or training method. |

A family is a classification. Tokenizer similarity is a measurable relationship whose meaning depends on the comparison method. Training lineage is a historical claim with a direction and a mechanism. Keep these as separate fields in any subsequent analysis.

## Evidence from the pinned sources

We started with the Hugging Face repository inventory and checked 42 model cards and 42 configurations at the revisions in the [source manifest](../data/sources.json). The manifest also records the 15 available root LICENSE files. The links below open the exact card and configuration used for each row. A missing field appears as a dash.

* **Architecture** uses the root model_type. The configuration column shows populated text, vision and audio configuration blocks. Absence of a block leaves that capability unresolved. An endpoint may expose fewer inputs.
* **Positions** uses text_config.max_position_embeddings when present, otherwise max_position_embeddings, or seq_length for ChatGLM. These are configuration values, not measurements of usable context. Training length, positional scaling, attention windows and serving limits may differ.
* **License** is the card’s declared identifier. Consult upstream terms and [redistribution decisions](../THIRD-PARTY-NOTICES.md) before using the files. The tag alone does not grant permission.
* **Parent** reflects an explicit base_model declaration. Only one of the 17 declarations also provides a recognized relation in the structured fields. The Spark conversion declares quantization. Neither that conversion nor a similar tokenizer establishes a training relationship between Spark, Glimmer and Scout.

| Model card | Architecture | Configuration blocks | Positions | License | Declared parent |
| --- | --- | --- | ---: | --- | --- |
| [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/README.md) | [qwen4_moe](https://huggingface.co/Qwen/Qwen4-35B-A3B/blob/c93e56b88723044caa5fb44d752795e41f7a0cc8/config.json) | vision, text | 1,048,576 | apache-2.0 | — |
| [meta-models/Muse-Glimmer-1.5-30B](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B/blob/4bc2b4050e6e7ea0d989131dbe55d7eb5b1a72aa/README.md) | [muse_glimmer](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B/blob/4bc2b4050e6e7ea0d989131dbe55d7eb5b1a72aa/config.json) | vision, text | 1,048,576 | apache-2.0 | — |
| [Qwen/Qwen2.5-7B-Instruct](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/a09a35458c702b33eeacc393d103063234e8bc28/README.md) | [qwen2](https://huggingface.co/Qwen/Qwen2.5-7B-Instruct/blob/a09a35458c702b33eeacc393d103063234e8bc28/config.json) | — | 32,768 | apache-2.0 | Qwen/Qwen2.5-7B |
| [Qwen/Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B/blob/b968826d9c46dd6066d109eabc6255188de91218/README.md) | [qwen3](https://huggingface.co/Qwen/Qwen3-8B/blob/b968826d9c46dd6066d109eabc6255188de91218/config.json) | — | 40,960 | apache-2.0 | Qwen/Qwen3-8B-Base |
| [Qwen/Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B/blob/c202236235762e1c871ad0ccb60c8ee5ba337b9a/README.md) | [qwen3_5](https://huggingface.co/Qwen/Qwen3.5-9B/blob/c202236235762e1c871ad0ccb60c8ee5ba337b9a/config.json) | vision, text | 262,144 | apache-2.0 | Qwen/Qwen3.5-9B-Base |
| [Qwen/Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B/blob/345d467b117d1fd5eda9b879a5988de9ae5f47a7/README.md) | [qwen3_5_moe](https://huggingface.co/Qwen/Qwen3.6-35B-A3B/blob/345d467b117d1fd5eda9b879a5988de9ae5f47a7/config.json) | vision, text | 262,144 | apache-2.0 | — |
| [NousResearch/Llama-2-7b-hf](https://huggingface.co/NousResearch/Llama-2-7b-hf/blob/8efe6c9b93655b934e27bd9981e3ec13e55aee9d/README.md) | [llama](https://huggingface.co/NousResearch/Llama-2-7b-hf/blob/8efe6c9b93655b934e27bd9981e3ec13e55aee9d/config.json) | — | 4,096 | — | — |
| [unsloth/Meta-Llama-3.1-8B-Instruct](https://huggingface.co/unsloth/Meta-Llama-3.1-8B-Instruct/blob/a2856192dd7c25b842431f39c179a6c2c2f627d1/README.md) | [llama](https://huggingface.co/unsloth/Meta-Llama-3.1-8B-Instruct/blob/a2856192dd7c25b842431f39c179a6c2c2f627d1/config.json) | — | 131,072 | llama3.1 | meta-llama/Llama-3.1-8B-Instruct |
| [unsloth/Llama-3.2-3B-Instruct](https://huggingface.co/unsloth/Llama-3.2-3B-Instruct/blob/006f5dcd1393c3add266de40994ba96225e9689d/README.md) | [llama](https://huggingface.co/unsloth/Llama-3.2-3B-Instruct/blob/006f5dcd1393c3add266de40994ba96225e9689d/config.json) | — | 131,072 | llama3.2 | meta-llama/Llama-3.2-3B-Instruct |
| [unsloth/Llama-4-Scout-17B-16E-Instruct](https://huggingface.co/unsloth/Llama-4-Scout-17B-16E-Instruct/blob/afd8e498c87bda51c7ea8ec68ea2f7c066e6340b/README.md) | [llama4](https://huggingface.co/unsloth/Llama-4-Scout-17B-16E-Instruct/blob/afd8e498c87bda51c7ea8ec68ea2f7c066e6340b/config.json) | vision, text | 10,485,760 | other | meta-llama/Llama-4-Scout-17B-16E-Instruct |
| [mistralai/Mistral-7B-Instruct-v0.3](https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.3/blob/c170c708c41dac9275d15a8fff4eca08d52bab71/README.md) | [mistral](https://huggingface.co/mistralai/Mistral-7B-Instruct-v0.3/blob/c170c708c41dac9275d15a8fff4eca08d52bab71/config.json) | — | 32,768 | apache-2.0 | mistralai/Mistral-7B-v0.3 |
| [mistralai/Mistral-Nemo-Instruct-2407](https://huggingface.co/mistralai/Mistral-Nemo-Instruct-2407/blob/04d8a90549d23fc6bd7f642064003592df51e9b3/README.md) | [mistral](https://huggingface.co/mistralai/Mistral-Nemo-Instruct-2407/blob/04d8a90549d23fc6bd7f642064003592df51e9b3/config.json) | — | 131,072 | apache-2.0 | mistralai/Mistral-Nemo-Base-2407 |
| [mistralai/Mistral-Small-3.1-24B-Instruct-2503](https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503/blob/6422280d08bb8453a133c022ef110d6fdef41559/README.md) | [mistral3](https://huggingface.co/mistralai/Mistral-Small-3.1-24B-Instruct-2503/blob/6422280d08bb8453a133c022ef110d6fdef41559/config.json) | vision, text | 131,072 | apache-2.0 | mistralai/Mistral-Small-3.1-24B-Base-2503 |
| [mistralai/Mistral-Large-Instruct-2411](https://huggingface.co/mistralai/Mistral-Large-Instruct-2411/blob/d1490ce9ce24d80866a4d7269f1b67fc0c07829f/README.md) | [mistral](https://huggingface.co/mistralai/Mistral-Large-Instruct-2411/blob/d1490ce9ce24d80866a4d7269f1b67fc0c07829f/config.json) | — | 131,072 | other | — |
| [mistralai/Mixtral-8x7B-Instruct-v0.1](https://huggingface.co/mistralai/Mixtral-8x7B-Instruct-v0.1/blob/602298b38fe326f77cfaa480a57cd0494aaf3bfb/README.md) | [mixtral](https://huggingface.co/mistralai/Mixtral-8x7B-Instruct-v0.1/blob/602298b38fe326f77cfaa480a57cd0494aaf3bfb/config.json) | — | 32,768 | apache-2.0 | mistralai/Mixtral-8x7B-v0.1 |
| [unsloth/gemma-2-9b-it](https://huggingface.co/unsloth/gemma-2-9b-it/blob/fc7d4737cda11c3a19af2b722319e846670b4d89/README.md) | [gemma2](https://huggingface.co/unsloth/gemma-2-9b-it/blob/fc7d4737cda11c3a19af2b722319e846670b4d89/config.json) | — | 8,192 | gemma | — |
| [unsloth/gemma-3-4b-it](https://huggingface.co/unsloth/gemma-3-4b-it/blob/bf46152c47f5dd20b896357cb51abc4c03b8ee8c/README.md) | [gemma3](https://huggingface.co/unsloth/gemma-3-4b-it/blob/bf46152c47f5dd20b896357cb51abc4c03b8ee8c/config.json) | vision, text | 131,072 | gemma | google/gemma-3-4b-it |
| [unsloth/gemma-4-E4B-it](https://huggingface.co/unsloth/gemma-4-E4B-it/blob/4e22d7e59e078e63a14f351efdc5232ed366b621/README.md) | [gemma4](https://huggingface.co/unsloth/gemma-4-E4B-it/blob/4e22d7e59e078e63a14f351efdc5232ed366b621/config.json) | vision, audio, text | 131,072 | apache-2.0 | google/gemma-4-E4B-it |
| [microsoft/Phi-3-mini-4k-instruct](https://huggingface.co/microsoft/Phi-3-mini-4k-instruct/blob/f39ac1d28e925b323eae81227eaba4464caced4e/README.md) | [phi3](https://huggingface.co/microsoft/Phi-3-mini-4k-instruct/blob/f39ac1d28e925b323eae81227eaba4464caced4e/config.json) | — | 4,096 | mit | — |
| [microsoft/phi-4](https://huggingface.co/microsoft/phi-4/blob/2db69c1c3e91a05d2c64a3185acfbaf36f744e25/README.md) | [phi3](https://huggingface.co/microsoft/phi-4/blob/2db69c1c3e91a05d2c64a3185acfbaf36f744e25/config.json) | — | 16,384 | mit | — |
| [deepseek-ai/DeepSeek-V2](https://huggingface.co/deepseek-ai/DeepSeek-V2/blob/4461458f186c35188585855f28f77af5661ad489/README.md) | [deepseek_v2](https://huggingface.co/deepseek-ai/DeepSeek-V2/blob/4461458f186c35188585855f28f77af5661ad489/config.json) | — | 163,840 | other | — |
| [deepseek-ai/DeepSeek-V3](https://huggingface.co/deepseek-ai/DeepSeek-V3/blob/e815299b0bcbac849fa540c768ef21845365c9eb/README.md) | [deepseek_v3](https://huggingface.co/deepseek-ai/DeepSeek-V3/blob/e815299b0bcbac849fa540c768ef21845365c9eb/config.json) | — | 163,840 | — | — |
| [deepseek-ai/DeepSeek-R1](https://huggingface.co/deepseek-ai/DeepSeek-R1/blob/56d4cbbb4d29f4355bab4b9a39ccb717a14ad5ad/README.md) | [deepseek_v3](https://huggingface.co/deepseek-ai/DeepSeek-R1/blob/56d4cbbb4d29f4355bab4b9a39ccb717a14ad5ad/config.json) | — | 163,840 | mit | — |
| [deepseek-ai/DeepSeek-V4-Flash](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/blob/60d8d70770c6776ff598c94bb586a859a38244f1/README.md) | [deepseek_v4](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/blob/60d8d70770c6776ff598c94bb586a859a38244f1/config.json) | — | 1,048,576 | mit | — |
| [THUDM/glm-4-9b-chat](https://huggingface.co/THUDM/glm-4-9b-chat/blob/bd8234fe5e0c09c48637a92abb0c797cb5fa0e73/README.md) | [chatglm](https://huggingface.co/THUDM/glm-4-9b-chat/blob/bd8234fe5e0c09c48637a92abb0c797cb5fa0e73/config.json) | — | 131,072 | other | — |
| [zai-org/GLM-4.5](https://huggingface.co/zai-org/GLM-4.5/blob/cbb2c7cfb52fa128a9660cb1a7a78e017899e115/README.md) | [glm4_moe](https://huggingface.co/zai-org/GLM-4.5/blob/cbb2c7cfb52fa128a9660cb1a7a78e017899e115/config.json) | — | 131,072 | mit | — |
| [01-ai/Yi-1.5-9B-Chat](https://huggingface.co/01-ai/Yi-1.5-9B-Chat/blob/1a0fc698cf883c4f5c325f026ca79f0ebd9955a5/README.md) | [llama](https://huggingface.co/01-ai/Yi-1.5-9B-Chat/blob/1a0fc698cf883c4f5c325f026ca79f0ebd9955a5/config.json) | — | 4,096 | apache-2.0 | — |
| [allenai/OLMo-2-1124-7B](https://huggingface.co/allenai/OLMo-2-1124-7B/blob/7df9a82518afdecae4e8c026b27adccc8c1f0032/README.md) | [olmo2](https://huggingface.co/allenai/OLMo-2-1124-7B/blob/7df9a82518afdecae4e8c026b27adccc8c1f0032/config.json) | — | 4,096 | apache-2.0 | — |
| [ibm-granite/granite-3.3-8b-instruct](https://huggingface.co/ibm-granite/granite-3.3-8b-instruct/blob/51dd4bc2ade4059a6bd87649d68aa11e4fb2529b/README.md) | [granite](https://huggingface.co/ibm-granite/granite-3.3-8b-instruct/blob/51dd4bc2ade4059a6bd87649d68aa11e4fb2529b/config.json) | — | 131,072 | apache-2.0 | ibm-granite/granite-3.3-8b-base |
| [tiiuae/falcon-7b](https://huggingface.co/tiiuae/falcon-7b/blob/ec89142b67d748a1865ea4451372db8313ada0d8/README.md) | [falcon](https://huggingface.co/tiiuae/falcon-7b/blob/ec89142b67d748a1865ea4451372db8313ada0d8/config.json) | — | Unknown | apache-2.0 | — |
| [internlm/internlm2_5-7b-chat](https://huggingface.co/internlm/internlm2_5-7b-chat/blob/eb72b541689b0432dade0435feb339b89fdd39ff/README.md) | [internlm2](https://huggingface.co/internlm/internlm2_5-7b-chat/blob/eb72b541689b0432dade0435feb339b89fdd39ff/config.json) | — | 32,768 | other | — |
| [nvidia/Llama-3.1-Nemotron-70B-Instruct-HF](https://huggingface.co/nvidia/Llama-3.1-Nemotron-70B-Instruct-HF/blob/031d4042f36adc1a52cca51b331d25cbe3cf1022/README.md) | [llama](https://huggingface.co/nvidia/Llama-3.1-Nemotron-70B-Instruct-HF/blob/031d4042f36adc1a52cca51b331d25cbe3cf1022/config.json) | — | 131,072 | llama3.1 | meta-llama/Llama-3.1-70B-Instruct |
| [nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16/blob/bf77c3174f68ad409e1c2aa60daeb46e32d1c606/README.md) | [nemotron_h](https://huggingface.co/nvidia/NVIDIA-Nemotron-3-Nano-30B-A3B-BF16/blob/bf77c3174f68ad409e1c2aa60daeb46e32d1c606/config.json) | — | 262,144 | other | — |
| [moonshotai/Kimi-K2-Instruct](https://huggingface.co/moonshotai/Kimi-K2-Instruct/blob/fd1984e2b7a3350dbf7305fe73a4ede25c14de50/README.md) | [kimi_k2](https://huggingface.co/moonshotai/Kimi-K2-Instruct/blob/fd1984e2b7a3350dbf7305fe73a4ede25c14de50/config.json) | — | 131,072 | other | — |
| [MiniMaxAI/MiniMax-M2](https://huggingface.co/MiniMaxAI/MiniMax-M2/blob/2a6104622dd83ee7e424e7d218736021a56745bd/README.md) | [minimax_m2](https://huggingface.co/MiniMaxAI/MiniMax-M2/blob/2a6104622dd83ee7e424e7d218736021a56745bd/config.json) | — | 196,608 | other | — |
| [openai/gpt-oss-20b](https://huggingface.co/openai/gpt-oss-20b/blob/6cee5e81ee83917806bbde320786a8fb61efebee/README.md) | [gpt_oss](https://huggingface.co/openai/gpt-oss-20b/blob/6cee5e81ee83917806bbde320786a8fb61efebee/config.json) | — | 131,072 | apache-2.0 | — |
| [HuggingFaceTB/SmolLM2-1.7B-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct/blob/31b70e2e869a7173562077fd711b654946d38674/README.md) | [llama](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct/blob/31b70e2e869a7173562077fd711b654946d38674/config.json) | — | 8,192 | apache-2.0 | HuggingFaceTB/SmolLM2-1.7B |
| [bigcode/starcoder2-3b](https://huggingface.co/bigcode/starcoder2-3b/blob/733247c55e3f73af49ce8e9c7949bf14af205928/README.md) | [starcoder2](https://huggingface.co/bigcode/starcoder2-3b/blob/733247c55e3f73af49ce8e9c7949bf14af205928/config.json) | — | 16,384 | bigcode-openrail-m | — |
| [EleutherAI/pythia-1b](https://huggingface.co/EleutherAI/pythia-1b/blob/f73d7dcc545c8bd326d8559c8ef84ffe92fea6b2/README.md) | [gpt_neox](https://huggingface.co/EleutherAI/pythia-1b/blob/f73d7dcc545c8bd326d8559c8ef84ffe92fea6b2/config.json) | — | 2,048 | apache-2.0 | — |
| [mlx-community/c4ai-command-r-v01-4bit](https://huggingface.co/mlx-community/c4ai-command-r-v01-4bit/blob/ffa5be21a2cb3fbcd0f3cedc0a60ada8fae98c73/README.md) | [cohere](https://huggingface.co/mlx-community/c4ai-command-r-v01-4bit/blob/ffa5be21a2cb3fbcd0f3cedc0a60ada8fae98c73/config.json) | — | 8,192 | — | — |
| [mlx-community/c4ai-command-a-03-2025-4bit](https://huggingface.co/mlx-community/c4ai-command-a-03-2025-4bit/blob/a4c0a1f6fd2a921bdb5f3a77f855ee9f44850fb5/README.md) | [cohere2](https://huggingface.co/mlx-community/c4ai-command-a-03-2025-4bit/blob/a4c0a1f6fd2a921bdb5f3a77f855ee9f44850fb5/config.json) | — | 131,072 | cc-by-nc-4.0 | CohereForAI/c4ai-command-a-03-2025 |
| [mlx-community/Muse-Spark-Open-816B-A42B-oQ3e](https://huggingface.co/mlx-community/Muse-Spark-Open-816B-A42B-oQ3e/blob/b4ce3d89d009b5a76ee8466717f708b327e3de75/README.md) | [muse_spark](https://huggingface.co/mlx-community/Muse-Spark-Open-816B-A42B-oQ3e/blob/b4ce3d89d009b5a76ee8466717f708b327e3de75/config.json) | vision, audio, text | 1,048,576 | other | meta-models/Muse-Spark-Open-816B-A42B (quantized) |

## Reproduce the inventory

Run from the repository root using Python 3.11 or newer. The first command downloads public documentation with no credentials. The second checks hashes against the pinned manifest. The final command requires the already verified tokenizer cache described in the [reference build](INDEX.md).

```sh
python3 -m build.fetch_lineage
python3 -m build.catalog
python3 -m build.vocabulary
```

The [metadata catalog](../site/lineage.json) lists the exact source field for each configured length. The [overlap data](../site/vocabulary.json) contains 741 unordered pairs among 39 tokenizer JSON files. Three sources use other formats and have no overlap estimate. Each pair stores two zero-based source indices, the intersection and union sizes of literal base strings, the number of shared strings with equal IDs and the intersection size of added strings. Divide the intersection by the union for Jaccard similarity. Byte-level alphabets and whitespace conventions can make similar tokens look different. No normalization or decoding is applied to vocabulary keys.

We recomputed the pair totals independently with set operations. We also compared the card extractor with an independent YAML reader and checked each reported position count against its configuration. Confidence is high in these file-level observations for the recorded revisions. Missing fields, undocumented relationships and the effective behavior of hosted endpoints remain unresolved.

## Interpreting tokenizer evidence

The [comparison protocol](model-provenance-kit.md) should govern reproducible comparisons. Report the strongest observation actually supported by each comparison.

| Evidence | Defensible conclusion | Remaining uncertainty |
| --- | --- | --- |
| Matching hashes for corresponding pinned files | Those files are byte-identical. | Other files, runtime dependencies and preprocessing may differ. |
| Matching vocabulary and token-ID mappings | The compared mappings agree over the examined vocabulary. | Normalization, segmentation, added tokens and special-token handling may differ. |
| Matching token-ID sequences on controlled inputs | The tested encoding behavior agrees on those inputs under the recorded settings. | Untested inputs and other runtime settings may produce differences. |
| Matching token counts on probes | The observed count vectors agree on that probe set. | Different token sequences and tokenizer implementations can produce identical counts. |
| Different counts on probes | The measured pipelines behave differently on at least one tested input. | Formatting, templates, preprocessing and serving changes may explain the difference. |

A tokenizer group should be interpreted according to the evidence used to construct it. A group name supplies no evidence of ancestry. Even exact tokenizer artifact identity leaves the origin of the model weights unresolved.

## How to verify a parent claim

| Relationship | Evidence required before recording it |
| --- | --- |
| Continued pretraining | Documentation identifying the initialization checkpoint and subsequent pretraining stage. |
| Fine-tuning or post-training | Documentation identifying the starting checkpoint and the training operation. |
| Distillation | Documentation identifying the teacher and the student training process. Teacher influence does not by itself establish inherited weights. |
| Merge | Documentation identifying the contributing checkpoints and the merge operation. |
| Quantization or format conversion | Documentation identifying the source checkpoint and transformation. Record this as artifact derivation separately from training. |
| Tokenizer reuse | Explicit reuse documentation or a precisely scoped artifact comparison. Record tokenizer provenance separately from weight provenance. |

Inspect structured `base_model` declarations alongside the card narrative and upstream documentation. A declaration can identify a candidate relationship while leaving the exact revision or mechanism unresolved. Configuration compatibility can corroborate a claim or expose a discrepancy. It cannot independently prove that weights were inherited.

Where documentation names only a family, preserve the family-level claim and leave the checkpoint-level parent unknown. Where an upstream repository falls outside the inventory, cite it separately instead of substituting the closest listed repository.
