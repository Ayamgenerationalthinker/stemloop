"use client";
import { useEffect, useRef, useState } from "react";
import { audioCtx, claim, clickBuffer, dl, loadBuffer, release } from "@/lib/audio";

type Props = {
  title: string; subtitle: string; drumsUrl?: string; drumsBassUrl?: string;
  bars: number; beatsPerBar: number; bpm: number;
  downloads: { label: string; url?: string; name: string }[];
};

// Plays a recorded loop seamlessly (Web Audio), with an optional click and bass.
export default function LoopPlayer(p: Props) {
  const [playing, setPlaying] = useState(false);
  const [loading, setLoading] = useState(false);
  const [withClick, setWithClick] = useState(true);
  const [withBass, setWithBass] = useState(false);
  const nodes = useRef<{ src: AudioBufferSourceNode[]; gain: GainNode } | null>(null);

  const stop = () => {
    nodes.current?.src.forEach((s) => { try { s.stop(); } catch {} });
    nodes.current = null;
    setPlaying(false);
    release(stop);
  };

  const play = async (bass = withBass) => {
    const url = bass && p.drumsBassUrl ? p.drumsBassUrl : p.drumsUrl;
    if (!url) return;
    claim(stop);
    setLoading(true);
    const c = audioCtx();
    await c.resume();
    let buf: AudioBuffer;
    try { buf = await loadBuffer(url); } finally { setLoading(false); }
    const s = c.createBufferSource(); s.buffer = buf; s.loop = true; s.connect(c.destination);
    const k = c.createBufferSource(); k.buffer = clickBuffer(c, buf.length, p.bars * p.beatsPerBar, p.beatsPerBar); k.loop = true;
    const gain = c.createGain(); gain.gain.value = withClick ? 0.55 : 0;
    k.connect(gain).connect(c.destination);
    const at = c.currentTime + 0.05;
    s.start(at); k.start(at);
    nodes.current = { src: [s, k], gain };
    setPlaying(true);
  };

  useEffect(() => { if (nodes.current) nodes.current.gain.gain.value = withClick ? 0.55 : 0; }, [withClick]);
  useEffect(() => () => stop(), []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="loop-player">
      <button className={`mini-play ${playing ? "on" : ""}`} onClick={() => (playing ? stop() : play())} disabled={loading}
              aria-label={playing ? `Stop ${p.title}` : `Play ${p.title}`}>
        {loading ? <span className="spin" /> : playing ? <svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2" /></svg>
          : <svg viewBox="0 0 24 24"><path d="M8 5.5v13l11-6.5z" /></svg>}
      </button>
      <div className="stem-body">
        <div className="stem-title">{p.title} <span className="muted small">{p.subtitle}</span></div>
        <div className="toggles">
          <label className="switch"><input type="checkbox" checked={withClick} onChange={(e) => setWithClick(e.target.checked)} /><span>Click</span></label>
          {p.drumsBassUrl && (
            <label className="switch"><input type="checkbox" checked={withBass}
              onChange={(e) => { setWithBass(e.target.checked); if (playing) { stop(); play(e.target.checked); } }} /><span>Add bass</span></label>
          )}
        </div>
      </div>
      <div className="stem-dl">
        {p.downloads.filter((d) => d.url).map((d) => <a key={d.label} className="btn small" href={dl(d.url, d.name)}>{d.label}</a>)}
      </div>
    </div>
  );
}
