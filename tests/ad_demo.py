"""Demo songs for screenshots: every part present, real chord progressions, a melody line.

python3 tests/ad_demo.py  -> serves the site on :8765 with these songs as the 'separated' parts.
Upload a file named after one of the DEMOS titles (the mix is written to /tmp/ad/<title>.wav).
"""
import sys, threading, time
from pathlib import Path
sys.path.insert(0, ".")
import numpy as np
from tests.synth import SOUNDS, ONE_DROP, STEPPERS, FILL

SR = 44100
NOTES = {"C": 0, "C#": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}
DEMOS = {
    # title: (bpm, chord progression as (root, minor), bars per chord)
    "Sunday Praise Medley": (92, [("G", 0), ("D", 0), ("E", 1), ("C", 0)], 1),
    "Highlife Groove": (118, [("C", 0), ("F", 0), ("G", 0), ("C", 0), ("A", 1), ("F", 0), ("G", 0), ("C", 0)], 1),
    "Worship Night (Live)": (72, [("D", 0), ("A", 0), ("B", 1), ("G", 0)], 2),
    "Acoustic Session": (100, [("A", 1), ("F", 0), ("C", 0), ("G", 0)], 1),
}


def hz(semi, octave):  # semitone above C, octave (C4 = 261.6)
    return 261.63 * 2 ** ((semi + 12 * (octave - 4)) / 12)


def tone(f, d, harmonics=(1, 0.5, 0.25), decay=1.5, vib=0.0):
    t = np.arange(int(SR * d)) / SR
    ph = 2 * np.pi * f * t + (vib * np.sin(2 * np.pi * 5.5 * t) if vib else 0)
    y = sum(a * np.sin(ph * (k + 1)) for k, a in enumerate(harmonics))
    env = np.minimum(1, t / 0.01) * (np.exp(-t * decay) if decay else 1.0)
    return y * env


def add(buf, x, at):
    s = int(at * SR)
    if s >= len(buf):
        return
    buf[s:s + len(x)] += x[: len(buf) - s]


def demo(title, minutes=3.4, seed=3):
    bpm, prog, per = DEMOS[title]
    rng = np.random.default_rng(seed)
    beat = 60 / bpm
    bar = 4 * beat
    n_bars = int(minutes * 60 / bar)
    total = int((n_bars * bar + 2) * SR)
    P = {k: np.zeros(total) for k in ("drums", "bass", "piano", "guitar", "other", "vocals")}
    t0 = 0.5
    for b in range(n_bars):
        tb = t0 + b * bar
        root, minor = prog[(b // per) % len(prog)]
        r = NOTES[root]
        triad = [r, r + (3 if minor else 4), r + 7]
        section = "intro" if b < 4 else ("chorus" if (b // 8) % 2 else "verse")
        # drums (none in the intro)
        if section != "intro":
            pat = FILL if b % 8 == 7 else (STEPPERS if section == "chorus" else ONE_DROP)
            for step, s in pat:
                add(P["drums"], SOUNDS[s]() * 0.8, tb + step * bar / 16)
        # bass: root on 1 and 3, fifth on the "and" of 4
        for at, semi in ((0, r), (2 * beat, r), (3.5 * beat, r + 7)):
            add(P["bass"], 0.45 * tone(hz(semi % 12, 2), beat * 1.4, (1, 0.3), 2.5), tb + at)
        # piano: chord on 1 and 3
        for at in (0, 2 * beat):
            add(P["piano"], sum(0.09 * tone(hz(n % 12, 4), beat * 2, (1, 0.4, 0.2, 0.1), 2.2) for n in triad), tb + at)
        # guitar: offbeat strums from the verse on
        if section != "intro":
            for k in range(4):
                add(P["guitar"], sum(0.05 * tone(hz(n % 12, 3) * (1 + 0.002 * i), beat * 0.45, (1, 0.7, 0.5, 0.3, 0.2), 7)
                                     for i, n in enumerate(triad + [r + 12])), tb + (k + 0.5) * beat)
        # pad (other instruments): held chord, chorus only
        if section == "chorus":
            add(P["other"], sum(0.035 * tone(hz(n % 12, 5), bar, (1, 0.2), 0.3) for n in triad), tb)
        # vocals: phrases of chord tones, two bars on, two bars off, from bar 4
        if b >= 4 and (b // 2) % 2 == 0:
            notes = rng.choice(triad + [r + 2, r + 9], size=6)
            for k, n in enumerate(notes):
                d = beat * (1.2 if k % 3 else 0.8)
                add(P["vocals"], 0.22 * tone(hz(n % 12, 4), d, (1, 0.35, 0.15), 0.6, vib=0.25), tb + k * beat * 1.3)
    st2 = lambda x: np.stack([x, x * 0.98]).astype(np.float32)
    stems = {k: st2(v) for k, v in P.items()}
    stems["instrumental"] = sum(v for k, v in stems.items() if k != "vocals")
    mix = sum(v for k, v in stems.items() if k != "instrumental")
    peak = np.abs(mix).max()
    stems = {k: v / peak * 0.9 for k, v in stems.items()}
    return stems, mix / peak * 0.9


if __name__ == "__main__":
    import uvicorn
    from backend.webapp import create_app, run_job, run_render
    from backend.accounts import Accounts
    from pipeline.process import process
    from pipeline.audio import save_wav
    from tests.dev_server import FakePaystack

    Path("/tmp/ad").mkdir(exist_ok=True)
    built = {}
    for title in DEMOS:
        stems, mix = demo(title)
        save_wav(f"/tmp/ad/{title}.wav", mix)
        built[title] = stems
    store, data = {}, "/tmp/ad_data"

    def spawn(jid):
        title = Path(store[jid]["filename"]).stem

        def fn(src, out, prog):
            for pct, stage in ((8, "separating"), (22, "separating"), (38, "separating"), (46, "separating")):
                prog(stage, pct); time.sleep(float(__import__("os").environ.get("AD_SLOW", "0")))
            st = dict(built.get(title, next(iter(built.values()))))
            if (store.get(jid) or {}).get("tier") == "basic":
                st["_basic"] = True
                return process(src, out, stems=st, quality="basic", progress=prog)
            return process(src, out, stems=st, progress=prog)
        threading.Thread(target=run_job, args=(data, store, jid, fn), daemon=True).start()

    def spawn_render(kind, job_id, params):
        threading.Thread(target=run_render, args=(data, store, kind, job_id, params), daemon=True).start()

    import os
    if os.environ.get("AD_FAKE_VOICES"):           # UI checks only: a quick stand-in for the lead/backing model
        import soundfile as sf
        from backend import render

        def fake(wav, folder):
            v, sr = sf.read(str(wav), dtype="float32")
            sf.write(str(folder / "l.wav"), v * 0.7, sr); sf.write(str(folder / "b.wav"), v * 0.3, sr)
            return folder / "l.wav", folder / "b.wav"
        render._karaoke = fake
    app = create_app(data, store, spawn, site_dir="app/dist", daily_limit=50, accounts=Accounts({}),
                     paystack=FakePaystack(), spawn_render=spawn_render)
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="warning")
