import { Platform } from "react-native";
import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from "expo-audio";

// Plays every part of a song together, each with its own volume, kept in time,
// with an optional loop. Website: <audio> elements through Web Audio gain (volume
// works on iPhone Safari too). Phone apps: expo-audio players.

export type Track = { key: string; url: string; gain: number };
type State = { ready: boolean; playing: boolean; time: number; duration: number };

interface Voice {
  time(): number;
  setTime(t: number): void;
  play(): void;
  pause(): void;
  setGain(v: number): void;
  ready(): boolean;
  duration(): number;
  dispose(): void;
}

let ctx: AudioContext | null = null;

function webVoice(url: string, gain: number): Voice {
  const el = new Audio();
  el.preload = "auto";
  el.crossOrigin = "anonymous";
  el.src = url;
  let node: GainNode | null = null;
  let level = gain;
  const hook = () => {
    if (node) return;
    try {
      const AC = (window as any).AudioContext || (window as any).webkitAudioContext;
      ctx = ctx || new AC();
      const src = ctx!.createMediaElementSource(el);
      node = ctx!.createGain();
      node.gain.value = level;
      src.connect(node).connect(ctx!.destination);
    } catch {
      el.volume = level; // no Web Audio: fall back to the element's own volume
    }
  };
  return {
    time: () => el.currentTime,
    setTime: (t) => { try { el.currentTime = t; } catch {} },
    play: () => { hook(); ctx?.resume?.(); el.play().catch(() => {}); },
    pause: () => el.pause(),
    setGain: (v) => { level = v; if (node) node.gain.value = v; else el.volume = v; },
    ready: () => el.readyState >= 3,
    duration: () => (isFinite(el.duration) ? el.duration : 0),
    dispose: () => { el.pause(); el.removeAttribute("src"); el.load(); },
  };
}

function nativeVoice(url: string, gain: number): Voice {
  const p: AudioPlayer = createAudioPlayer({ uri: url }, { updateInterval: 250 });
  p.volume = gain;
  return {
    time: () => p.currentTime,
    setTime: (t) => { p.seekTo(t).catch(() => {}); },
    play: () => p.play(),
    pause: () => p.pause(),
    setGain: (v) => { p.volume = v; },
    ready: () => p.isLoaded,
    duration: () => p.duration || 0,
    dispose: () => { try { p.pause(); p.remove(); } catch {} },
  };
}

export class Mixer {
  private voices = new Map<string, Voice>();
  private order: string[] = [];
  private timer: any = null;
  private loop: [number, number] | null = null;
  private lastSync = 0;
  state: State = { ready: false, playing: false, time: 0, duration: 0 };
  onChange: (s: State) => void = () => {};

  constructor(tracks: Track[], private fallbackDuration = 0) {
    if (Platform.OS !== "web") setAudioModeAsync({ playsInSilentMode: true }).catch(() => {});
    for (const t of tracks) {
      this.voices.set(t.key, Platform.OS === "web" ? webVoice(t.url, t.gain) : nativeVoice(t.url, t.gain));
      this.order.push(t.key);
    }
    this.timer = setInterval(() => this.tick(), 40);
  }

  private master() { return this.voices.get(this.order[0])!; }

  private emit(p: Partial<State>) {
    const next = { ...this.state, ...p };
    if (next.ready !== this.state.ready || next.playing !== this.state.playing ||
        Math.abs(next.time - this.state.time) > 0.05 || next.duration !== this.state.duration) {
      this.state = next;
      this.onChange(next);
    }
  }

  private tick() {
    const m = this.master();
    const ready = [...this.voices.values()].every((v) => v.ready());
    let t = m.time();
    const d = m.duration() || this.fallbackDuration;
    if (this.state.playing) {
      if (this.loop && t >= this.loop[1] - 0.02) { this.seek(this.loop[0]); t = this.loop[0]; }
      else if (d && t >= d - 0.05) { this.pause(); this.seek(0); t = 0; }
      // keep every part on the first one's clock
      const now = Date.now();
      if (now - this.lastSync > 300) {
        this.lastSync = now;
        for (const k of this.order.slice(1)) {
          const v = this.voices.get(k)!;
          if (Math.abs(v.time() - t) > (Platform.OS === "web" ? 0.035 : 0.07)) v.setTime(t);
        }
      }
    }
    this.emit({ ready, time: t, duration: d });
  }

  play() {
    const t = this.master().time();
    for (const v of this.voices.values()) { v.setTime(t); v.play(); }
    this.lastSync = Date.now();
    this.emit({ playing: true });
  }
  pause() {
    for (const v of this.voices.values()) v.pause();
    this.emit({ playing: false });
  }
  toggle() { if (this.state.playing) this.pause(); else this.play(); }
  seek(t: number) {
    const d = this.state.duration || this.fallbackDuration;
    const x = Math.max(0, Math.min(d ? d - 0.1 : t, t));
    for (const v of this.voices.values()) v.setTime(x);
    this.lastSync = Date.now();
    this.emit({ time: x });
  }
  setGain(key: string, v: number) { this.voices.get(key)?.setGain(v); }
  setLoop(range: [number, number] | null) {
    this.loop = range;
    if (range && (this.state.time < range[0] || this.state.time > range[1])) this.seek(range[0]);
  }
  dispose() {
    clearInterval(this.timer);
    for (const v of this.voices.values()) v.dispose();
    this.voices.clear();
  }
}
