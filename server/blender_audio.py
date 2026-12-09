"""Generate the 15-second drone + sonar-ping bed for the Blender seamount dive."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "blender_audio.wav"

SR = 48_000
DUR = 15.0
PINGS = (0.4, 5.0, 10.1, 13.7)


def main() -> None:
    n = int(SR * DUR)
    t = np.arange(n) / SR

    drone = (
        0.09 * np.sin(2 * np.pi * 48 * t)
        + 0.035 * np.sin(2 * np.pi * 72 * t)
        + 0.018 * np.sin(2 * np.pi * 96 * t)
    )
    drone *= 0.65 + 0.35 * np.sin(2 * np.pi * 0.04 * t)

    rng = np.random.default_rng(4)
    wash = np.convolve(rng.normal(0, 1, n), np.ones(900) / 900, mode="same") * 0.05

    ping = np.zeros(n)
    for beat in PINGS:
        start = int(beat * SR)
        length = int(1.3 * SR)
        tt = np.arange(length) / SR
        tone = np.sin(2 * np.pi * 760 * tt) * np.exp(-tt * 4.0)
        end = min(n, start + length)
        ping[start:end] += 0.10 * tone[: end - start]
        echo = start + int(0.23 * SR)
        echo_end = min(n, echo + length)
        ping[echo:echo_end] += 0.035 * tone[: echo_end - echo]

    audio = drone + wash + ping
    fade = np.ones(n)
    edge = int(1.0 * SR)
    fade[:edge] = np.linspace(0, 1, edge)
    fade[-edge:] = np.linspace(1, 0, edge)
    audio = np.clip(audio * fade, -0.95, 0.95)

    stereo = (np.stack([audio, audio * 0.97], axis=1) * 32767).astype(np.int16)
    with wave.open(str(OUT), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())

    print(f"wrote {OUT} ({DUR:.0f}s)")


if __name__ == "__main__":
    main()
