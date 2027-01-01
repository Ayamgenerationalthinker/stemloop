import { Platform } from "react-native";

// StemLoop backend (Modal). The web version is served by the backend itself, so it uses
// its own address; the phone apps call the backend directly.
const PROD = "https://princefiebor10--stemloop-web.us-east.modal.run";
export const API = Platform.OS === "web" && typeof window !== "undefined" ? window.location.origin : PROD;

export type Report = {
  duration_seconds: number; bpm: number; bpm_half: number; bpm_double: number;
  time_signature: string; steady_tempo: boolean; warnings: string[];
  stem_peaks?: Record<string, number[]>; files: Record<string, string>;
  key?: string | null; key_confidence?: number | null; downbeats?: number[]; beats?: number[]; meter?: number;
  chords?: [number, number, string][];
  sections?: { start: number; end: number; name: string; kind: string }[];
  tier?: "basic" | "full";
};
export type Job = {
  status: "queued" | "processing" | "done" | "error" | "deleted";
  stage?: string; progress: number; error?: string; filename: string;
  report?: Report; urls: Record<string, string>; keep_days?: number;
  preview?: { seconds: number; full_minutes: number };   // a free song: only its first minutes were processed
};

export type Picked = { name: string; size?: number; uri: string; mimeType?: string; file?: File };

// Upload with progress (XMLHttpRequest works on Android, iPhone and web).
export function uploadSong(song: Picked, onProgress: (pct: number) => void, authToken?: string | null): Promise<string> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    if (song.file) form.append("file", song.file, song.name);
    else form.append("file", { uri: song.uri, name: song.name, type: song.mimeType || "audio/mpeg" } as any);
    const x = new XMLHttpRequest();
    x.open("POST", `${API}/api/jobs`);
    if (authToken) x.setRequestHeader("authorization", `Bearer ${authToken}`);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    x.onload = () => {
      let body: any = {};
      try { body = JSON.parse(x.responseText); } catch {}
      if (x.status >= 200 && x.status < 300 && body.jobId) resolve(body.jobId);
      else reject(Object.assign(new Error(body.detail || "The upload didn't go through. Try again."), { status: x.status }));
    };
    x.onerror = () => reject(new Error("No connection. Check your internet and try again."));
    x.send(form);
  });
}

export async function getJob(id: string): Promise<Job> {
  const r = await fetch(`${API}/api/jobs/${id}`);
  if (r.status === 404) throw new Error("This song is no longer available.");
  if (!r.ok) throw new Error("Couldn't reach Tunewell. Retrying…");
  return r.json();
}

export const fileUrl = (path: string) => (path.startsWith("http") ? path : `${API}${path}`);
