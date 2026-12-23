# Compare tokenizers in the browser

The playground lets you compare how two tokenizers split the same text and assign token IDs. It runs locally in your browser without calling a model endpoint.

## Build the playground

Start from a clean checkout with Node.js 24, Python 3.11 or newer and the verified public tokenizer caches described in [Model families, tokenizer similarity and training lineage](../research/lineage.md).

Run the following command from the repository root.

```sh
WITH_PLAYGROUND=1 ./build.sh
```

Serve the generated `dist/` directory over HTTPS or a loopback address such as `http://localhost`. Open `explore.html` in your browser.

## Compare two tokenizers

1. Select two of the following tokenizers.
   - Muse Glimmer 1.5 30B
   - Phi-4
   - Qwen2.5 7B Instruct
2. Select **Show tokenizer details** to review the compressed download sizes and licenses for your selection.
3. Select **Load tokenizers** and wait for both to finish loading.
4. Enter up to 4,096 UTF-16 code units of text.
5. Select **Compare text** to inspect the token counts, token IDs and individual pieces side by side.

Once both tokenizers have loaded, you can continue comparing text offline while the tab remains open. Reloading the page or selecting another tokenizer may require a connection.

## Read the results

- **Input length** is measured in UTF-16 code units. Some characters, including many emoji, occupy two units.
- **Normalization** matters when comparing Unicode text. Qwen2.5 applies NFC normalization to ordinary text, so a decomposed character such as `e` followed by a combining acute accent can become `é` before tokenization.
- **Whitespace** appears as escapes so you can distinguish spaces, tabs and line breaks.
- **Partial UTF-8 sequences** appear as hexadecimal bytes when a token boundary falls inside a character. Adjacent pieces can together represent one character.
- **Added literals** are strings registered separately from the base vocabulary. A tokenizer can recognize an added literal as a single token. This does not establish whether a hosted service accepts that literal as a special token.

The playground compares the text you enter without adding chat framing. Counts exclude any message wrappers, role markers or other tokens that a chat template might insert.

## What matching IDs tell you

The pinned Muse Glimmer, Muse Spark and Llama 4 Scout tokenizers share all 200,000 base vocabulary entries at identical IDs. A base token therefore has the same ID across all three revisions. Even a long sequence of matching base IDs may leave all three candidates indistinguishable.

Their added tokens differ, so text containing added literals can reveal differences that ordinary text misses. Equal token counts alone are weaker evidence still, since different token sequences can have the same length.

The playground compares tokenizer behavior. It cannot identify model weights or establish training ancestry. See the [lineage study](../research/lineage.md) for the pinned comparisons and their limits.

Open [Models](model-comparison.md) in the same explorer to compare evidence across the full catalog. The three local encoders are a subset of that catalog.

## Verification and licenses

- [Playground evaluation results](../eval/results/2026-12-23-playground.md)
- [Third-party notices and licenses](../THIRD-PARTY-NOTICES.md)
