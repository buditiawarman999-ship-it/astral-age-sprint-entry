"""Build 'Astral Age Sprint' pilot: a 48-second vertical 80s New Age space
magic fantasy video from four original airbrush-style stills in assets/.

Each still gets a slow Ken Burns zoom; scenes crossfade. The soundtrack is
synthesized here (ambient pads, bell arpeggio, soft star-noise swell) so
every sound in the video is original. Output: video.mp4 (1080x1920, H.264
+ AAC) next to this script. Requires ffmpeg/ffprobe and numpy/Pillow.
"""
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = sorted(f for f in os.listdir(os.path.join(HERE, "assets")) if f.endswith(".webp"))
W, H, FPS = 1080, 1920, 30
SCENE_S = 12.5          # seconds per scene before crossfade overlap
FADE_S = 1.0            # crossfade length
SR = 44100


def run(cmd):
    subprocess.run(cmd, check=True)


def prepare_stills():
    """Center-crop each still to 1080x1920 PNGs (upscaled 2x for smooth zoom)."""
    paths = []
    for name in ASSETS:
        im = Image.open(os.path.join(HERE, "assets", name)).convert("RGB")
        scale = max((W * 2) / im.width, (H * 2) / im.height)
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        x = (im.width - W * 2) // 2
        y = (im.height - H * 2) // 2
        im = im.crop((x, y, x + W * 2, y + H * 2))
        out = os.path.join(HERE, f"still_{len(paths)}.png")
        im.save(out)
        paths.append(out)
    return paths


def synth_audio(duration):
    """Original ambient score: slow pads, bell arpeggio, star-noise swell."""
    n = int(duration * SR)
    t = np.arange(n) / SR
    mix = np.zeros((n, 2))
    # Chord progression (A minor add9 -> F maj7 -> C maj9 -> G add9), 12 s each.
    chords = [
        [110.0, 164.81, 220.0, 246.94, 329.63],
        [87.31, 130.81, 174.61, 220.0, 329.63],
        [130.81, 196.0, 261.63, 293.66, 329.63],
        [98.0, 146.83, 196.0, 220.0, 293.66],
    ]
    seg = duration / len(chords)
    for i, chord in enumerate(chords):
        start = int(i * seg * SR)
        length = int(seg * SR) + int(2 * SR)
        tt = np.arange(length) / SR
        env = np.minimum(1.0, tt / 2.0) * np.minimum(1.0, np.maximum(0.0, (length / SR - tt) / 2.0))
        pad = np.zeros(length)
        for f in chord:
            pad += np.sin(2 * np.pi * f * tt) + 0.4 * np.sin(2 * np.pi * f * 2 * tt + 0.7)
        pad = pad / len(chord) * env * 0.16
        end = min(n, start + length)
        mix[start:end, 0] += pad[: end - start]
        mix[start:end, 1] += pad[: end - start] * 0.92
    # Bell arpeggio: pentatonic sparkle, one note every 1.5 s.
    scale_notes = [440.0, 523.25, 587.33, 659.25, 783.99, 880.0]
    rng = np.random.default_rng(7)
    step = 1.5
    for k in range(int(duration / step)):
        f = scale_notes[int(rng.integers(0, len(scale_notes)))] * (2 if k % 5 == 4 else 1)
        start = int(k * step * SR)
        length = int(1.8 * SR)
        tt = np.arange(length) / SR
        bell = (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 2.76 * tt)) * np.exp(-tt * 3.2) * 0.10
        end = min(n, start + length)
        pan = 0.5 + 0.3 * math.sin(k * 1.7)
        mix[start:end, 0] += bell[: end - start] * (1 - pan)
        mix[start:end, 1] += bell[: end - start] * pan
    # Gentle filtered star-noise swell.
    noise = rng.standard_normal(n)
    kernel = np.ones(400) / 400
    noise = np.convolve(noise, kernel, mode="same")
    swell = 0.02 * (0.5 + 0.5 * np.sin(2 * np.pi * t / 16.0))
    mix[:, 0] += noise * swell
    mix[:, 1] += noise * swell
    # Master fade in/out and normalize.
    fade = int(2.0 * SR)
    mix[:fade] *= np.linspace(0, 1, fade)[:, None]
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None]
    mix *= 0.85 / max(1e-9, np.abs(mix).max())
    pcm = (mix * 32767).astype(np.int16)
    path = os.path.join(HERE, "soundtrack.wav")
    import wave
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return path


def main():
    stills = prepare_stills()
    frames = int(SCENE_S * FPS)
    inputs = []
    filters = []
    for i, p in enumerate(stills):
        inputs += ["-loop", "1", "-i", p]
        zoom_in = i % 2 == 0
        z = f"1+0.12*on/{frames}" if zoom_in else f"1.12-0.12*on/{frames}"
        filters.append(
            f"[{i}:v]zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d={frames}:s={W}x{H}:fps={FPS},format=yuv420p[v{i}]"
        )
    # Crossfade chain.
    prev = "v0"
    offset = SCENE_S - FADE_S
    for i in range(1, len(stills)):
        filters.append(f"[{prev}][v{i}]xfade=transition=fade:duration={FADE_S}:offset={offset:.2f}[x{i}]")
        prev = f"x{i}"
        offset += SCENE_S - FADE_S
    duration = SCENE_S * len(stills) - FADE_S * (len(stills) - 1)
    audio = synth_audio(duration)
    out = os.path.join(HERE, "video.mp4")
    run(
        ["ffmpeg", "-y", "-v", "error", *inputs, "-i", audio,
         "-filter_complex", ";".join(filters),
         "-map", f"[{prev}]", "-map", f"{len(stills)}:a",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-c:a", "aac", "-b:a", "160k", "-t", f"{duration:.2f}",
         "-movflags", "+faststart", out]
    )
    for p in stills + [audio]:
        os.remove(p)
    print(out)


if __name__ == "__main__":
    sys.exit(main())
