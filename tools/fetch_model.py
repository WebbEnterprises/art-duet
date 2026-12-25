#!/usr/bin/env python3
"""Downloads the model the lessons were built on from Hugging Face into the site's models folder.

  python tools/fetch_model.py                      # Qwen/Qwen3.5-0.8B into $ART_DATA_DIR/models/Qwen3.5-0.8B
  python tools/fetch_model.py owner/model [name]   # any other model with full-precision safetensors weights

The same download is on the site itself: sign in, open the app page, Models, "Download from Hugging Face".
The model is not part of this package. It is under its own license, shown on its Hugging Face page."""
import os, re, sys

REPO = "Qwen/Qwen3.5-0.8B"
KINDS = ["*.json", "*.safetensors", "*.txt", "*.model", "*.jinja", "*.tiktoken", "tokenizer*", "merges*", "vocab*"]   # the same files the site's own download takes


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else REPO
    if not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo): sys.exit("Give a Hugging Face repo id like owner/model.")
    name = sys.argv[2] if len(sys.argv) > 2 else repo.split("/")[1]
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,159}$", name): sys.exit("The folder name may hold letters, digits, dots, dashes and underscores.")
    try: from huggingface_hub import snapshot_download
    except ImportError: sys.exit("Install the packages first: pip install -r requirements.txt")
    dest = os.path.join(os.environ.get("ART_DATA_DIR", "./art-data"), "models", name); os.makedirs(dest, exist_ok=True)
    print(f"Downloading {repo} into {dest} (about 2 GB for the 0.8B model) ...", flush=True)
    snapshot_download(repo, local_dir=dest, token=os.environ.get("HF_TOKEN") or None, allow_patterns=KINDS)
    files = os.listdir(dest)
    if "config.json" not in files or not any(f.endswith(".safetensors") for f in files):
        sys.exit("The download finished, but config.json or the .safetensors weights are missing. ART needs a model's original full-precision weights.")
    print(f"Done. The model shows on the site as \"{name}\".")


if __name__ == "__main__":
    main()
