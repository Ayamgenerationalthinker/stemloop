"use client";
import { useEffect, useRef, useState } from "react";

type Props = {
  title: string;
  subtitle: string;
  drumsUrl?: string;
  drumsBassUrl?: string;
  bars: number;
  beatsPerBar: number;
  bpm: number;
  downloads: { label: string; url?: string; name: string }[];
};

let ctx: AudioContext | null = null;
const audioCtx = () => (ctx ??= new AudioContext());
const cache = new Map<string, Promise<AudioBuffer>>();
function load(url: string) {
  if (!cache.has(url)) {
    cache.set(url, fetch(url).then((r) => r.arrayBuffer()).then((b) => audioCtx().decodeAudioData(b)));
  }
  return cache.get(url)!;
}

// Click with the same length as the loop, so both repeat together sample-exactly.
function clickBuffer(c: AudioContext, length: number, bars: number, beatsPerBar: number) {
  const buf = c.createBuffer(1, length, c.sampleRate);
  const d = buf.getChannelData(0);
  const beats = bars * beatsPerBar;
  for (let i = 0; i < beats; i++) {
    const start = Math.round((i * length) / beats);
    const f = i % beatsPerBar === 0 ? 2000 : 1200;
    const g = i % beatsPerBar === 0 ? 0.9 : 0.6;
    for (let n = 0; n < c.sampleRate * 0.035 && start + n < length; n++) {
      const t = n / c.sampleRate;
      d[start + n] += g * Math.exp(-t * 90) * Math.sin(2 * Math.PI * f * t);
    }
  }
  return buf;
}

export default function LoopPlayer(p: Props) {
  const [playing, setPlaying] = useState(false);
  const [loading, setLoading] = useState(false);
  const [withClick, setWithClick] = useState(true);
  const [withBass, setWithBass] = useState(false);
  const nodes = useRef<{ src: AudioBufferSourceNode[]; clickGain?: GainNode } | null>(null);

  const stop = () => {
    nodes.current?.src.forEach((s) => { try { s.stop(); } catch {} });
    nodes.current = null;
    setPlaying(false);
  };

  const play = async () => {
    const url = withBass && p.drumsBassUrl ? p.drumsBassUrl : p.drumsUrl;
    if (!url) return;
    setLoading(true);
    const c = audioCtx();
    await c.resume();
    const buf = await load(url).finally(() => setLoading(false));
    const loopSrc = c.createBufferSource();
    loopSrc.buffer = buf;
    loopSrc.loop = true;
    loopSrc.connect(c.destination);
    const clk = c.createBufferSource();
    clk.buffer = clickBuffer(c, buf.length, p.bars, p.beatsPerBar);
    clk.loop = true;
    const gain = c.createGain();
    gain.gain.value = withClick ? 0.6 : 0;
    clk.connect(gain).connect(c.destination);
    const at = c.currentTime + 0.05;
    loopSrc.start(at);
    clk.start(at);
    nodes.current = { src: [loopSrc, clk], clickGain: gain };
    setPlaying(true);
  };

  useEffect(() => {
    if (nodes.current?.clickGain) nodes.current.clickGain.gain.value = withClick ? 0.6 : 0;
  }, [withClick]);
  useEffect(() => () => stop(), []);
  useEffect(() => { if (playing) { stop(); play(); } }, [withBass]); // eslint-disable-line

  return (
    <div className="card loop">
      <div className="loop-head">
        <button className={`play ${playing ? "on" : ""}`} onClick={playing ? stop : play} disabled={loading}
                aria-label={playing ? "Stop" : "Play loop"}>
          {loading ? "…" : playing ? "■" : "▶"}
        </button>
        <div>
          <h3>{p.title}</h3>
          <p className="muted">{p.subtitle}</p>
        </div>
      </div>
      <div className="toggles">
        <label><input type="checkbox" checked={withClick} onChange={(e) => setWithClick(e.target.checked)} /> Click</label>
        {p.drumsBassUrl && (
          <label><input type="checkbox" checked={withBass} onChange={(e) => setWithBass(e.target.checked)} /> Add bass</label>
        )}
      </div>
      <div className="downloads">
        {p.downloads.filter((d) => d.url).map((d) => (
          <a key={d.label} className="chip" href={`${d.url}&download=${encodeURIComponent(d.name)}`}>{d.label}</a>
        ))}
      </div>
    </div>
  );
}
