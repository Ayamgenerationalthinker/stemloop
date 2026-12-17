import sys, json, numpy as np
sys.path.insert(0, '.')
from tests.synth import song, SR
from pipeline.audio import save_wav
from pipeline.process import process
bpm = float(sys.argv[1]); jit = float(sys.argv[2]); tag = sys.argv[3]
stems, info = song(bpm=bpm, jitter_ms=jit, wander=float(sys.argv[4]) if len(sys.argv) > 4 else 0)
mix = sum(stems.values())
save_wav(f'/tmp/{tag}_mix.wav', mix)
rep = process(f'/tmp/{tag}_mix.wav', f'/tmp/out_{tag}', stems=stems)
bar = info['bar']
print('true bpm', bpm, 'true first downbeat', info['first_downbeat'])
for k in ('bpm','time_signature','steady_tempo','tempo_drift_ms','first_downbeat','beat_tracker'): print(k, rep[k])
for g in rep['grooves']:
    b = np.interp(g['start_time'], info['starts'], np.arange(len(info['starts'])))
    sec = 'verse' if round(b) in info['verse_bars'] else 'chorus' if round(b) in info['chorus_bars'] else 'other'
    print(g['name'], 'bars', g['bars'], 'start bar %.2f'%b, sec, 'fill-included', any(round(b)+i in info['fill_bars'] for i in range(g['bars'])), 'conf', g['confidence'], 'seam', g['seam_match'], 'occ', g['occurrences'])
print('warnings', rep['warnings']); print('time', rep['processing_seconds'])
