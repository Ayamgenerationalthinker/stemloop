"use client";
import { useEffect, useRef, useState } from "react";
import { claim, dl, fmtTime, release } from "@/lib/audio";

type Props = { title: string; note?: string; src?: string; downloads: { label: string; url?: string; name: string }[]; featured?: boolean };

export default function StemRow({ title, note, src, downloads, featured }: Props) {
  const audio = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [t, setT] = useState(0);
  const [d, setD] = useState(0);

  const stop = () => { audio.current?.pause(); };
  useEffect(() => () => { audio.current?.pause(); release(stop); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = () => {
    if (!src) return;
    if (!audio.current) {
      const a = new Audio(src);
      a.preload = "auto";
      a.ontimeupdate = () => setT(a.currentTime);
      a.onloadedmetadata = () => setD(a.duration);
      a.onplay = () => setPlaying(true);
      a.onpause = () => { setPlaying(false); release(stop); };
      a.onended = () => { setPlaying(false); setT(0); };
      audio.current = a;
    }
    if (playing) { audio.current.pause(); return; }
    claim(stop);
    audio.current.play();
  };

  const seek = (e: React.MouseEvent<HTMLDivElement> | React.KeyboardEvent<HTMLDivElement>) => {
    const a = audio.current;
    if (!a || !d) return;
    if ("key" in e) {
      if (e.key === "ArrowRight") a.currentTime = Math.min(d, a.currentTime + 5);
      if (e.key === "ArrowLeft") a.currentTime = Math.max(0, a.currentTime - 5);
      return;
    }
    const r = e.currentTarget.getBoundingClientRect();
    a.currentTime = ((e.clientX - r.left) / r.width) * d;
  };

  return (
    <div className={`stem ${featured ? "featured" : ""}`}>
      <button className={`mini-play ${playing ? "on" : ""}`} onClick={toggle} aria-label={`${playing ? "Pause" : "Play"} ${title}`}>
        {playing ? <svg viewBox="0 0 24 24"><rect x="6" y="5" width="4" height="14" rx="1" /><rect x="14" y="5" width="4" height="14" rx="1" /></svg>
          : <svg viewBox="0 0 24 24"><path d="M8 5.5v13l11-6.5z" /></svg>}
      </button>
      <div className="stem-body">
        <div className="stem-title">{title}{note && <span className="muted small"> {note}</span>}</div>
        <div className="track" role="slider" tabIndex={0} aria-label={`Position in ${title}`}
             aria-valuemin={0} aria-valuemax={Math.round(d)} aria-valuenow={Math.round(t)}
             onClick={seek} onKeyDown={seek}>
          <div className="track-fill" style={{ width: d ? `${(t / d) * 100}%` : "0%" }} />
        </div>
        <div className="stem-meta muted small">{d ? `${fmtTime(t)} / ${fmtTime(d)}` : "Tap play to listen"}</div>
      </div>
      <div className="stem-dl">
        {downloads.filter((x) => x.url).map((x) => (
          <a key={x.label} className="btn small" href={dl(x.url, x.name)}>{x.label}</a>
        ))}
      </div>
    </div>
  );
}
