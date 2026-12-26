# The model

The package does not hold a model. You download one from Hugging Face, and it stays on your machine.

## The model the lessons were built on

**Qwen/Qwen3.5-0.8B**: https://huggingface.co/Qwen/Qwen3.5-0.8B

- About 0.8 billion parameters, 24 blocks, about 2 GB on disk in full precision.
- Open to download without an account or a token when this release was made (December 25, 2026), and published
  under the Apache-2.0 license. Check its page for the current terms. Hugging Face may print a notice about
  unauthenticated requests during the download; it still completes.
- The exact files this release was tested with are revision `2fc06364715b967f1860aea9cf38778875588b17`.

## Three ways to get it

**1. One command, before or after the site is up**

```bash
python tools/fetch_model.py
```

It puts the model in `$ART_DATA_DIR/models/Qwen3.5-0.8B` (`./art-data/models/...` unless you set the folder).

**2. On the site**

Sign in, open `/app`, choose **Models**, and under **Download from Hugging Face** enter `Qwen/Qwen3.5-0.8B`.
The download runs on the server. The model shows as ready when it has finished.

**3. By hand**

Put the model's Hugging Face folder (`config.json`, the tokenizer files and the `.safetensors` weights) in
`$ART_DATA_DIR/models/<a name you choose>/`, or upload it on the Models page.

## Another model

The trainer loads any Hugging Face causal language model that has its original full-precision `.safetensors`
weights and a chat template. It edits one matrix in each block, the output matrix of the block's MLP
(`docs/METHOD.md`, section 1). Things to know:

- A GGUF file can't be taught: it is already squeezed down. Teach the original weights; the site can make a GGUF
  of the taught model afterwards when llama.cpp's converter is installed (`ART_LLAMACPP_DIR`).
- The chapters that come with the trainer were written for a sub-billion-parameter model: short, plain questions
  at about a second-grade reading level. A larger model will know more of them before the lesson starts.
- Memory grows with the model. The 0.8B model peaks near 10 GB while it is taught.
- A model that asks for a token on Hugging Face needs `HF_TOKEN` set on the server.

## Where the taught model goes

A lesson never changes the model you picked. What it learned is written as a full Hugging Face folder to
`$ART_DATA_DIR/runs/<lesson id>/export/taught-model`, offered as a download on the trainer page, and listed
there as a model the next lesson can start from.
