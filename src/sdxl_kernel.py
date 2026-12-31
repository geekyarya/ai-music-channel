# Runs ON KAGGLE (free T4/P100 GPU), pushed by src/kaggle_run.py for src/visuals.py.
# 1) optional: voices every narration line with Indic Parler-TTS (from the private dataset made by
#    scripts/voice_model_to_kaggle.py) → voice_000.wav, … (raw model output) + voice.json
# 2) draws one cinematic picture per beat with SDXL → img_000.png, … + result.json
PARAMS_B64 = "__PARAMS_B64__"

import base64
import json
import os
import subprocess
import sys
import time

t0 = time.time()
P = json.loads(base64.b64decode(PARAMS_B64).decode("utf-8"))
OUT = "/kaggle/working"
RESULT = {"images": [], "notes": []}


def log(msg):
    print(f"[{time.time() - t0:6.0f}s] {msg}", flush=True)


def save():
    RESULT["seconds"] = round(time.time() - t0)
    json.dump(RESULT, open(os.path.join(OUT, "result.json"), "w"), indent=1)


VOICE_PY = r"""
import glob, json, os, sys
import numpy as np, scipy.io.wavfile as wf, torch
from parler_tts import ParlerTTSForConditionalGeneration
from transformers import AutoTokenizer
V = json.load(open(sys.argv[1])); OUT = sys.argv[2]
cfgs = [c for c in glob.glob("/kaggle/input/**/config.json", recursive=True)
        if os.path.exists(os.path.join(os.path.dirname(c), "preprocessor_config.json"))]
if not cfgs:
    sys.exit("voice model dataset not attached")
mdir = os.path.dirname(cfgs[0]); print("voice model:", mdir, flush=True)
model = ParlerTTSForConditionalGeneration.from_pretrained(mdir).to("cuda").eval()
tok = AutoTokenizer.from_pretrained(mdir)
dtok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
sr = model.config.sampling_rate
lines = V["lines"]

def gen(idx, seed):
    torch.manual_seed(seed)
    d = dtok([lines[i]["desc"] for i in idx], return_tensors="pt", padding=True).to("cuda")
    p = tok([lines[i]["text"] for i in idx], return_tensors="pt", padding=True).to("cuda")
    with torch.inference_mode():
        g = model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask, prompt_input_ids=p.input_ids,
                           prompt_attention_mask=p.attention_mask, do_sample=True, return_dict_in_generate=True)
    if not hasattr(g, "audios_length"):
        return [g.cpu().numpy().squeeze().astype(np.float32)]
    return [g.sequences[k, :g.audios_length[k]].cpu().float().numpy() for k in range(len(idx))]

def ok(a, text):
    return 0.03 * len(text) < len(a) / sr < 0.16 * len(text) + 2.0

order = sorted(range(len(lines)), key=lambda i: len(lines[i]["text"]))
B = int(V.get("batch", 12)); files = {}
for b in range(0, len(order), B):
    idx = order[b:b + B]
    try:
        clips = gen(idx, 1000 + b)
    except Exception as e:
        print("batch failed:", e, flush=True)
        clips = [gen([i], 1000 + i)[0] for i in idx]
    for i, a in zip(idx, clips):
        if not ok(a, lines[i]["text"]):
            try:
                a = gen([i], 77 + i)[0]
            except Exception:
                pass
        wf.write(os.path.join(OUT, f"voice_{i:03d}.wav"), sr, (np.clip(a, -1, 1) * 32767).astype(np.int16))
        files[i] = f"voice_{i:03d}.wav"
    print(f"voice {min(b + B, len(order))}/{len(lines)}", flush=True)
json.dump({"sr": sr, "files": files}, open(os.path.join(OUT, "voice.json"), "w"))
"""


def voice_lines(V):
    """Indic Parler-TTS on the GPU in its OWN virtual environment (it pins old transformers/huggingface_hub,
    which would break the picture step if installed into the main environment)."""
    venv = "/tmp/pv"
    # Kaggle's Python has no ensurepip, so make the venv without pip and drive it with the system pip.
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", "--system-site-packages", venv], check=True)
    pip = [sys.executable, "-m", "pip", "--python", f"{venv}/bin/python", "install", "-q", "--no-input"]
    for args in (["git+https://github.com/huggingface/parler-tts.git"], ["-U", "protobuf>=5", "sentencepiece"]):
        r = subprocess.run(pip + args, capture_output=True, text=True)
        log(f"voice pip {args[-1]}: exit {r.returncode}")
        if r.returncode:
            log("voice pip: " + r.stderr[-3000:])
    # keep Kaggle's own CUDA torch: drop any torch pip pulled into the venv
    import glob
    import shutil
    sp = f"{venv}/lib/python*/site-packages/"
    for d in [g for pat in ("torch", "torch-*", "torchaudio", "torchaudio-*", "nvidia*") for g in glob.glob(sp + pat)]:
        log("voice: removing venv copy " + os.path.basename(d))
        shutil.rmtree(d, ignore_errors=True) if os.path.isdir(d) else os.remove(d)
    open("/tmp/voice.py", "w").write(VOICE_PY)
    json.dump(V, open("/tmp/voice_params.json", "w"))
    r = subprocess.run([f"{venv}/bin/python", "/tmp/voice.py", "/tmp/voice_params.json", OUT],
                       capture_output=True, text=True)
    print(r.stdout[-3000:], flush=True)
    if r.returncode:
        print("VOICE STDERR:\n" + r.stderr[-6000:], flush=True)
        raise RuntimeError("voice script failed: " + r.stderr.strip()[-1200:])


if P.get("voice"):
    try:
        voice_lines(P["voice"])
    except Exception as e:  # noqa: BLE001
        RESULT["notes"].append(f"voice: {type(e).__name__}: {e}"[:1500])
        log(f"voice FAILED: {e}")
    save()

if not P.get("prompts"):
    save()
    log("no pictures requested")
    sys.exit(0)
log("installing…")
p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--no-input", "-U", "diffusers>=0.34",
                    "accelerate>=1.6"], capture_output=True, text=True)
if p.returncode != 0:
    print(p.stderr[-2000:], flush=True)
import torch  # noqa: E402
from diffusers import AutoencoderKL, DPMSolverMultistepScheduler, StableDiffusionXLPipeline  # noqa: E402

RESULT["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
log(f"device: {RESULT['gpu']}")
vae = AutoencoderKL.from_pretrained("madebyollin/sdxl-vae-fp16-fix", torch_dtype=torch.float16)
pipe = StableDiffusionXLPipeline.from_pretrained("stabilityai/stable-diffusion-xl-base-1.0", vae=vae,
                                                 torch_dtype=torch.float16, variant="fp16",
                                                 use_safetensors=True).to("cuda")
pipe.scheduler = DPMSolverMultistepScheduler.from_config(pipe.scheduler.config, use_karras_sigmas=True)
W, H = P["size"]
for i, pr in enumerate(P["prompts"]):
    try:
        img = pipe(prompt=pr["p1"], prompt_2=pr["p2"], negative_prompt=P["negative"], width=W, height=H,
                   num_inference_steps=int(P.get("steps", 28)), guidance_scale=6.0,
                   generator=torch.Generator("cuda").manual_seed(int(pr["seed"]))).images[0]
        img.save(os.path.join(OUT, f"img_{i:03d}.png"))
        RESULT["images"].append(i)
    except Exception as e:  # noqa: BLE001
        RESULT["notes"].append(f"image {i}: {type(e).__name__}: {e}"[:300])
    if i % 5 == 0 or i == len(P["prompts"]) - 1:
        log(f"image {i + 1}/{len(P['prompts'])}")
        save()
for k, pr in enumerate(P.get("thumbs") or []):  # dedicated thumbnail candidates (bright, poster-like)
    try:
        img = pipe(prompt=pr["p1"], prompt_2=pr["p2"], negative_prompt=P["negative"], width=W, height=H,
                   num_inference_steps=int(P.get("steps", 28)) + 8, guidance_scale=6.5,
                   generator=torch.Generator("cuda").manual_seed(int(pr["seed"]))).images[0]
        img.save(os.path.join(OUT, f"thumb_{k}.png"))
    except Exception as e:  # noqa: BLE001
        RESULT["notes"].append(f"thumb {k}: {type(e).__name__}: {e}"[:300])
save()
log(f"finished: {len(RESULT['images'])} images")
