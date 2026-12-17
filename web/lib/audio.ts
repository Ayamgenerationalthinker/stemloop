// One thing plays at a time: starting a loop or a stem stops whatever was playing.
let stopCurrent: (() => void) | null = null;

export function claim(stop: () => void) {
  if (stopCurrent && stopCurrent !== stop) stopCurrent();
  stopCurrent = stop;
}

export function release(stop: () => void) {
  if (stopCurrent === stop) stopCurrent = null;
}

let ctx: AudioContext | null = null;
export const audioCtx = () => (ctx ??= new AudioContext());

const cache = new Map<string, Promise<AudioBuffer>>();
export function loadBuffer(url: string) {
  if (!cache.has(url)) {
    const p = fetch(url)
      .then((r) => {
        if (!r.ok) throw new Error("load failed");
        return r.arrayBuffer();
      })
      .then((b) => audioCtx().decodeAudioData(b));
    p.catch(() => cache.delete(url));
    cache.set(url, p);
  }
  return cache.get(url)!;
}

// A click exactly as long as the loop, so both repeat together sample-exactly.
export function clickBuffer(c: AudioContext, length: number, beats: number, beatsPerBar: number) {
  const buf = c.createBuffer(1, length, c.sampleRate);
  const d = buf.getChannelData(0);
  for (let i = 0; i < beats; i++) {
    const start = Math.round((i * length) / beats);
    const down = i % beatsPerBar === 0;
    const f = down ? 2000 : 1200;
    const g = down ? 0.9 : 0.6;
    for (let n = 0; n < c.sampleRate * 0.035 && start + n < length; n++) {
      const t = n / c.sampleRate;
      d[start + n] += g * Math.exp(-t * 90) * Math.sin(2 * Math.PI * f * t);
    }
  }
  return buf;
}

export const fmtTime = (s: number) =>
  `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export const dl = (url: string | undefined, name: string) =>
  url ? `${url}&download=${encodeURIComponent(name)}` : undefined;
