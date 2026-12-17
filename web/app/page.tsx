"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import Weave, { Row } from "@/components/Weave";
import PercussionPanel, { Perc } from "@/components/PercussionPanel";
import StemRow from "@/components/StemRow";
import LoopPlayer from "@/components/LoopPlayer";

type Groove = { name: string; bars: number; start_time: number; occurrences: number; confidence: number; bpm: number };
type Report = {
  bpm: number; bpm_half: number; bpm_double: number; time_signature: string; steady_tempo: boolean;
  duration_seconds: number; grooves: Groove[]; warnings: string[]; percussion?: Perc[];
  stem_levels: Record<string, number>; files: Record<string, string>;
};
type Job = { status: string; stage?: string; progress: number; error?: string; report?: Report; filename: string; urls: Record<string, string> };

const STEMS: { key: string; title: string; featured?: boolean }[] = [
  { key: "vocals", title: "Vocals only", featured: true },
  { key: "instrumental", title: "Instrumental, no vocals", featured: true },
  { key: "drums", title: "Drums" },
  { key: "bass", title: "Bass" },
  { key: "piano", title: "Keys" },
  { key: "guitar", title: "Guitar" },
  { key: "other", title: "Pads, strings and horns" },
];

// Shown in the hero before anything is uploaded: a real Ghana praise loop pattern.
const DEMO: Row[] = [
  { name: "Bell", family: "bell", steps: "X..x..x...x.x...X..x..x...x.x...".split("").map(c => ({ ".": 0, o: 1, x: 2, X: 3 } as any)[c]) },
  { name: "Shaker", family: "shaker", steps: "Xoxo".repeat(8).split("").map(c => ({ ".": 0, o: 1, x: 2, X: 3 } as any)[c]) },
  { name: "Claps", family: "clap", steps: "....X.......X...".repeat(2).split("").map(c => ({ ".": 0, o: 1, x: 2, X: 3 } as any)[c]) },
  { name: "Conga", family: "drum", steps: "o.o.X...o.o.X.X.o.o.X...o.o.x.XX".split("").map(c => ({ ".": 0, o: 1, x: 2, X: 3 } as any)[c]) },
];

const STAGES = [
  { label: "Upload", match: ["uploading"] },
  { label: "Separate the instruments", match: ["waiting for a GPU", "starting", "loading", "separating stems"] },
  { label: "Find tempo and bars", match: ["analysing rhythm", "finding the groove", "making click tracks"] },
  { label: "Build percussion loops", match: ["building percussion loops", "uploading results"] },
];

const base = (f: string) => f.replace(/\.[^.]+$/, "").replace(/[^\p{L}\p{N} ._-]/gu, "").trim() || "song";
const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function Home() {
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<Job | null>(null);
  const [upload, setUpload] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [drag, setDrag] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const id = new URLSearchParams(location.search).get("job");
    if (id) setJobId(id);
  }, []);

  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    const tick = async () => {
      const r = await fetch(`/api/jobs/${jobId}`).catch(() => null);
      if (r?.ok) {
        const j: Job = await r.json();
        if (!stop) setJob(j);
        if (["done", "error", "deleted"].includes(j.status)) return;
      } else if (r && r.status === 404) {
        if (!stop) setError("This link has no song attached. Upload one to start.");
        return;
      }
      if (!stop) setTimeout(tick, 2000);
    };
    tick();
    return () => { stop = true; };
  }, [jobId]);

  const start = useCallback(async (file: File) => {
    setError(null); setJob(null);
    if (file.size > 50 * 1024 * 1024) return setError("That file is over 50 MB. Use an MP3 or a shorter file.");
    setUpload(0);
    const res = await new Promise<{ status: number; body: any }>((resolve) => {
      const form = new FormData();
      form.append("file", file);
      const x = new XMLHttpRequest();
      x.open("POST", "/api/jobs");
      x.upload.onprogress = (e) => e.lengthComputable && setUpload(Math.round((e.loaded / e.total) * 100));
      x.onload = () => { let body: any = {}; try { body = JSON.parse(x.responseText); } catch {} resolve({ status: x.status, body }); };
      x.onerror = () => resolve({ status: 0, body: {} });
      x.send(form);
    });
    setUpload(null);
    if (res.status === 0) return setError("The upload stopped. Check your connection and try again.");
    if (res.status < 200 || res.status >= 300) return setError(res.body.detail || "The upload didn't go through. Try again.");
    history.replaceState(null, "", `?job=${res.body.jobId}`);
    setJobId(res.body.jobId);
  }, []);

  const pick = (files: FileList | null) => files?.[0] && start(files[0]);
  const reset = () => { setJobId(null); setJob(null); setError(null); history.replaceState(null, "", "/"); };

  const r = job?.report;
  const u = job?.urls || {};
  const name = base(job?.filename || "song");
  const working = upload !== null || (!!job && !["done", "error", "deleted"].includes(job.status));
  const stageIdx = upload !== null ? 0 : Math.max(0, STAGES.findIndex((s) => s.match.includes(job?.stage || "")));
  const pct = upload !== null ? upload : job?.progress ?? 0;

  return (
    <main>
      <header className="top">
        <a href="/" className="brand" onClick={(e) => { e.preventDefault(); reset(); }}>StemLoop</a>
      </header>

      {!jobId && upload === null && (
        <section className="hero">
          <h1>Stems and percussion loops from any song.</h1>
          <p className="lede">Upload a song. You get the voice and every instrument separated, plus congas, bells and shakers locked to the song&apos;s tempo, as long as the song.</p>

          <div className={`drop ${drag ? "drag" : ""}`} role="button" tabIndex={0}
               onClick={() => input.current?.click()}
               onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
               onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
               onDragLeave={() => setDrag(false)}
               onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files); }}>
            <span className="btn primary large">Choose a song</span>
            <span className="muted">or drop it here. MP3, WAV, M4A or FLAC, up to 50 MB.</span>
            <input ref={input} type="file" accept="audio/*,.mp3,.wav,.m4a,.flac,.ogg" hidden onChange={(e) => pick(e.target.files)} />
          </div>

          <figure className="hero-weave">
            <Weave rows={DEMO} step={null} />
            <figcaption className="muted small">A Ghana praise loop, two bars. Every song gets loops like this in three styles: Ghana Praise, Gospel Highlife and Reggae.</figcaption>
          </figure>
        </section>
      )}

      {error && <div className="note error">{error} <button className="link" onClick={reset}>Start again</button></div>}

      {working && (
        <section className="working" aria-live="polite">
          <h2>{job?.filename || "Uploading your song"}</h2>
          <ol className="stages">
            {STAGES.map((s, i) => (
              <li key={s.label} className={i < stageIdx ? "done" : i === stageIdx ? "now" : ""}>
                <span className="dot" />{s.label}{i === stageIdx && <span className="pct">{pct}%</span>}
              </li>
            ))}
          </ol>
          <div className="bar"><div style={{ width: `${pct}%` }} /></div>
          <p className="muted small">A song takes about 5 minutes. Keep this page open, or copy the link and come back later.</p>
        </section>
      )}

      {job?.status === "error" && <div className="note error">{job.error} <button className="link" onClick={reset}>Try another song</button></div>}
      {job?.status === "deleted" && <div className="note">Results are kept for 7 days and these have been removed. <button className="link" onClick={reset}>Upload the song again</button></div>}

      {job?.status === "done" && r && (
        <div className="results">
          <section className="song">
            <h1 className="song-title">{name}</h1>
            <p className="song-facts">
              <strong>{Math.round(r.bpm * 10) / 10} BPM</strong> in {r.time_signature}, {r.steady_tempo ? "steady tempo" : "live tempo that moves"}, {fmt(r.duration_seconds)} long.
              <span className="muted"> If it feels like double or half time: {Math.round(r.bpm_double)} or {Math.round(r.bpm_half)} BPM.</span>
            </p>
            {r.warnings.map((w) => <div key={w} className="note">{w}</div>)}
          </section>

          {r.percussion && r.percussion.length > 0 && <PercussionPanel items={r.percussion} urls={u} song={name} />}

          <section>
            <h2>Stems</h2>
            <div className="stem-list">
            {STEMS.filter((s) => u[`stem_${s.key}`]).map((s) => (
              <StemRow key={s.key} title={s.title} featured={s.featured}
                note={!s.featured && (r.stem_levels[s.key] ?? 1) < 0.05 ? "barely used in this song" : undefined}
                src={u[`stem_${s.key}_mp3`]}
                downloads={[
                  { label: "MP3", url: u[`stem_${s.key}_mp3`], name: `${name} - ${s.title}.mp3` },
                  { label: "FLAC", url: u[`stem_${s.key}`], name: `${name} - ${s.title}.flac` },
                ]} />
            ))}
            <StemRow title="Click for the whole song" src={u.click_song_mp3}
              downloads={[{ label: "MP3", url: u.click_song_mp3, name: `${name} - click.mp3` },
                          { label: "FLAC", url: u.click_song, name: `${name} - click.flac` }]} />
            </div>
          </section>

          {r.grooves.length > 0 && (
            <section className="groove">
              <h2>The song&apos;s own drum groove</h2>
              <p className="muted">Cut from the recorded drums, two bars from {fmt(r.grooves[0].start_time)}, for practice or to study the pattern.</p>
              <LoopPlayer
                title="Recorded drum groove" subtitle={`${r.grooves[0].bars} bars at ${Math.round(r.grooves[0].bpm * 10) / 10} BPM`}
                drumsUrl={u.loop_main} drumsBassUrl={u.loop_main_drums_bass}
                bars={r.grooves[0].bars} beatsPerBar={4} bpm={r.grooves[0].bpm}
                downloads={[
                  { label: "Loop WAV", url: u.loop_main, name: `${name} - drum groove.wav` },
                  { label: "Full song length", url: u.loop_main_full_song_mp3, name: `${name} - drum groove full song.mp3` },
                  { label: "Play-along with count-in", url: u.loop_main_play_along_mp3, name: `${name} - drum groove play along.mp3` },
                ]} />
            </section>
          )}

          <footer className="end">
            <p className="muted small">Files are kept for 7 days. This page&apos;s link brings you back to them.</p>
            <button className="btn" onClick={reset}>Upload another song</button>
          </footer>
        </div>
      )}
    </main>
  );
}
