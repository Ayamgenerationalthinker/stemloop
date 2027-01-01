import { Platform } from "react-native";
import { createAudioPlayer, setAudioModeAsync, type AudioPlayer } from "expo-audio";

// Plays every part of a song together, each with its own volume, kept in time.
//
// Reliability rules (these are what make "press play and it plays" true on every phone):
// - Play is never blocked waiting for downloads. iPhones don't load audio until play is pressed,
//   so pressing play starts loading every part; if some aren't ready yet we wait ("buffering")
//   and then start all of them together at the same spot.
// - If any part runs out of data mid-song, everything pauses together and resumes in time.
// - The audio elements are created once and kept: a key change only swaps their files, so the
//   browser's permission to play (given by the first tap) is never lost.
// - A count-in "unlocks" the parts during the tap, so the delayed start is allowed on iPhones.
// Website: <audio> elements through Web Audio gain (volume works on iPhone Safari too).
// Phone apps: expo-audio players.

export type Track = { key: string; url: string; gain: number };
export type MixState = { ready: boolean; playing: boolean; buffering: boolean; loading: number; time: number; duration: number; counting: number };
export type CountIn = { beats: number; bpm: number; perBar: number };

interface Voice {
  time(): number;
  setTime(t: number): void;
  play(): void;
  pause(): void;
  prime(): void;              // web: a silent play/pause inside the tap, so later play() is allowed
  setGain(v: number): void;
  setRate(r: number): void;
  setSrc(url: string): void;
  nudge(f: number): void;     // play at f × the set speed for a moment (tiny catch-up, pitch kept)
  canPlay(): boolean;         // enough data to play on
  loaded(): number;           // 0..1: how much of the next few seconds is in
  duration(): number;
  dispose(): void;
}

let ctx: AudioContext | null = null;
const audioCtx = () => {
  if (!ctx && typeof window !== "undefined") {
    const AC = (window as any).AudioContext || (window as any).webkitAudioContext;
    ctx = AC ? new AC() : null;
  }
  return ctx;
};

function webVoice(first: string, gain: number, rate: number): Voice {
  let url = first;
  const el = new Audio();
  el.preload = "auto";
  el.crossOrigin = "anonymous";
  (el as any).preservesPitch = true;
  (el as any).webkitPreservesPitch = true;
  (el as any).playsInline = true;
  el.src = url;
  el.playbackRate = rate;
  // a download cut off (a network blip, a server restart) leaves a part stuck: ask for it again,
  // from where the song is, up to 4 times; the other parts wait for it as usual
  let tries = 0;
  let lastSeen = Date.now();
  let lastMark = -1;
  const retry = () => {
    if (tries >= 4 || el.readyState >= 3) return;
    tries++;
    const at = el.currentTime;
    const sep = url.includes("?") ? "&" : "?";
    el.src = `${url}${sep}r=${tries}`;
    el.playbackRate = r;
    el.load();
    try { el.currentTime = at; } catch {}
    lastSeen = Date.now();
  };
  el.addEventListener("error", () => setTimeout(retry, 1500 * (tries + 1)));
  el.addEventListener("progress", () => { lastSeen = Date.now(); });
  let node: GainNode | null = null;
  let level = gain;
  let r = rate;
  let ticket = 0;                     // a later real play() cancels an earlier silent unlock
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
    setTime: (t) => { try { if (Math.abs(el.currentTime - t) > 0.005) el.currentTime = t; } catch {} },
    play: () => { ticket++; hook(); ctx?.resume?.(); el.muted = false; el.play().catch(() => {}); },
    pause: () => { ticket++; el.pause(); el.muted = false; },
    prime: () => {
      hook(); ctx?.resume?.();
      if (!el.paused) return;
      const mine = ++ticket;
      el.muted = true;
      el.play().then(() => { if (mine === ticket) { el.pause(); el.muted = false; } })
        .catch(() => { if (mine === ticket) el.muted = false; });
    },
    setGain: (v) => {
      level = v;
      if (node && ctx) {         // a 10 ms glide, so muting a loud part never clicks
        node.gain.cancelScheduledValues(ctx.currentTime);
        node.gain.setTargetAtTime(v, ctx.currentTime, 0.01 / 3);
      } else if (node) node.gain.value = v;
      else el.volume = Math.min(1, v);
    },
    setRate: (x) => { r = x; el.playbackRate = x; },
    nudge: (f) => { const want = r * f; if (Math.abs(el.playbackRate - want) > 1e-4) el.playbackRate = want; },
    setSrc: (u) => { url = u; tries = 0; el.src = u; el.playbackRate = r; el.load(); lastSeen = Date.now(); },
    canPlay: () => el.readyState >= 3,
    loaded: () => {
      if (el.readyState >= 3) return 1;
      // no new data for 12 s while we wait for this part: the download stalled, start it again
      const mark = el.buffered.length ? el.buffered.end(el.buffered.length - 1) : 0;
      if (mark !== lastMark) { lastMark = mark; lastSeen = Date.now(); }
      else if (Date.now() - lastSeen > 12000) retry();
      try {   // buffered seconds ahead of the playhead, against the ~6 s a browser wants before playing
        for (let i = 0; i < el.buffered.length; i++) {
          if (el.buffered.start(i) <= el.currentTime + 0.1 && el.buffered.end(i) >= el.currentTime) {
            return Math.min(0.99, (el.buffered.end(i) - el.currentTime) / 6);
          }
        }
      } catch {}
      return 0;
    },
    duration: () => (isFinite(el.duration) ? el.duration : 0),
    dispose: () => { el.pause(); el.removeAttribute("src"); el.load(); },
  };
}

function nativeVoice(url: string, gain: number, rate: number): Voice {
  const p: AudioPlayer = createAudioPlayer({ uri: url }, { updateInterval: 250 });
  let r = rate;
  p.volume = gain;
  p.shouldCorrectPitch = true;
  if (rate !== 1) p.setPlaybackRate(rate, "high");
  return {
    time: () => p.currentTime,
    setTime: (t) => { if (Math.abs(p.currentTime - t) > 0.01) p.seekTo(t).catch(() => {}); },
    play: () => p.play(),
    pause: () => p.pause(),
    prime: () => {},
    setGain: (v) => { p.volume = v; },
    setRate: (x) => { r = x; p.shouldCorrectPitch = true; p.setPlaybackRate(x, "high"); },
    nudge: () => {},            // phones: speed changes are too slow to steer with; they re-sync by seeking
    setSrc: (u) => { p.replace({ uri: u }); if (r !== 1) p.setPlaybackRate(r, "high"); },
    canPlay: () => p.isLoaded && !p.isBuffering,
    loaded: () => (p.isLoaded && !p.isBuffering ? 1 : 0),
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

export class Mixer {
  private voices = new Map<string, Voice>();
  private gains = new Map<string, number>();
  private order: string[] = [];
  private timer: any = null;
  private loop: [number, number] | null = null;
  private lastSync = 0;
  private steering = new Set<string>();   // parts playing slightly fast or slow to catch up
  private rate = 1;
  private want = false;               // the person wants it playing
  private running = false;            // the parts are actually playing
  private anchor = 0;                 // where to start when everything is ready
  private countTimers: any[] = [];
  state: MixState = { ready: false, playing: false, buffering: false, loading: 0, time: 0, duration: 0, counting: 0 };
  onChange: (s: MixState) => void = () => {};

  constructor(tracks: Track[], private fallbackDuration = 0) {
    if (Platform.OS !== "web") setAudioModeAsync({ playsInSilentMode: true }).catch(() => {});
    for (const t of tracks) {
      this.voices.set(t.key, Platform.OS === "web" ? webVoice(t.url, t.gain, 1) : nativeVoice(t.url, t.gain, 1));
      this.gains.set(t.key, t.gain);
      this.order.push(t.key);
    }
    this.timer = setInterval(() => this.tick(), 40);
    if (Platform.OS === "web" && typeof window !== "undefined") (window as any).__tunewellMixer = this; // for automated checks
  }

  private master() { return this.voices.get(this.order[0])!; }
  private all() { return [...this.voices.values()]; }
  private allCanPlay() { return this.all().every((v) => v.canPlay()); }

  private emit(p: Partial<MixState>) {
    const next = { ...this.state, ...p };
    if (next.ready !== this.state.ready || next.playing !== this.state.playing || next.counting !== this.state.counting ||
        next.buffering !== this.state.buffering || Math.abs(next.loading - this.state.loading) >= 0.02 ||
        Math.abs(next.time - this.state.time) > 0.05 || next.duration !== this.state.duration) {
      this.state = next;
      this.onChange(next);
    }
  }

  private startAll(t: number) {
    this.steering.clear();
    for (const v of this.all()) { v.nudge(1); v.setTime(t); v.play(); }
    this.running = true;
    this.lastSync = Date.now() - 100;     // first check 100 ms after starting
  }
  private stopAll() {
    for (const v of this.all()) v.pause();
    this.running = false;
  }

  private tick() {
    const ok = this.allCanPlay();
    const d = this.master().duration() || this.fallbackDuration;
    if (this.want && !this.state.counting) {
      if (!this.running) {
        if (ok) this.startAll(this.anchor);                        // everything loaded: go, together
      } else if (!ok) {                                           // a part ran dry: pause all, wait
        this.anchor = this.master().time();
        this.stopAll();
      }
    }
    let t = this.running ? this.master().time() : this.anchor;
    if (this.running) {
      if (this.loop && t >= this.loop[1] - 0.02) { this.seek(this.loop[0]); t = this.loop[0]; }
      else if (d && t >= d - 0.05) { this.pause(); this.seek(0); t = 0; }
      const now = Date.now();
      if (now - this.lastSync > 200) {                            // keep every part on the first one's clock
        this.lastSync = now;
        const web = Platform.OS === "web";
        for (const k of this.order.slice(1)) {
          const v = this.voices.get(k)!;
          const d = v.time() - t;                                 // > 0: this part is ahead
          if (Math.abs(d) > (web ? 0.08 : 0.07) * Math.max(1, this.rate)) {
            v.setTime(t); v.nudge(1); this.steering.delete(k);     // far off: jump
          } else if (web && (Math.abs(d) > 0.004 || (this.steering.has(k) && Math.abs(d) > 0.0015))) {
            // a few ms off: play up to 1.5% slower or faster until level (pitch kept), no jump to hear.
            // (Measured: stronger steering overshoots, because the browser applies a new speed late.)
            v.nudge(1 - Math.max(-0.015, Math.min(0.015, d / 0.6)));
            this.steering.add(k);
          } else if (this.steering.has(k)) {
            v.nudge(1); this.steering.delete(k);
          }
        }
      }
    }
    const buffering = this.want && !this.running && !this.state.counting;
    const vs = this.all();
    const loading = buffering ? vs.reduce((a, v) => a + v.loaded(), 0) / Math.max(1, vs.length) : 0;
    this.emit({ ready: d > 0, playing: this.want, buffering, loading, time: t, duration: d });
  }

  /** Start playing. Call it straight from the tap. With a count-in, clicks at the song's tempo come first. */
  play(countIn?: CountIn) {
    this.cancelCount();
    audioCtx()?.resume?.();
    this.anchor = this.running ? this.master().time() : this.anchor;
    const delayed = !!(countIn && countIn.beats > 0) || !this.allCanPlay();
    // inside the tap: start loading every part and earn the right to play them later
    if (delayed) for (const v of this.all()) v.prime();
    const go = () => {
      this.want = true;
      this.emit({ playing: true, counting: 0 });
      if (this.allCanPlay()) this.startAll(this.anchor);
      else if (Platform.OS !== "web") { for (const v of this.all()) { v.play(); v.pause(); } } // native: kick loading
    };
    if (!countIn || countIn.beats <= 0 || !countIn.bpm) return go();
    const beat = 60 / (countIn.bpm * this.rate);
    for (let i = 0; i < countIn.beats; i++) {
      const accent = i % countIn.perBar === 0;
      if (Platform.OS === "web") clickNow(accent, i * beat + 0.03);
      this.countTimers.push(setTimeout(() => {
        if (Platform.OS !== "web") clickNow(accent);
        this.emit({ counting: (i % countIn.perBar) + 1 });
      }, (i * beat + 0.03) * 1000));
    }
    this.countTimers.push(setTimeout(go, (countIn.beats * beat + 0.03) * 1000));
    this.emit({ counting: 1 });
  }
  private cancelCount() { this.countTimers.forEach(clearTimeout); this.countTimers = []; }
  pause() {
    this.cancelCount();
    if (this.running) this.anchor = this.master().time();
    this.want = false;
    this.stopAll();
    this.emit({ playing: false, buffering: false, counting: 0 });
  }
  toggle(countIn?: CountIn) {
    if (this.want || this.state.counting) this.pause(); else this.play(countIn);
  }
  seek(t: number) {
    const d = this.state.duration || this.fallbackDuration;
    const x = Math.max(0, Math.min(d ? d - 0.1 : t, t));
    this.anchor = x;
    for (const v of this.all()) v.setTime(x);
    this.lastSync = Date.now();
    this.emit({ time: x });
  }
  setGain(key: string, v: number) { this.gains.set(key, v); this.voices.get(key)?.setGain(v); }
  /** What each part is doing right now (used by automated checks). */
  inspect() {
    return { want: this.want, running: this.running, time: this.master().time(),
      parts: Object.fromEntries(this.order.map((k) => [k, { gain: this.gains.get(k), time: this.voices.get(k)!.time(), ready: this.voices.get(k)!.canPlay() }])) };
  }
  setRate(r: number) { this.rate = r; this.steering.clear(); for (const v of this.all()) v.setRate(r); }
  setLoop(range: [number, number] | null) {
    this.loop = range;
    if (range && (this.state.time < range[0] || this.state.time > range[1])) this.seek(range[0]);
  }
  /** New files for the same parts (for example a new key): same players, same place, same play state. */
  swap(tracks: Track[]) {
    const t = this.running ? this.master().time() : this.anchor;
    if (this.running) this.stopAll();
    this.anchor = t;
    for (const tr of tracks) this.voices.get(tr.key)?.setSrc(tr.url);
    for (const v of this.all()) v.setTime(t);
    // tick() restarts everything together, at `t`, once the new files can play
  }
  dispose() {
    clearInterval(this.timer);
    this.cancelCount();
    for (const v of this.all()) v.dispose();
    this.voices.clear();
  }
}
