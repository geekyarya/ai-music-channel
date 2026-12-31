"""One-time setup: copy the realistic narrator model (ai4bharat/indic-parler-tts, Apache-2.0, gated on Hugging
Face) into a PRIVATE Kaggle dataset, so the free Kaggle GPU can voice long videos without any Hugging Face token
ever being stored on Kaggle.

Run by .github/workflows/voice-model-to-kaggle.yml (needs HF_TOKEN, KAGGLE_USERNAME, KAGGLE_KEY secrets).
Re-running uploads a new version of the same dataset.
"""
import json
import os
import subprocess
import sys

from huggingface_hub import snapshot_download

MID = "ai4bharat/indic-parler-tts"
SLUG = "indic-parler-tts-ngr"


def kaggle(*args, check=True):
    p = subprocess.run(["kaggle", *args], capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    print("   " + "\n   ".join(out.splitlines()[-6:]))
    if check and p.returncode:
        sys.exit(f"kaggle {args[0]} {args[1]} failed")
    return out


def main():
    user = os.environ["KAGGLE_USERNAME"].strip()
    d = os.path.abspath("voice_model")
    print(f"⬇️  downloading {MID}…")
    snapshot_download(MID, local_dir=d, token=os.environ["HF_TOKEN"].strip() or None,
                      allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt", "*.py", "tokenizer*"])
    files = sorted(os.listdir(d))
    print("   files:", ", ".join(f for f in files if not f.startswith(".")))
    for junk in (".cache", ".gitattributes"):
        subprocess.run(["rm", "-rf", os.path.join(d, junk)])
    with open(os.path.join(d, "dataset-metadata.json"), "w") as fh:
        json.dump({"title": "Indic Parler-TTS (NGR narrator)", "id": f"{user}/{SLUG}",
                   "licenses": [{"name": "apache-2.0"}]}, fh)
    status = kaggle("datasets", "status", f"{user}/{SLUG}", check=False).lower()
    print("⬆️  uploading to a private Kaggle dataset…")
    if "ready" in status or "pending" in status:
        kaggle("datasets", "version", "-p", d, "-m", "update", "-r", "zip", "-d")
    else:
        kaggle("datasets", "create", "-p", d, "-r", "zip")  # private by default
    print(f"✅ dataset {user}/{SLUG}")


if __name__ == "__main__":
    main()
