"""Runs ON KAGGLE (free T4): Hindi narration with svara-TTS v1 (Apache-2.0, not gated; Orpheus/Llama-3B + SNAC).

Input (embedded by kaggle_run): {"lines": [{"text", "mood"}], "voices": ["Hindi (Male)", ...]}
Output: <voice-slug>_<NNN>.wav (24 kHz mono) per line + result.json.
"""
import base64
import json
import os
import subprocess
import sys
import time

P = json.loads(base64.b64decode("__PARAMS_B64__"))
OUT = "/kaggle/working"
T0 = time.time()


def log(*a):
    print(f"[{time.time() - T0:7.0f}s]", *a, flush=True)


subprocess.run([sys.executable, "-m", "pip", "install", "-q", "snac", "soundfile"], check=True)
import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402
import torch  # noqa: E402
from snac import SNAC  # noqa: E402
from transformers import AutoModelForCausalLM, AutoTokenizer  # noqa: E402

MODEL = P.get("model", "kenpath/svara-tts-v1")
BOS, END_OF_TURN, AUDIO_TOKEN = 128000, 128009, 156939
START_OF_SPEECH, END_OF_SPEECH = 128257, 128258
START_OF_HUMAN, END_OF_HUMAN, START_OF_AI, END_OF_AI = 128259, 128260, 128261, 128262
AUDIO_START, VOCAB = 128266, 4096
# svara/Orpheus emotion tags go at the END of the sentence
TAG = {"tense": " <fear>", "whisper": " <fear>", "reveal": " <fear>", "fast": " <fear>", "curious": "", "calm": ""}

log("loading", MODEL)
tok = AutoTokenizer.from_pretrained(MODEL)
model = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.float16).cuda().eval()
snac = SNAC.from_pretrained("hubertsiuzdak/snac_24khz").eval().cuda()
log("loaded")


def prompt_ids(speaker: str, text: str) -> torch.Tensor:
    ids = tok(f"{speaker}: {text}", return_tensors="pt", add_special_tokens=False).input_ids
    seq = [torch.tensor([[BOS]]), torch.tensor([[START_OF_HUMAN, AUDIO_TOKEN]]), ids,
           torch.tensor([[END_OF_HUMAN, END_OF_TURN]]), torch.tensor([[START_OF_AI, START_OF_SPEECH]])]
    return torch.cat(seq, dim=1).cuda()


def decode(tokens: list[int]) -> np.ndarray:
    codes = [t - AUDIO_START for t in tokens if AUDIO_START <= t < AUDIO_START + 7 * VOCAB]
    n = len(codes) // 7
    if n == 0:
        return np.zeros(0, np.float32)
    c = [codes[7 * i + j] - j * VOCAB for i in range(n) for j in range(7)]
    t = torch.tensor(c, dtype=torch.int32).view(n, 7).cuda()
    l0 = t[:, 0].reshape(1, -1)
    l1 = t[:, [1, 4]].reshape(1, -1)
    l2 = t[:, [2, 3, 5, 6]].reshape(1, -1)
    if min(x.min().item() for x in (l0, l1, l2)) < 0 or max(x.max().item() for x in (l0, l1, l2)) >= VOCAB:
        raise ValueError("audio codes out of range")
    with torch.inference_mode():
        audio = snac.decode([l0.long(), l1.long(), l2.long()])
    return audio.squeeze().float().cpu().numpy()


result = {"model": MODEL, "files": [], "errors": []}
for voice in P["voices"]:
    slug = voice.lower().replace(" ", "_").replace("(", "").replace(")", "")
    for i, line in enumerate(P["lines"]):
        text = line["text"] + TAG.get(line.get("mood", ""), "")
        try:
            ids = prompt_ids(voice, text)
            with torch.inference_mode():
                out = model.generate(ids, max_new_tokens=int(P.get("max_new_tokens", 2400)), do_sample=True,
                                     temperature=float(P.get("temperature", 0.6)), top_p=0.9,
                                     repetition_penalty=1.1, eos_token_id=[END_OF_SPEECH, END_OF_AI],
                                     pad_token_id=END_OF_AI)
            gen = out[0, ids.shape[1]:].tolist()
            wav = decode(gen)
            path = os.path.join(OUT, f"{slug}_{i:03d}.wav")
            sf.write(path, wav, 24000)
            result["files"].append({"voice": voice, "i": i, "path": os.path.basename(path),
                                    "seconds": round(len(wav) / 24000, 2), "tokens": len(gen)})
            log(voice, i, f"{len(wav) / 24000:.1f}s audio from {len(gen)} tokens")
        except Exception as e:  # noqa: BLE001
            result["errors"].append(f"{voice} line {i}: {type(e).__name__}: {e}")
            log("ERROR", voice, i, e)
json.dump(result, open(os.path.join(OUT, "result.json"), "w"), ensure_ascii=False, indent=1)
log("done")
