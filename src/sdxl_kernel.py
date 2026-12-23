# Runs ON KAGGLE (free T4/P100 GPU), pushed by src/kaggle_run.py for src/visuals.py.
# Draws one dark cinematic picture per beat with SDXL and writes img_000.png, img_001.png, … + result.json.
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
save()
log(f"finished: {len(RESULT['images'])} images")
