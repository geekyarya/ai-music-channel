"""Quick check (~10 min) that the Kaggle GPU can voice lines with the private Indic Parler-TTS dataset.
Voices 3 short Hindi lines, no pictures, and prints the kernel's voice log and notes.
Run by .github/workflows/voice-model-to-kaggle.yml with test_only=true."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import kaggle_run  # noqa: E402

DESC = ("Aman speaks slowly in a low, tense voice, like a storyteller at night. "
        "The recording is very clear and close-up, with no background noise.")
LINES = ["रात के ठीक एक बजकर पंद्रह मिनट पर दरवाज़ा अपने आप खुला।",
         "मैंने पीछे मुड़कर देखा... वहाँ कोई नहीं था।",
         "दादी कहती थीं, उस कमरे में कभी अकेले मत जाना।"]
user = os.environ["KAGGLE_USERNAME"].strip()
params = {"prompts": [], "voice": {"lines": [{"text": t, "desc": DESC} for t in LINES], "batch": 3}}
out = kaggle_run.run(os.path.join(HERE, "..", "src", "sdxl_kernel.py"), params, "ngr-voice-test", "/tmp/vt",
                     timeout_minutes=40, requeue_after_minutes=20, max_requeues=1,
                     datasets=[f"{user}/indic-parler-tts-ngr"])
vj = os.path.join(out, "voice.json")
got = json.load(open(vj))["files"] if os.path.exists(vj) else {}
print(f"RESULT: {len(got)}/{len(LINES)} lines voiced; files: {sorted(os.listdir(out))}")
sys.exit(0 if len(got) == len(LINES) else 1)
