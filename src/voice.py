"""Narration (free Edge neural Hindi voices) + synthesized horror ambience (rain, wind, night, static, low
drone, thunder, low booms). No music tracks: every sound here is generated with numpy."""
from __future__ import annotations

import asyncio
import os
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
def _tts(texts: list[str], v: dict, tmp: str) -> list[np.ndarray]:
    import edge_tts

    async def one(i, text, sem):
        p = os.path.join(tmp, f"beat_{i:03d}.mp3")
        async with sem:
            for attempt in range(5):
                try:
                    await edge_tts.Communicate(text, v["voice"], rate=v.get("rate", "+0%"),
                                               pitch=v.get("pitch", "+0Hz")).save(p)
                    if os.path.getsize(p) > 1000:
                        return p
                except Exception as e:  # noqa: BLE001
                    print(f"   edge-tts retry {attempt + 1} for beat {i}: {type(e).__name__}")
                await asyncio.sleep(2 + 4 * attempt)
        print(f"   ! edge-tts failed for beat {i}; using espeak-ng (lower quality)")
        p = os.path.join(tmp, f"beat_{i:03d}.wav")
        subprocess.run(["espeak-ng", "-v", "hi", "-s", "135", "-p", "35", "-w", p, text], check=True)
        return p

    async def go():
        sem = asyncio.Semaphore(4)
        return await asyncio.gather(*(one(i, t, sem) for i, t in enumerate(texts)))

    return [_trim(decode(p)) for p in asyncio.run(go())]


def narrate(beats: list[dict], v: dict, tmp: str, lead: float = 0.6, tail: float = 1.6) -> dict:
    """Synthesize every beat, join them with pauses (longer between chapters).
    Returns {"wav": dry voice path, "times": [(start, end) per beat], "total": seconds}."""
    clips = _tts([b["text"] for b in beats], v, tmp)
    parts, times, t = [np.zeros(int(lead * SR), np.float32)], [], lead
    for i, (b, c) in enumerate(zip(beats, clips)):
        times.append((t, t + len(c) / SR))
        parts.append(c)
        t += len(c) / SR
        if i + 1 < len(beats):
            gap = 0.9 if beats[i + 1].get("scene", 0) != b.get("scene", 0) else 0.38
            parts.append(np.zeros(int(gap * SR), np.float32))
            t += gap
    parts.append(np.zeros(int(tail * SR), np.float32))
    x = np.concatenate(parts)
    x /= max(1e-6, np.abs(x).max() / 0.9)
    path = write_wav(os.path.join(tmp, "voice_dry.wav"), x)
    return {"wav": path, "times": times, "total": len(x) / SR}


def retime(nar: dict, tempo: float, tmp: str) -> dict:
    """Speed the narration up/down (pitch kept) by `tempo`; beat times scale with it."""
    if abs(tempo - 1) < 0.005:
        return nar
    out = os.path.join(tmp, "voice_dry_t.wav")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-i", nar["wav"], "-filter:a", f"atempo={tempo:.4f}", out])
    return {"wav": out, "times": [(a / tempo, b / tempo) for a, b in nar["times"]], "total": nar["total"] / tempo}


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
