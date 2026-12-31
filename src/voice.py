"""Narration (free Edge neural Hindi voices) + synthesized horror ambience (rain, wind, night, static, low
drone, thunder, low booms). No music tracks: every sound here is generated with numpy."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess

import numpy as np
from scipy.signal import butter, sosfilt

SR = 44100


def _run(cmd: list[str]) -> bytes:
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {p.stderr.decode(errors='replace')[-600:]}")
    return p.stdout


def decode(path: str) -> np.ndarray:
    raw = _run(["ffmpeg", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"])
    return np.frombuffer(raw, dtype=np.float32).copy()


def write_wav(path: str, x: np.ndarray) -> str:
    import scipy.io.wavfile as wf
    x = np.asarray(x, dtype=np.float32)
    wf.write(path, SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))
    return path


def _trim(x: np.ndarray, thr: float = 0.004) -> np.ndarray:
    idx = np.where(np.abs(x) > thr)[0]
    if not len(idx):
        return x
    return x[max(0, idx[0] - int(0.03 * SR)): idx[-1] + int(0.12 * SR)]


# ─── narration ────────────────────────────────────────────────────────────────
# How the storyteller speaks each kind of beat: (rate change %, pitch change Hz, loudness, pause after s).
# Changes are added to the voice's base rate/pitch from config.yaml.
MOOD = {
    "calm":    (-4, 0, 1.00, 0.40),
    "curious": (-8, 3, 1.00, 0.55),
    "tense":   (6, -2, 0.92, 0.35),
    "fast":    (20, 2, 1.05, 0.25),
    "whisper": (-14, -3, 0.55, 0.60),
    "reveal":  (-22, -8, 1.08, 0.95),
    "sleep":   (-12, -6, 0.80, 0.90),   # Sleep Specials: slow, soft, soothing
}
PAUSE = 0.45  # a "..." inside a line


def mood_of(beats: list[dict], i: int) -> str:
    """The writer's mood for the beat, or a sensible guess (hook → curious, last → reveal)."""
    m = beats[i].get("mood")
    if m in MOOD:
        return m
    t = beats[i]["text"]
    if i == len(beats) - 1 or (i == len(beats) - 2 and beats[-1].get("cta")):
        return "reveal"
    if i == 0 or t.rstrip().endswith("?"):
        return "curious"
    return "calm" if i < len(beats) / 3 else "tense"


def _num(x: str, unit: str) -> int:
    return int(str(x).replace(unit, "").replace("+", "") or 0)


def _tts(items: list[tuple[str, str, str, float]], voice: str, tmp: str) -> list[np.ndarray]:
    """items: (text, rate, pitch, volume) → one trimmed clip each."""
    import edge_tts

    async def one(i, it, sem):
        text, rate, pitch, _ = it
        p = os.path.join(tmp, f"tts_{i:03d}.mp3")
        async with sem:
            for attempt in range(5):
                try:
                    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(p)
                    if os.path.getsize(p) > 1000:
                        return p
                except Exception as e:  # noqa: BLE001
                    print(f"   edge-tts retry {attempt + 1} for line {i}: {type(e).__name__}")
                await asyncio.sleep(2 + 4 * attempt)
        print(f"   ! edge-tts failed for line {i}; using espeak-ng (lower quality)")
        p = os.path.join(tmp, f"tts_{i:03d}.wav")
        subprocess.run(["espeak-ng", "-v", "hi", "-s", "135", "-p", "35", "-w", p, text], check=True)
        return p

    async def go():
        sem = asyncio.Semaphore(4)
        return await asyncio.gather(*(one(i, it, sem) for i, it in enumerate(items)))

    return [_trim(decode(p)) * it[3] for p, it in zip(asyncio.run(go()), items)]


_PARLER = None


def pieces(beats: list[dict]) -> list[tuple[str, str, int]]:
    """Every spoken line in order: (text, mood, beat index). A "..." inside a beat splits it (dramatic pause)."""
    out = []
    for i, b in enumerate(beats):
        m = mood_of(beats, i)
        for piece in [x.strip(" ,") for x in re.split(r"\.{3,}|…", b["text"])]:
            if piece:
                out.append((piece, m, i))
    return out


def gpu_lines(beats: list[dict], engine: dict) -> list[dict]:
    """What the Kaggle GPU should voice: spoken-Hindi text + a written direction per line."""
    import hindi_speech
    from parler import describe
    return [{"text": hindi_speech.spoken(t), "desc": describe(engine.get("speaker", "Aman"), m)}
            for t, m, _ in pieces(beats)]


def _parler(items: list[tuple[str, str]], engine: dict) -> list[np.ndarray] | None:
    """Realistic narrator (Indic Parler-TTS, as in Daily Curio). Uses clips already voiced on the Kaggle GPU
    (engine["gpu_clips"]: {line index: wav path}); any missing lines are voiced on this CPU if there are few
    enough. None → caller falls back to Edge."""
    global _PARLER
    try:
        import scipy.io.wavfile as wf
        import hindi_speech
        from parler import finish
        out: list[np.ndarray | None] = [None] * len(items)
        for i, path in (engine.get("gpu_clips") or {}).items():
            i = int(i)
            if i < len(items) and os.path.exists(path):
                sr, a = wf.read(path)
                out[i] = finish(a.astype(np.float32) / 32768.0, sr, items[i][1], SR)
        todo = [i for i, x in enumerate(out) if x is None]
        if todo:
            chars = sum(len(items[i][0]) for i in todo)
            if chars > int(engine.get("cpu_max_chars", 4000)):  # ~15 min of CPU work at most
                raise RuntimeError(f"{len(todo)} lines ({chars} chars) not voiced on the GPU; too many for the CPU")
            from parler import Narrator
            if _PARLER is None:
                _PARLER = Narrator(engine.get("speaker", "Aman"), int(engine.get("batch", 6)), SR)
            for i, c in zip(todo, _PARLER.synth_many([(hindi_speech.spoken(items[i][0]), items[i][1]) for i in todo])):
                out[i] = c
        if engine.get("gpu_clips"):
            print(f"   voice: {len(items) - len(todo)} lines from the Kaggle GPU, {len(todo)} on the CPU")
        return out  # type: ignore[return-value]
    except Exception as e:  # noqa: BLE001
        print(f"::warning::Realistic narrator failed ({type(e).__name__}: {str(e)[:300]}); using the backup voice")
        return None


def narrate(beats: list[dict], v: dict, tmp: str, lead: float = 0.6, tail: float = 1.6,
            engine: dict | None = None) -> dict:
    """Synthesize every beat in its mood, with dramatic pauses at "..." and longer breaths between chapters.
    engine {"engine": "parler", ...} → realistic Indic Parler-TTS voice (mood = written direction);
    otherwise / on failure → Edge voice (mood = speed, pitch, loudness).
    Returns {"wav": dry voice path, "times": [(start, end) per beat], "total": s, "engine": name}."""
    base_rate, base_pitch = _num(v.get("rate", "+0%"), "%"), _num(v.get("pitch", "+0Hz"), "Hz")
    items, owner, moods = [], [], []
    for i, b in enumerate(beats):
        m = mood_of(beats, i)
        moods.append(m)
        dr, dp, vol, _ = MOOD[m]
        for piece in [x.strip(" ,") for x in re.split(r"\.{3,}|…", b["text"])]:
            if piece:
                items.append((piece, f"{base_rate + dr:+d}%", f"{base_pitch + dp:+d}Hz", vol, m))
                owner.append(i)
    clips, used = None, "edge"
    if engine and engine.get("engine") == "parler":
        clips = _parler([(it[0], it[4]) for it in items], engine)
        used = "parler" if clips else "edge"
    if clips is None:
        clips = _tts([it[:4] for it in items], v["voice"], tmp)
    parts, times, t = [np.zeros(int(lead * SR), np.float32)], [], lead
    for i, b in enumerate(beats):
        mine = [c for c, o in zip(clips, owner) if o == i]
        start = t
        for k, c in enumerate(mine):
            if k:
                parts.append(np.zeros(int(PAUSE * SR), np.float32))
                t += PAUSE
            parts.append(c)
            t += len(c) / SR
        times.append((start, t))
        if i + 1 < len(beats):
            gap = MOOD[moods[i]][3]
            if beats[i + 1].get("scene", 0) != b.get("scene", 0):
                gap = max(gap, 1.0)
            if moods[i + 1] == "reveal":  # hold the breath before the twist
                gap += 0.35
            parts.append(np.zeros(int(gap * SR), np.float32))
            t += gap
    parts.append(np.zeros(int(tail * SR), np.float32))
    x = np.concatenate(parts)
    x /= max(1e-6, np.abs(x).max() / 0.9)
    path = write_wav(os.path.join(tmp, "voice_dry.wav"), x)
    print(f"   delivery ({used}): " + " ".join(moods))
    return {"wav": path, "times": times, "total": len(x) / SR, "engine": used}


def retime(nar: dict, tempo: float, tmp: str) -> dict:
    """Speed the narration up/down (pitch kept) by `tempo`; beat times scale with it."""
    if abs(tempo - 1) < 0.005:
        return nar
    out = os.path.join(tmp, "voice_dry_t.wav")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", nar["wav"], "-filter:a", f"atempo={tempo:.4f}", out])
    return {**nar, "wav": out, "times": [(a / tempo, b / tempo) for a, b in nar["times"]],
            "total": nar["total"] / tempo}


def light_room(dry_wav: str, out: str) -> str:
    """For the realistic narrator: keep the voice natural, add only a faint cold room and gentle levelling."""
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", dry_wav, "-af",
          "highpass=f=60,equalizer=f=150:t=q:w=1:g=1.5,aecho=0.8:0.4:60|130:0.10|0.05,"
          "acompressor=threshold=-20dB:ratio=2.5:attack=10:release=220", out])
    return out


def eerie(dry_wav: str, out: str) -> str:
    """Horror narrator: the clear voice in front, a quiet octave-ish lower double underneath (menace),
    a soft breathy top, and a short cold-room echo. Kept subtle so every word stays clear."""
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", dry_wav, "-filter_complex",
          "[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono,asplit=3[a][b][c];"
          "[b]asetrate=48000*0.80,aresample=48000,atempo=1.25,lowpass=f=2500,volume=0.30[low];"
          "[c]highpass=f=4500,volume=0.35[air];"
          "[a][low][air]amix=inputs=3:normalize=0,"
          "highpass=f=70,lowpass=f=9000,equalizer=f=160:t=q:w=1:g=2.5,"
          "aecho=0.85:0.5:45|95|170:0.20|0.12|0.07,"
          "acompressor=threshold=-20dB:ratio=3:attack=10:release=220", out])
    return out


# ─── ambience ─────────────────────────────────────────────────────────────────
def _band(x, lo, hi):
    return sosfilt(butter(2, [lo, hi], btype="band", fs=SR, output="sos"), x)


def _low(x, f):
    return sosfilt(butter(2, f, btype="low", fs=SR, output="sos"), x)


def _smooth_random(rng, n, every_s, lo=0.0, hi=1.0):
    pts = rng.uniform(lo, hi, int(n / (every_s * SR)) + 3)
    return np.interp(np.arange(n), np.linspace(0, n, len(pts)), pts)


def _place(buf, x, at_s, gain=1.0):
    i = int(at_s * SR)
    if i >= len(buf):
        return
    x = x[: len(buf) - i]
    buf[i:i + len(x)] += gain * (x[:, None] if x.ndim == 1 else x)


def boom(seconds=2.8) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    f = 75 * np.exp(-t * 0.9) + 32
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 1.6)
    s += _low(np.random.randn(len(t)), 220) * np.exp(-t * 6) * 0.8
    return s / (np.abs(s).max() + 1e-9)


def ambience(kind: str, seconds: float, seed: int, booms: list[float] = ()) -> np.ndarray:
    rng = np.random.default_rng(seed)
    np.random.seed(seed % (2 ** 32))
    n = int(seconds * SR)
    out = np.zeros((n, 2))
    white = lambda: rng.standard_normal(n)  # noqa: E731

    # low drone under everything: two detuned sub tones + dark noise, slowly swelling
    t = np.arange(n) / SR
    f0 = 41 + rng.uniform(0, 8)
    drone = np.sin(2 * np.pi * f0 * t) + 0.7 * np.sin(2 * np.pi * (f0 * 1.007) * t + 1.3)
    drone += 0.6 * _band(white(), 70, 240) * 3
    drone *= 0.05 * (0.6 + 0.4 * _smooth_random(rng, n, 7))
    out += drone[:, None]

    if kind in ("wind", "night", "static", "rain"):  # wind (lighter under rain)
        brown = np.cumsum(white())
        brown = sosfilt(butter(1, 25, btype="high", fs=SR, output="sos"), brown)
        brown /= np.abs(brown).max() + 1e-9
        gust = _smooth_random(rng, n, 2.5, 0.25, 1.0) ** 2
        lo, hi = _band(brown, 120, 520), _band(white(), 500, 1400) * 0.08
        w = (lo * 2.2 + hi * gust) * gust * {"wind": 0.32, "night": 0.12, "static": 0.1, "rain": 0.08}[kind]
        pan = 0.5 + 0.35 * np.sin(2 * np.pi * t / 11)
        out[:, 0] += w * (1 - pan) * 2
        out[:, 1] += w * pan * 2

    if kind == "rain":
        r = _band(white(), 900, 9000) * 0.11 + _band(white(), 120, 500) * 0.05
        r *= 0.8 + 0.2 * _smooth_random(rng, n, 4)
        out += np.stack([r, np.roll(r, 900)], axis=1)
        drop = _band(rng.standard_normal(int(0.012 * SR)), 2000, 6500) * np.hanning(int(0.012 * SR))
        for at in np.sort(rng.uniform(0, seconds, int(seconds * 22))):
            _place(out, drop * rng.uniform(0.05, 0.18), at, 1.0)
        at = rng.uniform(4, 14)
        while at < seconds - 3:  # distant thunder
            th = _low(rng.standard_normal(int(4 * SR)), 260) * np.exp(-np.arange(int(4 * SR)) / SR * 1.1)
            th *= np.minimum(1, np.arange(len(th)) / (0.25 * SR))
            _place(out, th / (np.abs(th).max() + 1e-9) * rng.uniform(0.25, 0.5), at)
            at += rng.uniform(18, 40)

    if kind == "night":  # crickets + far-off owl-like hoots
        chirp_len = int(0.05 * SR)
        ch = np.sin(2 * np.pi * 4300 * np.arange(chirp_len) / SR) * np.hanning(chirp_len)
        for at in np.arange(0.3, seconds, 0.9):
            for k in range(3):
                _place(out, ch * 0.025, at + k * 0.07 + rng.uniform(0, 0.02))
        at = rng.uniform(5, 15)
        while at < seconds - 2:
            m = int(0.45 * SR)
            hoot = np.sin(2 * np.pi * 380 * np.arange(m) / SR) * np.hanning(m) * 0.05
            _place(out, hoot, at)
            _place(out, hoot, at + 0.6)
            at += rng.uniform(15, 30)

    if kind == "static":  # radio hiss, crackle and tuning sweeps
        hiss = _band(white(), 2000, 10000) * 0.035 * (0.6 + 0.4 * _smooth_random(rng, n, 3))
        out += hiss[:, None]
        for at in rng.uniform(0, seconds, int(seconds * 6)):
            c = _band(rng.standard_normal(int(0.004 * SR)), 1500, 8000)
            _place(out, c * rng.uniform(0.05, 0.3), at)
        at = rng.uniform(6, 14)
        while at < seconds - 2:
            m = int(1.2 * SR)
            tt = np.arange(m) / SR
            sw = np.sin(2 * np.pi * np.cumsum(600 + 2500 * tt / 1.2) / SR) * np.hanning(m) * 0.04
            _place(out, sw + _band(rng.standard_normal(m), 800, 5000) * np.hanning(m) * 0.05, at)
            at += rng.uniform(14, 28)

    for b in booms:  # low hits on scene changes / the twist
        _place(out, boom() * 0.55, max(0.0, b - 0.15))
    fade = np.minimum(1, np.minimum(np.arange(n), n - np.arange(n)) / (1.5 * SR))
    return out * fade[:, None]


def mix(voice_wav: str, amb: np.ndarray, out: str) -> str:
    v = decode(voice_wav)
    n = len(amb)
    v = np.pad(v, (0, max(0, n - len(v))))[:n]
    k = int(0.3 * SR)
    env = np.convolve(np.abs(v) > 0.02, np.ones(k) / k, mode="same")
    duck = 1.0 - 0.55 * np.clip(env * 2, 0, 1)
    m = amb * duck[:, None] * 0.9 + np.stack([v, v], axis=1)
    m /= max(1.0, np.abs(m).max() / 0.95)
    tmp = out + ".raw.wav"
    import scipy.io.wavfile as wf
    wf.write(tmp, SR, (m * 32767).astype(np.int16))
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-af", "loudnorm=I=-15:TP=-1.5:LRA=11",
          "-ar", "48000", out])
    os.remove(tmp)
    return out
