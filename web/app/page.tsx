"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import LoopPlayer from "../components/LoopPlayer";

type Groove = { name: string; bars: number; start_time: number; occurrences: number; confidence: number; bpm: number; length_seconds: number };
type Report = {
  bpm: number; bpm_half: number; bpm_double: number; time_signature: string; steady_tempo: boolean;
  first_downbeat: number; duration_seconds: number; grooves: Groove[]; warnings: string[];
  stem_levels: Record<string, number>; files: Record<string, string>;
};
type Job = { status: string; stage?: string; progress: number; error?: string; report?: Report; filename: string; urls: Record<string, string> };

const STEMS = [
  ["vocals", "Vocals only (no instruments)"], ["instrumental", "Instrumental (everything except the voice)"], ["drums", "Drums"], ["bass", "Bass"], ["piano", "Keys / piano"], ["guitar", "Guitar"], ["other", "Other (pads, strings, horns…)"],
] as const;

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const base = (f: string) => f.replace(/\.[^.]+$/, "").replace(/[^\p{L}\p{N} ._-]/gu, "").trim() || "song";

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

  // poll the job until it finishes
  useEffect(() => {
    if (!jobId) return;
    let stop = false;
    const tick = async () => {
      const r = await fetch(`/api/jobs/${jobId}`).catch(() => null);
      if (r?.ok) {
        const j: Job = await r.json();
        if (!stop) setJob(j);
        if (j.status === "done" || j.status === "error" || j.status === "deleted") return;
      }
      if (!stop) setTimeout(tick, 2000);
    };
    tick();
    return () => { stop = true; };
  }, [jobId]);

  const start = useCallback(async (file: File) => {
    setError(null); setJob(null);
    if (file.size > 50 * 1024 * 1024) return setError("Files must be 50 MB or smaller.");

    // upload straight to the server, with a progress bar; the server starts processing
    setUpload(0);
    const res = await new Promise<{ status: number; body: any }>((resolve) => {
      const form = new FormData();
      form.append("file", file);
      const x = new XMLHttpRequest();
      x.open("POST", "/api/jobs");
      x.upload.onprogress = (e) => e.lengthComputable && setUpload(Math.round((e.loaded / e.total) * 100));
      x.onload = () => {
        let body: any = {};
        try { body = JSON.parse(x.responseText); } catch {}
        resolve({ status: x.status, body });
      };
      x.onerror = () => resolve({ status: 0, body: {} });
      x.send(form);
    });
    setUpload(null);
    if (res.status === 0) return setError("The upload failed. Check your connection and try again.");
    if (res.status < 200 || res.status >= 300) return setError(res.body.detail || "Something went wrong.");
    history.replaceState(null, "", `?job=${res.body.jobId}`);
    setJobId(res.body.jobId);
  }, []);

  const pick = (files: FileList | null) => files?.[0] && start(files[0]);
  const reset = () => { setJobId(null); setJob(null); setError(null); history.replaceState(null, "", "/"); };

  const r = job?.report;
  const u = job?.urls || {};
  const name = base(job?.filename || "song");
  const busy = upload !== null || (job && !["done", "error", "deleted"].includes(job.status));

  return (
    <main>
      <header>
        <div className="logo">Stem<span>Loop</span></div>
        <p className="muted">Upload a song. Get every instrument on its own, the song&apos;s own drum loop, and a click that locks to it.</p>
      </header>

      {!jobId && upload === null && (
        <div className={`drop ${drag ? "drag" : ""}`}
             onClick={() => input.current?.click()}
             onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
             onDragLeave={() => setDrag(false)}
             onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files); }}>
          <div className="big">Drop a song here</div>
          <div className="muted">or tap to choose · MP3, WAV, M4A, FLAC · up to 50 MB</div>
          <input ref={input} type="file" accept="audio/*,.mp3,.wav,.m4a,.flac,.ogg" hidden onChange={(e) => pick(e.target.files)} />
        </div>
      )}

      {error && <div className="alert error">{error} <button className="link" onClick={reset}>Start over</button></div>}

      {busy && (
        <div className="card progress">
          <div className="row"><strong>{upload !== null ? "Uploading" : job?.stage || "Starting"}</strong>
            <span>{upload !== null ? upload : job?.progress ?? 0}%</span></div>
          <div className="bar"><div style={{ width: `${upload !== null ? upload : job?.progress ?? 0}%` }} /></div>
          <p className="muted small">Separating a song takes about a minute. You can leave this page open, or keep the link and come back.</p>
        </div>
      )}

      {job?.status === "error" && <div className="alert error">{job.error} <button className="link" onClick={reset}>Try another song</button></div>}
      {job?.status === "deleted" && <div className="alert">These results have expired. <button className="link" onClick={reset}>Upload again</button></div>}

      {job?.status === "done" && r && (
        <>
          <section className="summary card">
            <div><span className="label">Song</span><strong>{job.filename}</strong></div>
            <div><span className="label">Tempo</span><strong>{Math.round(r.bpm * 10) / 10} BPM</strong>
              <span className="muted small">or {Math.round(r.bpm_half)} / {Math.round(r.bpm_double)}</span></div>
            <div><span className="label">Time</span><strong>{r.time_signature}</strong></div>
            <div><span className="label">Feel</span><strong>{r.steady_tempo ? "Steady tempo" : "Live (tempo moves)"}</strong></div>
            <div><span className="label">Length</span><strong>{fmt(r.duration_seconds)}</strong></div>
          </section>

          {r.warnings.map((w) => <div key={w} className="alert">{w}</div>)}

          {r.grooves.length > 0 && <h2>Drum loops from this song</h2>}
          <div className="grid">
            {r.grooves.map((g, i) => (
              <LoopPlayer key={g.name}
                title={i === 0 ? "Main groove" : `Groove ${String.fromCharCode(65 + i)}`}
                subtitle={`${g.bars} bars · ${Math.round(g.bpm * 10) / 10} BPM · from ${fmt(g.start_time)} · heard about ${g.occurrences}× in the song`}
                drumsUrl={u[`loop_${g.name}`]} drumsBassUrl={u[`loop_${g.name}_drums_bass`]}
                bars={g.bars} beatsPerBar={r.time_signature === "6/8" ? 2 : parseInt(r.time_signature)} bpm={g.bpm}
                downloads={[
                  { label: "Loop WAV", url: u[`loop_${g.name}`], name: `${name} - ${g.name} loop.wav` },
                  { label: "Drums + bass WAV", url: u[`loop_${g.name}_drums_bass`], name: `${name} - ${g.name} loop drums bass.wav` },
                  { label: "Play-along with count-in", url: u[`loop_${g.name}_play_along`], name: `${name} - ${g.name} play along.wav` },
                  { label: "Full song length", url: u[`loop_${g.name}_full_song_mp3`], name: `${name} - ${g.name} loop full song.mp3` },
                  { label: "Full song + click", url: u[`loop_${g.name}_full_song_click_mp3`], name: `${name} - ${g.name} loop full song click.mp3` },
                  { label: "Full song FLAC", url: u[`loop_${g.name}_full_song`], name: `${name} - ${g.name} loop full song.flac` },
                ]} />
            ))}
          </div>

          <h2>Stems</h2>
          <div className="stems">
            {STEMS.filter(([k]) => u[`stem_${k}`]).map(([k, label]) => (
              <div key={k} className="card stem">
                <div className="stem-name">{label}
                  {k !== "instrumental" && (r.stem_levels[k] ?? 1) < 0.05 && <span className="muted small"> · almost silent in this song</span>}</div>
                <audio controls preload="none" src={u[`stem_${k}_mp3`]} />
                <div className="downloads">
                  <a className="chip" href={`${u[`stem_${k}`]}&download=${encodeURIComponent(`${name} - ${k}.flac`)}`}>FLAC</a>
                  <a className="chip" href={`${u[`stem_${k}_mp3`]}&download=${encodeURIComponent(`${name} - ${k}.mp3`)}`}>MP3</a>
                </div>
              </div>
            ))}
          </div>

          <h2>Click</h2>
          <div className="card stem">
            <div className="stem-name">Click for the whole song <span className="muted small">· lines up with the original from 0:00</span></div>
            <audio controls preload="none" src={u.click_song_mp3} />
            <div className="downloads">
              <a className="chip" href={`${u.click_song}&download=${encodeURIComponent(`${name} - click.flac`)}`}>FLAC</a>
              {u.click_loop && <a className="chip" href={`${u.click_loop}&download=${encodeURIComponent(`${name} - loop click.wav`)}`}>Loop-length click WAV</a>}
            </div>
          </div>

          <p className="muted small center">Files are kept for 7 days. <button className="link" onClick={reset}>Process another song</button></p>
        </>
      )}
    </main>
  );
}
