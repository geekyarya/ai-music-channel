"""Realistic Hindi narration with Indic Parler-TTS (ai4bharat, Apache-2.0) on the runner CPU — the same
narrator Daily Curio uses (speaker "Aman").

Every line gets a written direction from its mood (curious hook, calm setup, tense dread, fast panic, soft
whisper, slow weighty reveal); lines are generated in batches, each clip is trimmed, levelled and re-timed.
Needs HF_TOKEN (the model is gated behind a one-click agreement on Hugging Face).
"""
from __future__ import annotations

import os
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

MID = "ai4bharat/indic-parler-tts"
TAIL = ("The recording is of very high quality, with very clear audio and no background noise; "
        "the speaker is very close to the microphone.")

# mood → (direction for the model, extra tempo after generation, level offset in dB)
STYLES = {
    "curious": ("{s} speaks in an intriguing, curious and highly expressive storytelling tone at a moderate pace "
                "with a moderate pitch.", 1.08, 0.0),
    "calm": ("{s} speaks in a calm, warm and engaging storytelling tone at a moderate pace with a low pitch.",
             1.08, -0.5),
    "tense": ("{s} speaks in a deep, low-pitched, tense and suspenseful tone at a slightly slow pace.", 1.04, -1.0),
    "fast": ("{s} speaks in an anxious, urgent and highly expressive tone at a fast pace with a slightly high "
             "pitch.", 1.15, 0.5),
    "whisper": ("{s} speaks slowly in a deep, low-pitched, mysterious and suspenseful tone, softly, almost "
                "whispering.", 1.0, -2.5),
    "reveal": ("{s} speaks slowly and dramatically in a deep, low-pitched, serious and weighty tone.", 0.98, 0.0),
    "sleep": ("{s} speaks slowly, softly and soothingly in a deep, warm, low-pitched voice, like a calm late-night "
              "storyteller.", 0.97, -2.0),
}


class Narrator:
    def __init__(self, speaker: str = "Aman", batch: int = 6, sr_out: int = 44100, log=print):
        import torch
        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer
        torch.set_num_threads(max(1, os.cpu_count() or 4))
        t = time.time()
        self.torch = torch
        self.model = ParlerTTSForConditionalGeneration.from_pretrained(MID).eval()
        self.tok = AutoTokenizer.from_pretrained(MID)
        self.dtok = AutoTokenizer.from_pretrained(self.model.config.text_encoder._name_or_path)
        self.sr = self.model.config.sampling_rate
        self.speaker, self.batch, self.sr_out, self.log = speaker, batch, sr_out, log
        log(f"   voice: Indic Parler-TTS ({speaker}) loaded in {time.time() - t:.0f}s")

    def _gen(self, items: list[tuple[str, str]]) -> list[np.ndarray]:
        descs = [describe(self.speaker, m) for _, m in items]
        d = self.dtok(descs, return_tensors="pt", padding=True)
        p = self.tok([t for t, _ in items], return_tensors="pt", padding=True)
        with self.torch.inference_mode():
            g = self.model.generate(input_ids=d.input_ids, attention_mask=d.attention_mask,
                                    prompt_input_ids=p.input_ids, prompt_attention_mask=p.attention_mask,
                                    do_sample=True, return_dict_in_generate=True)
        if len(items) == 1 and not hasattr(g, "audios_length"):
            return [g.cpu().numpy().squeeze().astype(np.float32)]
        return [g.sequences[i, :g.audios_length[i]].cpu().numpy().astype(np.float32) for i in range(len(items))]

    def _ok(self, a: np.ndarray, text: str) -> bool:
        dur = len(a) / self.sr
        return 0.03 * len(text) < dur < 0.16 * len(text) + 2.0  # catches mumbles and runaway generations

    def synth_many(self, items: list[tuple[str, str]]) -> list[np.ndarray]:
        """items: (spoken text, mood) → finished clips at sr_out, in the same order."""
        out: list[np.ndarray | None] = [None] * len(items)
        order = sorted(range(len(items)), key=lambda i: len(items[i][0]))  # similar lengths batch well
        t0, done = time.time(), 0
        for b in range(0, len(order), self.batch):
            idx = order[b:b + self.batch]
            self.torch.manual_seed(1000 + b)
            try:
                clips = self._gen([items[i] for i in idx])
            except Exception as e:  # noqa: BLE001
                self.log(f"   voice batch failed ({e}); one by one")
                clips = [self._gen([items[i]])[0] for i in idx]
            for i, a in zip(idx, clips):
                if not self._ok(a, items[i][0]):  # one retry with a new seed
                    self.torch.manual_seed(77 + i)
                    a = self._gen([items[i]])[0]
                out[i] = self._finish(a, items[i][1])
            done += len(idx)
            if b // self.batch % 5 == 0:
                self.log(f"   voice: {done}/{len(items)} lines ({time.time() - t0:.0f}s)")
        return out  # type: ignore[return-value]

    def _finish(self, a: np.ndarray, mood: str) -> np.ndarray:
        return finish(a, self.sr, mood, self.sr_out)


def describe(speaker: str, mood: str) -> str:
    return STYLES.get(mood, STYLES["calm"])[0].format(s=speaker) + " " + TAIL


def finish(a: np.ndarray, sr: int, mood: str, sr_out: int) -> np.ndarray:
    """Trim, level and re-time one raw model clip (also used for clips voiced on the Kaggle GPU)."""
    a = _trim(np.asarray(a, np.float32), sr)
    tempo, gain_db = STYLES.get(mood, STYLES["calm"])[1:]
    rms = float(np.sqrt(np.mean(a ** 2))) or 1e-6
    a = a * (10 ** ((-20 + gain_db) / 20) / rms)  # even loudness line to line
    with tempfile.TemporaryDirectory() as td:
        src, dst = Path(td) / "a.f32", Path(td) / "b.f32"
        src.write_bytes(np.clip(a, -1, 1).astype(np.float32).tobytes())
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "1",
                        "-i", str(src), "-af", f"atempo={tempo},aresample={sr_out}", "-f", "f32le", str(dst)],
                       check=True)
        return np.frombuffer(dst.read_bytes(), np.float32).copy()


def _trim(a: np.ndarray, sr: int, thresh: float = 0.01) -> np.ndarray:
    """Cut leading/trailing silence, keeping a few ms so words aren't clipped."""
    loud = np.where(np.abs(a) > thresh * (np.abs(a).max() or 1))[0]
    if not len(loud):
        return a
    return a[max(0, loud[0] - int(0.03 * sr)): loud[-1] + int(0.08 * sr)]
