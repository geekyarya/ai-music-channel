"""Side-by-side Hindi narrator test: the same horror lines read by each free voice engine.

    python scripts/voice_test.py out/voicetest            (run by .github/workflows/voice-test.yml)

Engines:
  edge    – current pipeline (Edge neural voices + mood-based speed/pitch), the baseline
  parler  – ai4bharat/indic-parler-tts (gated; uses HF_TOKEN), emotion via English descriptions, CPU here
  svara   – kenpath/svara-tts-v1 on the free Kaggle GPU (Orpheus-style, <fear> tags)
For each voice it writes <name>.mp3 (dry) and <name>_mix.mp3 (with the rain/drone ambience), and a
faster-whisper check of how well the Hindi words come through (character error rate, lower = clearer).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import voice  # noqa: E402

LINES = [
    {"mood": "curious", "text": "क्या आपने कभी रात के तीन बजे किसी को अपना नाम पुकारते सुना है?"},
    {"mood": "calm", "text": "पिछली सर्दियों में मैं अपने गाँव के पुराने घर में अकेला रुका था। बाहर घना कोहरा था, और पूरा मोहल्ला सो चुका था।"},
    {"mood": "tense", "text": "तभी ऊपर वाले कमरे से किसी के धीरे-धीरे चलने की आवाज़ आई... जबकि वो कमरा बरसों से बंद था।"},
    {"mood": "whisper", "text": "फिर दरवाज़े के ठीक पीछे से एक धीमी सी आवाज़ आई... राहुल, दरवाज़ा खोलो।"},
    {"mood": "fast", "text": "मेरा दिल ज़ोर से धड़कने लगा। मैंने टॉर्च उठाई और भागकर सीढ़ियाँ चढ़ गया।"},
    {"mood": "reveal", "text": "कमरा खाली था। लेकिन धूल भरे फ़र्श पर नंगे पैरों के निशान थे... जो सीधे मेरे बिस्तर तक आते थे।"},
]

PARLER_STYLE = {
    "curious": "speaks at a moderate pace with an intriguing, expressive storytelling tone and a slightly low pitch",
    "calm": "speaks calmly at a moderate pace in a warm, low-pitched storytelling voice",
    "tense": "speaks slowly in a low-pitched, tense and fearful, highly expressive voice",
    "whisper": "speaks very slowly and softly, almost whispering, in a low-pitched fearful voice",
    "fast": "speaks fast in an anxious, breathless, highly expressive voice",
    "reveal": "speaks very slowly in a deep, low-pitched, dramatic and highly expressive voice",
}
PARLER_TAIL = ", with a very close recording that has no background noise and very clear audio."


def join(clips: list[np.ndarray], sr: int, moods: list[str]) -> np.ndarray:
    parts = [np.zeros(int(0.4 * sr), np.float32)]
    for c, m in zip(clips, moods):
        parts += [c.astype(np.float32), np.zeros(int(voice.MOOD[m][3] * sr) + int(0.2 * sr), np.float32)]
    x = np.concatenate(parts)
    return x / max(1e-6, np.abs(x).max() / 0.9)


def save(out: str, name: str, x: np.ndarray, sr: int, results: dict):
    wav = os.path.join(out, f"{name}.wav")
    import scipy.io.wavfile as wf
    wf.write(wav, sr, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ar", "48000", "-b:a", "160k",
                    os.path.join(out, f"{name}.mp3")], check=True)
    secs = len(x) / sr
    amb = voice.ambience("rain", secs + 0.5, 7, [secs - 6])
    mix = voice.mix(wav, amb, os.path.join(out, f"{name}_mixtmp.wav"))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mix, "-b:a", "160k",
                    os.path.join(out, f"{name}_mix.mp3")], check=True)
    os.remove(mix)
    results[name] = {"seconds": round(secs, 1), "cer": cer(wav)}
    print(f"   {name}: {secs:.1f}s, CER {results[name]['cer']}")


_whisper = None


def cer(wav: str) -> float | None:
    """Character error rate of faster-whisper's Hindi transcript vs the script (spaces/punctuation ignored)."""
    global _whisper
    try:
        from faster_whisper import WhisperModel
        import re
        if _whisper is None:
            _whisper = WhisperModel("small", device="cpu", compute_type="int8")
        audio = voice.decode(wav)
        audio = np.interp(np.arange(0, len(audio), voice.SR / 16000), np.arange(len(audio)), audio).astype(np.float32)
        segs, _ = _whisper.transcribe(audio, language="hi", beam_size=5)
        hyp = "".join(s.text for s in segs)
        norm = lambda s: re.sub(r"[\s\.,।?!…'\"-]+", "", s)  # noqa: E731
        ref, hyp = norm("".join(l["text"] for l in LINES)), norm(hyp)
        d = list(range(len(hyp) + 1))
        for i, a in enumerate(ref, 1):
            prev, d[0] = d[0], i
            for j, b in enumerate(hyp, 1):
                prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (a != b))
        return round(d[-1] / max(1, len(ref)), 3)
    except Exception as e:  # noqa: BLE001
        print("   ! CER check failed:", e)
        return None


def edge(out, results):
    import yaml
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    for who in ("male", "female"):
        tmp = os.path.join(out, f"edge_{who}_parts")
        os.makedirs(tmp, exist_ok=True)
        n = voice.narrate([dict(l) for l in LINES], dict(cfg["voices"][who]), tmp)
        x = voice.decode(voice.eerie(n["wav"], os.path.join(tmp, "wet.wav")))
        save(out, f"edge_{who}_storyteller", x, voice.SR, results)


def parler(out, results):
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer
    torch.set_num_threads(os.cpu_count() or 4)
    name = "ai4bharat/indic-parler-tts"
    model = ParlerTTSForConditionalGeneration.from_pretrained(name).eval()
    tok = AutoTokenizer.from_pretrained(name)
    dtok = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    sr = model.config.sampling_rate
    for spk in ("Rohit", "Divya"):
        clips = []
        for i, l in enumerate(LINES):
            t = time.time()
            desc = f"{spk}'s voice {PARLER_STYLE[l['mood']]}{PARLER_TAIL}"
            d = dtok(desc, return_tensors="pt")
            p = tok(l["text"], return_tensors="pt")
            torch.manual_seed(1234 + i)
            with torch.inference_mode():
                g = model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                   prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask)
            c = voice._trim(g.cpu().numpy().squeeze().astype(np.float32), 0.01)
            clips.append(c)
            print(f"   parler {spk} line {i}: {len(c) / sr:.1f}s audio in {time.time() - t:.0f}s")
        save(out, f"parler_{spk.lower()}", join(clips, sr, [l["mood"] for l in LINES]), sr, results)


def svara(out, results):
    import kaggle_run
    src = os.path.join(out, "svara_raw")
    if os.environ.get("SVARA_REUSE") == "1":  # fetch the last finished Kaggle run instead of using GPU again
        os.makedirs(src, exist_ok=True)
        kaggle_run._kaggle("kernels", "output", f"{os.environ['KAGGLE_USERNAME'].strip()}/ngr-voice-test", "-p", src)
    else:
        kaggle_run.run(os.path.join(ROOT, "src", "tts_kernel.py"),
                       {"lines": LINES, "voices": ["Hindi (Male)", "Hindi (Female)"]},
                       "ngr-voice-test", src, timeout_minutes=90, requeue_after_minutes=30, max_requeues=1)
    res = json.load(open(os.path.join(src, "result.json")))
    for e in res.get("errors", []):
        print("   ! svara:", e)
    import scipy.io.wavfile as wf

    def read(p):
        sr, a = wf.read(p)
        a = a.astype(np.float32) / (32768.0 if a.dtype == np.int16 else 1.0)
        return a if sr == 24000 else np.interp(np.arange(0, len(a), sr / 24000), np.arange(len(a)), a)
    for v in ("Hindi (Male)", "Hindi (Female)"):
        files = sorted((f for f in res["files"] if f["voice"] == v), key=lambda f: f["i"])
        if len(files) != len(LINES):
            print(f"   ! svara {v}: only {len(files)} lines")
            continue
        clips = [voice._trim(read(os.path.join(src, f["path"])).astype(np.float32), 0.01) for f in files]
        save(out, "svara_" + ("male" if "Male" in v else "female"), join(clips, 24000, [l["mood"] for l in LINES]),
             24000, results)


def main():
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "out/voicetest")
    os.makedirs(out, exist_ok=True)
    which = (sys.argv[2] if len(sys.argv) > 2 else "edge,parler,svara").split(",")
    results = {}
    for name, fn in (("edge", edge), ("parler", parler), ("svara", svara)):
        if name not in which:
            continue
        print(f"🎙️  {name}…")
        try:
            fn(out, results)
        except Exception:  # noqa: BLE001
            print(f"   ! {name} failed:\n" + traceback.format_exc()[-1500:])
    json.dump({"lines": LINES, "results": results}, open(os.path.join(out, "results.json"), "w"),
              ensure_ascii=False, indent=1)
    print(json.dumps(results, indent=1))


if __name__ == "__main__":
    main()
