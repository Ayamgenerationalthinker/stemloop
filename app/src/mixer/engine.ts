import { Platform } from "react-native";
import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from "expo-audio";

// Plays every part of a song together, each with its own volume, kept in time, with
// loop, speed (pitch kept), a count-in, and a seamless swap to another set of files
// (a new key) that keeps the position and keeps playing.
// Website: <audio> elements through Web Audio gain (volume works on iPhone Safari too).
// Phone apps: expo-audio players.

export type Track = { key: string; url: string; gain: number };
export type MixState = { ready: boolean; playing: boolean; time: number; duration: number; counting: number };

interface Voice {
  time(): number;
  setTime(t: number): void;
  play(): void;
  pause(): void;
  setGain(v: number): void;
  setRate(r: number): void;
  ready(): boolean;
  duration(): number;
  dispose(): void;
}

let ctx: AudioContext | null = null;
const audioCtx = () => {
  if (!ctx) {
    const AC = (window as any).AudioContext || (window as any).webkitAudioContext;
    ctx = AC ? new AC() : null;
  }
  return ctx;
};

function webVoice(url: string, gain: number, rate: number): Voice {
  const el = new Audio();
  el.preload = "auto";
  el.crossOrigin = "anonymous";
  (el as any).preservesPitch = true;
  (el as any).webkitPreservesPitch = true;
  el.src = url;
  el.playbackRate = rate;
  let node: GainNode | null = null;
  let level = gain;
  const hook = () => {
    if (node) return;
    try {
      const c = audioCtx()!;
      const src = c.createMediaElementSource(el);
      node = c.createGain();
      node.gain.value = level;
      src.connect(node).connect(c.destination);
    } catch {
      el.volume = Math.min(1, level); // no Web Audio: fall back to the element's own volume
    }
  };
  return {
    time: () => el.currentTime,
    setTime: (t) => { try { el.currentTime = t; } catch {} },
    play: () => { hook(); ctx?.resume?.(); el.play().catch(() => {}); },
    pause: () => el.pause(),
    setGain: (v) => { level = v; if (node) node.gain.value = v; else el.volume = Math.min(1, v); },
    setRate: (r) => { el.playbackRate = r; },
    ready: () => el.readyState >= 3,
    duration: () => (isFinite(el.duration) ? el.duration : 0),
    dispose: () => { el.pause(); el.removeAttribute("src"); el.load(); },
  };
}

function nativeVoice(url: string, gain: number, rate: number): Voice {
  const p: AudioPlayer = createAudioPlayer({ uri: url }, { updateInterval: 250 });
  p.volume = gain;
  p.shouldCorrectPitch = true;
  if (rate !== 1) p.setPlaybackRate(rate, "high");
  return {
    time: () => p.currentTime,
    setTime: (t) => { p.seekTo(t).catch(() => {}); },
    play: () => p.play(),
    pause: () => p.pause(),
    setGain: (v) => { p.volume = v; },
    setRate: (r) => { p.shouldCorrectPitch = true; p.setPlaybackRate(r, "high"); },
    ready: () => p.isLoaded,
    duration: () => p.duration || 0,
    dispose: () => { try { p.pause(); p.remove(); } catch {} },
  };
}

// count-in clicks: Web Audio on the website (sample-accurate), two short sounds on phones
let nativeClicks: { hi: AudioPlayer; lo: AudioPlayer } | null = null;
function clickNow(accent: boolean, when = 0) {
  if (Platform.OS === "web") {
    const c = audioCtx();
    if (!c) return;
    const t = c.currentTime + when;
    const o = c.createOscillator(), g = c.createGain();
    o.frequency.value = accent ? 1760 : 1175;
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(accent ? 0.9 : 0.6, t + 0.002);
    g.gain.exponentialRampToValueAtTime(0.0001, t + 0.06);
    o.connect(g).connect(c.destination);
    o.start(t); o.stop(t + 0.08);
    return;
  }
  if (!nativeClicks) {
    nativeClicks = {
      hi: createAudioPlayer(require("../../assets/sounds/count_hi.wav")),
      lo: createAudioPlayer(require("../../assets/sounds/count_lo.wav")),
    };
  }
  const p = accent ? nativeClicks.hi : nativeClicks.lo;
  p.seekTo(0).catch(() => {});
  p.play();
}

export type CountIn = { beats: number; bpm: number; perBar: number };

export class Mixer {
  private voices = new Map<string, Voice>();
  private gains = new Map<string, number>();
  private order: string[] = [];
  private timer: any = null;
  private loop: [number, number] | null = null;
  private lastSync = 0;
  private rate = 1;
  private resume: { t: number; play: boolean } | null = null;
  private countTimers: any[] = [];
  state: MixState = { ready: false, playing: false, time: 0, duration: 0, counting: 0 };
  onChange: (s: MixState) => void = () => {};

  constructor(tracks: Track[], private fallbackDuration = 0) {
    if (Platform.OS !== "web") setAudioModeAsync({ playsInSilentMode: true }).catch(() => {});
    this.build(tracks);
    this.timer = setInterval(() => this.tick(), 40);
  }

  private build(tracks: Track[]) {
    this.order = [];
    for (const t of tracks) {
      const g = this.gains.has(t.key) ? this.gains.get(t.key)! : t.gain;
      this.gains.set(t.key, g);
      this.voices.set(t.key, Platform.OS === "web" ? webVoice(t.url, g, this.rate) : nativeVoice(t.url, g, this.rate));
      this.order.push(t.key);
    }
  }

  private master() { return this.voices.get(this.order[0])!; }
  private allReady() { return [...this.voices.values()].every((v) => v.ready()); }

  private emit(p: Partial<MixState>) {
    const next = { ...this.state, ...p };
    if (next.ready !== this.state.ready || next.playing !== this.state.playing || next.counting !== this.state.counting ||
        Math.abs(next.time - this.state.time) > 0.05 || next.duration !== this.state.duration) {
      this.state = next;
      this.onChange(next);
    }
  }

  private tick() {
    const ready = this.allReady();
    if (this.resume && ready) {               // new files are in: same place, same state
      const r = this.resume;
      this.resume = null;
      for (const v of this.voices.values()) v.setTime(r.t);
      if (r.play) { for (const v of this.voices.values()) v.play(); this.lastSync = Date.now(); }
      this.emit({ playing: r.play });
    }
    const m = this.master();
    let t = this.resume ? this.resume.t : m.time();
    const d = m.duration() || this.fallbackDuration;
    if (this.state.playing && !this.resume) {
      if (this.loop && t >= this.loop[1] - 0.02) { this.seek(this.loop[0]); t = this.loop[0]; }
      else if (d && t >= d - 0.05) { this.pause(); this.seek(0); t = 0; }
      // keep every part on the first one's clock
      const now = Date.now();
      if (now - this.lastSync > 300) {
        this.lastSync = now;
        for (const k of this.order.slice(1)) {
          const v = this.voices.get(k)!;
          if (Math.abs(v.time() - t) > (Platform.OS === "web" ? 0.035 : 0.07) * Math.max(1, this.rate)) v.setTime(t);
        }
      }
    }
    this.emit({ ready: ready && !this.resume, time: t, duration: d });
  }

  /** Start playing; with a count-in, `beats` clicks at the song's tempo (and the current speed) come first. */
  play(countIn?: CountIn) {
    this.cancelCount();
    const start = () => {
      const t = this.master().time();
      for (const v of this.voices.values()) { v.setTime(t); v.play(); }
      this.lastSync = Date.now();
      this.emit({ playing: true, counting: 0 });
    };
    if (!countIn || countIn.beats <= 0 || !countIn.bpm) return start();
    const beat = 60 / (countIn.bpm * this.rate);
    if (Platform.OS === "web") audioCtx()?.resume?.();
    for (let i = 0; i < countIn.beats; i++) {
      const accent = i % countIn.perBar === 0;
      if (Platform.OS === "web") clickNow(accent, i * beat + 0.03);
      this.countTimers.push(setTimeout(() => {
        if (Platform.OS !== "web") clickNow(accent);
        this.emit({ counting: (i % countIn.perBar) + 1 });
      }, (i * beat + 0.03) * 1000));
    }
    this.countTimers.push(setTimeout(start, (countIn.beats * beat + 0.03) * 1000));
    this.emit({ counting: 1 });
  }
  private cancelCount() { this.countTimers.forEach(clearTimeout); this.countTimers = []; }
  pause() {
    this.cancelCount();
    for (const v of this.voices.values()) v.pause();
    if (this.resume) this.resume.play = false;
    this.emit({ playing: false, counting: 0 });
  }
  toggle(countIn?: CountIn) {
    if (this.state.playing || this.state.counting) this.pause(); else this.play(countIn);
  }
  seek(t: number) {
    const d = this.state.duration || this.fallbackDuration;
    const x = Math.max(0, Math.min(d ? d - 0.1 : t, t));
    if (this.resume) { this.resume.t = x; this.emit({ time: x }); return; }
    for (const v of this.voices.values()) v.setTime(x);
    this.lastSync = Date.now();
    this.emit({ time: x });
  }
  setGain(key: string, v: number) { this.gains.set(key, v); this.voices.get(key)?.setGain(v); }
  setRate(r: number) {
    this.rate = r;
    for (const v of this.voices.values()) v.setRate(r);
  }
  setLoop(range: [number, number] | null) {
    this.loop = range;
    if (range && (this.state.time < range[0] || this.state.time > range[1])) this.seek(range[0]);
  }
  /** Replace the files (for example the same parts in a new key), keeping place, volumes and play state. */
  swap(tracks: Track[]) {
    const t = this.resume ? this.resume.t : this.master().time();
    const play = this.resume ? this.resume.play : this.state.playing;
    this.cancelCount();
    for (const v of this.voices.values()) v.dispose();
    this.voices.clear();
    this.build(tracks);
    this.resume = { t, play };
    this.emit({ ready: false });
  }
  dispose() {
    clearInterval(this.timer);
    this.cancelCount();
    for (const v of this.voices.values()) v.dispose();
    this.voices.clear();
  }
}
