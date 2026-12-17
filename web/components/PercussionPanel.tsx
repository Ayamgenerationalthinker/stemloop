"use client";
import { useEffect, useRef, useState } from "react";
import Weave, { Row } from "./Weave";
import { audioCtx, claim, clickBuffer, dl, loadBuffer, release } from "@/lib/audio";

export type Perc = { style: string; label: string; recommended: boolean; bpm: number; bars: number; lanes: Row[] };

export default function PercussionPanel({ items, urls, song }: { items: Perc[]; urls: Record<string, string>; song: string }) {
  const [active, setActive] = useState(items[0]?.style);
  const [playing, setPlaying] = useState(false);
  const [loading, setLoading] = useState(false);
  const [withClick, setWithClick] = useState(true);
  const [step, setStep] = useState<number | null>(null);
  const run = useRef<{ srcs: AudioBufferSourceNode[]; gain: GainNode; t0: number; dur: number; raf: number } | null>(null);
  const item = items.find((i) => i.style === active) ?? items[0];

  const stop = () => {
    const r = run.current;
    if (r) {
      r.srcs.forEach((s) => { try { s.stop(); } catch {} });
      cancelAnimationFrame(r.raf);
    }
    run.current = null;
    setPlaying(false);
    setStep(null);
    release(stop);
  };

  const play = async (style = active) => {
    const url = urls[`perc_${style}`];
    if (!url) return;
    claim(stop);
    setLoading(true);
    const c = audioCtx();
    await c.resume();
    let buf: AudioBuffer;
    try { buf = await loadBuffer(url); } finally { setLoading(false); }
    const it = items.find((i) => i.style === style)!;
    const src = c.createBufferSource();
    src.buffer = buf; src.loop = true; src.connect(c.destination);
    const clk = c.createBufferSource();
    clk.buffer = clickBuffer(c, buf.length, it.bars * 4, 4); clk.loop = true;
    const gain = c.createGain(); gain.gain.value = withClick ? 0.55 : 0;
    clk.connect(gain).connect(c.destination);
    const t0 = c.currentTime + 0.05;
    src.start(t0); clk.start(t0);
    const dur = buf.duration;
    const total = it.bars * 16;
    const tick = () => {
      const pos = ((c.currentTime - t0) % dur + dur) % dur;
      setStep(Math.floor((pos / dur) * total));
      if (run.current) run.current.raf = requestAnimationFrame(tick);
    };
    run.current = { srcs: [src, clk], gain, t0, dur, raf: requestAnimationFrame(tick) };
    setPlaying(true);
  };

  useEffect(() => { if (run.current) run.current.gain.gain.value = withClick ? 0.55 : 0; }, [withClick]);
  useEffect(() => () => stop(), []); // eslint-disable-line react-hooks/exhaustive-deps

  const choose = (style: string) => {
    const was = playing;
    stop();
    setActive(style);
    if (was) play(style);
  };

  if (!item) return null;
  const k = `perc_${item.style}`;
  return (
    <section className="perc">
      <div className="perc-head">
        <h2>Percussion loops</h2>
        <p className="muted">Congas, bells and shakers at {Math.round(item.bpm * 10) / 10} BPM, starting on the song&apos;s first bar. Play along on drums, or run it under the band.</p>
      </div>

      <div className="styles" role="tablist" aria-label="Loop style">
        {items.map((i) => (
          <button key={i.style} role="tab" aria-selected={i.style === item.style}
                  className={`style ${i.style === item.style ? "on" : ""}`} onClick={() => choose(i.style)}>
            {i.label}{i.recommended && <span className="fit">Best fit</span>}
          </button>
        ))}
      </div>

      <div className="stage">
        <Weave rows={item.lanes} step={step} />
        <div className="transport">
          <button className={`big-play ${playing ? "on" : ""}`} onClick={() => (playing ? stop() : play())}
                  disabled={loading} aria-label={playing ? "Stop loop" : "Play loop"}>
            {loading ? <span className="spin" /> : playing ? <svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2" /></svg>
              : <svg viewBox="0 0 24 24"><path d="M8 5.5v13l11-6.5z" /></svg>}
          </button>
          <label className="switch">
            <input type="checkbox" checked={withClick} onChange={(e) => setWithClick(e.target.checked)} />
            <span>Click</span>
          </label>
          <span className="muted small">{item.bars} bars, repeats without a gap</span>
        </div>
      </div>

      <div className="downloads">
        <a className="btn primary" href={dl(urls[k + "_full_mp3"], `${song} - ${item.label} loop full song.mp3`)}>Download full song length</a>
        <a className="btn" href={dl(urls[k + "_full_click_mp3"], `${song} - ${item.label} loop with click.mp3`)}>Full song with click</a>
        <a className="btn" href={dl(urls[k], `${song} - ${item.label} loop ${Math.round(item.bpm)}bpm.wav`)}>2-bar loop (WAV)</a>
      </div>
    </section>
  );
}
