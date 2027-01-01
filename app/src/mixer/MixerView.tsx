import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { View, Text, Pressable, ActivityIndicator, ScrollView, Platform, Modal } from "react-native";
import { Mixer, type MixState } from "@/mixer/engine";
import { transposeChord, transposeKey, pretty, toNumber } from "@/mixer/music";
import { Guitar, Piano } from "@/mixer/ChordShape";
import Slider from "@/components/Slider";
import InstrumentIcon from "@/components/InstrumentIcon";
import { PlayIcon, PauseIcon, DownloadIcon } from "@/components/Icon";
import { api } from "@/auth";
import { fileUrl } from "@/api";
import { download } from "@/download";
import { C, F, tint } from "@/theme";

export type Part = { key: string; title: string; note: string; color: string; url: string; peaks?: number[]; startGain?: number;
  startMuted?: boolean };   // at a normal volume but muted: one tap (M or the Metronome button) turns it on
type Song = { id: string; title: string; duration: number; bpm: number; meter: number; key?: string | null;
  downbeats: number[]; chords: [number, number, string][]; sections?: Section[] };
export type Section = { start: number; end: number; name: string; kind: string };
const SECTION_COLORS: Record<string, string> = { intro: "#8E93A3", verse: "#2E44F0", chorus: "#E8553D", bridge: "#9B4DE0",
  instrumental: "#14A37F", outro: "#8E93A3", part: "#2E44F0" };

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const LOOP_BARS = [2, 4, 8];
const SPEEDS = { min: 0.5, max: 1.5, step: 0.05 };
const KEY_RANGE = 6;
const KEY_CHANGE = false;   // key change is hidden until it sounds right (turn back on here)

export default function MixerView({ song, parts, wide, onDownload, busy, exportOpen, setExportOpen, zipUrl, basic = false, onUnlock, onSongUpdate }:
  { song: Song; parts: Part[]; wide: boolean; onDownload: (p: Part) => void; busy: string | null;
    exportOpen: boolean; setExportOpen: (o: boolean) => void; zipUrl?: string; basic?: boolean; onUnlock?: () => void;
    onSongUpdate?: (job: any) => void }) {
  const mixer = useRef<Mixer | null>(null);
  const [st, setSt] = useState<MixState>({ ready: false, playing: false, buffering: false, loading: 0, time: 0, duration: song.duration, counting: 0 });
  const [vol, setVol] = useState<Record<string, number>>(() => Object.fromEntries(parts.map((p) => [p.key, p.startGain ?? 0.85])));
  const [mute, setMute] = useState<Record<string, boolean>>(() => Object.fromEntries(parts.filter((p) => p.startMuted).map((p) => [p.key, true])));
  const [solo, setSolo] = useState<Record<string, boolean>>({});
  const [loopBars, setLoopBars] = useState<number | null>(null);
  const [loopStart, setLoopStart] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [semi, setSemi] = useState(0);              // the key the person asked for
  const [heard, setHeard] = useState(0);            // the key they are hearing now
  const [keyBusy, setKeyBusy] = useState(false);
  const [keyErr, setKeyErr] = useState<string | null>(null);
  const [countBars, setCountBars] = useState(0);
  const [custom, setCustom] = useState<[number, number] | null>(null);   // a part, or your own A to B
  const [customName, setCustomName] = useState<string | null>(null);
  const [pointA, setPointA] = useState<number | null>(null);
  const [shape, setShape] = useState<"off" | "guitar" | "piano">("off");
  const [capo, setCapo] = useState(0);
  const [numbers, setNumbers] = useState(false);          // Nashville numbers instead of chord names
  const pitched = useRef<Record<number, Record<string, string>>>({});

  // ---------- the engine
  useEffect(() => {
    const m = new Mixer(parts.map((p) => ({ key: p.key, url: p.url, gain: p.startMuted ? 0 : p.startGain ?? 0.85 })), song.duration);
    m.onChange = setSt;
    mixer.current = m;
    return () => { m.dispose(); mixer.current = null; };
  }, [song.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const anySolo = Object.values(solo).some(Boolean);
  // the metronome keeps playing when you solo a part (practise the bass with the click); only its own M stops it
  const effGain = useCallback((k: string) => (mute[k] || (anySolo && !solo[k] && k !== "click") ? 0 : vol[k] * vol[k]), [mute, solo, anySolo, vol]);
  const hasClick = parts.some((p) => p.key === "click");
  const clickOn = hasClick && !mute.click && (vol.click ?? 0) > 0.001;
  const setClick = (on: boolean) => {
    setMute((x) => ({ ...x, click: !on }));
    if (on && (vol.click ?? 0) <= 0.001) setVol((x) => ({ ...x, click: 0.8 }));
  };
  useEffect(() => { for (const p of parts) mixer.current?.setGain(p.key, effGain(p.key)); }, [effGain, parts]);
  useEffect(() => { mixer.current?.setRate(speed); }, [speed]);

  // ---------- key change: the server renders every part in the new key once, then it's instant
  const tracksFor = useCallback((n: number) => parts.map((p) => ({
    key: p.key, gain: effGain(p.key),
    url: n !== 0 && pitched.current[n]?.[`stem_${p.key}_play`] ? fileUrl(pitched.current[n][`stem_${p.key}_play`]) : p.url,
  })), [parts, effGain]);
  // when the song opens, the server quietly gets one key up and one down ready (paid songs only)
  // a song made before the better metronome gets a new click from its drums: check back and swap it in
  useEffect(() => {
    if (basic) return;
    let stop = false;
    api(`/api/jobs/${song.id}/warm`, { method: "POST" }).then(async (r: any) => {
      if (r?.click !== "redoing") return;
      for (let i = 0; i < 40 && !stop; i++) {
        await new Promise((res) => setTimeout(res, 4000));
        if (stop) return;
        try {
          const j = await api(`/api/jobs/${song.id}`);
          const v = j?.report?.click_v ?? 0;
          if (v === -1 || v >= (r.click_v ?? 1)) { onSongUpdate?.(j); return; }
        } catch {}
      }
    }).catch(() => {});
    return () => { stop = true; };
  }, [song.id, basic]); // eslint-disable-line react-hooks/exhaustive-deps
  const clickUrl = parts.find((p) => p.key === "click")?.url;
  const firstClick = useRef(clickUrl);
  useEffect(() => {
    if (clickUrl === firstClick.current) return;
    firstClick.current = clickUrl;
    mixer.current?.swap(tracksFor(heard));          // same place in the song, new click
  }, [clickUrl]); // eslint-disable-line react-hooks/exhaustive-deps
  const keyTicket = useRef(0);
  const keyTimer = useRef<any>(null);
  useEffect(() => () => { keyTicket.current++; clearTimeout(keyTimer.current); }, []);
  const changeKey = (n: number) => {
    setSemi(n);
    setKeyErr(null);
    const ticket = ++keyTicket.current;            // only the last tap counts
    clearTimeout(keyTimer.current);
    if (n === heard) { setKeyBusy(false); return; }
    if (n === 0 || pitched.current[n]) {
      mixer.current?.swap(tracksFor(n)); setHeard(n); setKeyBusy(false); return;
    }
    setKeyBusy(true);
    keyTimer.current = setTimeout(async () => {   // wait for the last tap before asking the server
      try {
        let r = await api(`/api/jobs/${song.id}/pitch`, { method: "POST", body: JSON.stringify({ semitones: n }) });
        while (ticket === keyTicket.current && r.status === "working") {
          await new Promise((res) => setTimeout(res, 700));
          r = await api(`/api/jobs/${song.id}/pitch/${n}`);
        }
        if (ticket !== keyTicket.current) return;
        if (r.status !== "done") throw new Error(r.error || "The key change didn't work. Try again.");
        pitched.current[n] = r.urls;
        mixer.current?.swap(tracksFor(n));
        setHeard(n);
      } catch (e: any) {
        if (ticket === keyTicket.current) { setKeyErr(e.message); setSemi(heard); }
      } finally {
        if (ticket === keyTicket.current) setKeyBusy(false);
      }
    }, 300);
  };

  // ---------- bars and loop
  const bars = useMemo(() => {
    const d = song.downbeats.filter((x) => x >= 0 && x < song.duration);
    if (d.length < 4) return Array.from({ length: Math.ceil(song.duration / 2) }, (_, i) => i * 2);
    return d;
  }, [song.downbeats, song.duration]);
  const barEnd = (i: number) => (i < bars.length ? bars[i] : song.duration);
  const range: [number, number] | null = custom ?? (loopBars ? [bars[loopStart], barEnd(loopStart + loopBars)] : null);
  useEffect(() => { mixer.current?.setLoop(range); }, [range?.[0], range?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps
  const barIndexAt = (t: number) => { let i = 0; while (i + 1 < bars.length && bars[i + 1] <= t) i++; return i; };
  const loopOff = () => { setLoopBars(null); setCustom(null); setCustomName(null); setPointA(null); };
  // your saved loops for this song, kept on this device (like Moises' "My loops")
  const loopsKey = `tunewell:loops:${song.id}`;
  const [saved, setSaved] = useState<{ name: string; a: number; b: number }[]>(() => {
    try { return JSON.parse((typeof localStorage !== "undefined" && localStorage.getItem(loopsKey)) || "[]"); } catch { return []; }
  });
  const keepLoops = (next: { name: string; a: number; b: number }[]) => {
    setSaved(next);
    try { if (typeof localStorage !== "undefined") localStorage.setItem(loopsKey, JSON.stringify(next)); } catch {}
  };
  const loopPart = (s: Section) => {
    if (customName === s.name) return loopOff();
    setLoopBars(null); setPointA(null); setCustom([s.start, s.end]); setCustomName(s.name);
    mixer.current?.seek(s.start);
  };
  const tapAB = () => {                            // first tap marks A, second marks B
    if (pointA === null || custom) { loopOff(); setPointA(st.time); return; }
    const a = Math.min(pointA, st.time), b = Math.max(pointA, st.time);
    setPointA(null);
    if (b - a < 0.5) return;
    setLoopBars(null); setCustom([a, b]); setCustomName("A–B");
    mixer.current?.seek(a);
  };
  const startLoop = (n: number) => {
    setCustom(null); setCustomName(null); setPointA(null);
    setLoopStart((cur) => (loopBars ? Math.min(cur, Math.max(0, bars.length - n)) : Math.min(barIndexAt(st.time), Math.max(0, bars.length - n))));
    setLoopBars(n);
  };
  const moveLoop = (by: number) => setLoopStart((i) => Math.max(0, Math.min(bars.length - (loopBars || 1), i + by)));

  // ---------- play
  const countIn = countBars ? { beats: countBars * song.meter, bpm: song.bpm, perBar: song.meter } : undefined;
  const toggle = useCallback(() => mixer.current?.toggle(countIn), [countIn?.beats, song.bpm]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                               // space bar plays and pauses on computers
    if (Platform.OS !== "web") return;
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (e.code === "Space" && tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "BUTTON") { e.preventDefault(); toggle(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  const mixPeaks = useMemo(() => {
    const ps = parts.filter((p) => p.peaks?.length).map((p) => p.peaks!);
    if (!ps.length) return Array(64).fill(0.3);
    return ps[0].map((_, i) => Math.max(...ps.map((x) => x[i] || 0)));
  }, [parts]);

  const d = st.duration || song.duration;
  const [w, setW] = useState(0);
  const seekAt = (x: number) => { if (w && d) mixer.current?.seek((x / w) * d); };
  const nowKey = transposeKey(song.key, heard);
  const wantKey = transposeKey(song.key, semi);
  const busyPlay = st.buffering;

  return (
    <View style={{ gap: 12 }}>
      {!basic && song.chords.length ? (
        <ChordLane chords={song.chords} time={st.time} semi={heard} keyName={nowKey} wide={wide} shape={shape} setShape={setShape}
          capo={capo} setCapo={setCapo} numbers={numbers} setNumbers={setNumbers} onSeek={(t) => mixer.current?.seek(t)} />
      ) : null}

      {/* transport */}
      <View style={{ borderRadius: 24, backgroundColor: C.card, padding: wide ? 20 : 16, gap: 14 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 14 }}>
          <Pressable onPress={toggle}
            accessibilityRole="button" accessibilityLabel={st.playing || st.counting ? "Pause" : "Play all parts"}
            style={({ pressed }) => ({ width: 60, height: 60, borderRadius: 30, backgroundColor: C.blue, alignItems: "center", justifyContent: "center",
              opacity: pressed ? 0.85 : 1 })}>
            {busyPlay ? <ActivityIndicator color="#fff" /> : st.playing || st.counting ? <PauseIcon color="#fff" /> : <PlayIcon color="#fff" />}
          </Pressable>
          <View style={{ gap: 6 }}>
            {[[-5, "−5s", "Back 5 seconds"], [5, "+5s", "Forward 5 seconds"]].map(([dt, label, a11y]) => (
              <Pressable key={String(dt)} onPress={() => mixer.current?.seek(Math.max(0, Math.min(d, st.time + (dt as number))))}
                accessibilityRole="button" accessibilityLabel={a11y as string}
                style={({ pressed }) => ({ height: 27, paddingHorizontal: 8, borderRadius: 9, borderWidth: 1, borderColor: C.cardLine,
                  alignItems: "center", justifyContent: "center", opacity: pressed ? 0.7 : 1 })}>
                <Text style={{ fontFamily: F.semibold, fontSize: 12, color: "#fff" }}>{label as string}</Text>
              </Pressable>
            ))}
          </View>
          <View style={{ flex: 1 }}>
            {st.buffering ? (
              <Text accessibilityLiveRegion="polite" style={{ fontFamily: F.bold, fontSize: 20, color: "#fff", letterSpacing: -0.3 }}>
                {`Loading the parts… ${Math.round(st.loading * 100)}%`}
              </Text>
            ) : st.counting ? (
              <Text accessibilityLiveRegion="polite" style={{ fontFamily: F.bold, fontSize: 30, color: "#fff", letterSpacing: -0.5 }}>
                {`Count-in ${st.counting}`}
              </Text>
            ) : (
              <Text style={{ fontFamily: F.bold, fontSize: 22, color: "#fff", letterSpacing: -0.3 }}>
                {fmt(st.time)}<Text style={{ fontFamily: F.regular, fontSize: 15, color: C.cardMuted }}>{` / ${fmt(d)}`}</Text>
              </Text>
            )}
            <Text style={{ marginTop: 3, fontFamily: F.regular, fontSize: 13, color: C.cardMuted }}>
              {[nowKey ? pretty(nowKey) : null, `${Math.round(song.bpm * speed)} BPM`, speed !== 1 ? `${speed.toFixed(2)}x` : null]
                .filter(Boolean).join("  ·  ")}
            </Text>
          </View>
        </View>

        {/* timeline with the loop */}
        <View onLayout={(e) => setW(e.nativeEvent.layout.width)}
          onStartShouldSetResponder={() => true} onResponderGrant={(e) => seekAt(e.nativeEvent.locationX)}
          onResponderMove={(e) => seekAt(e.nativeEvent.locationX)}
          accessibilityRole="adjustable" accessibilityLabel="Song position"
          accessibilityValue={{ min: 0, max: Math.round(d), now: Math.round(st.time), text: fmt(st.time) }}
          accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
          onAccessibilityAction={(e) => mixer.current?.seek(st.time + (e.nativeEvent.actionName === "increment" ? 10 : -10))}
          style={[{ height: 52, justifyContent: "center" }, { cursor: "pointer" } as any]}>
          {song.sections?.length && d ? song.sections.map((s, i) => (
            <View key={i} pointerEvents="none" style={{ position: "absolute", bottom: 0, height: 3, borderRadius: 2,
              left: `${(s.start / d) * 100}%`, width: `${((s.end - s.start) / d) * 100}%`,
              backgroundColor: SECTION_COLORS[s.kind] || "#8E93A3", opacity: 0.9, borderRightWidth: 2, borderColor: C.card }} />
          )) : null}
          {pointA !== null && d ? (
            <View pointerEvents="none" style={{ position: "absolute", top: 0, bottom: 0, width: 2, backgroundColor: "#6B7DFF", left: `${(pointA / d) * 100}%` }} />
          ) : null}
          {range && d ? (
            <View pointerEvents="none" style={{ position: "absolute", top: 0, bottom: 0, left: `${(range[0] / d) * 100}%`,
              width: `${((range[1] - range[0]) / d) * 100}%`, backgroundColor: "rgba(46,68,240,0.28)", borderRadius: 6,
              borderLeftWidth: 2, borderRightWidth: 2, borderColor: "#6B7DFF" }} />
          ) : null}
          <View pointerEvents="none" style={{ flexDirection: "row", alignItems: "center", gap: 2, height: 40 }}>
            {mixPeaks.map((p, i) => (
              <View key={i} style={{ flex: 1, height: Math.max(3, p * 40), borderRadius: 2,
                backgroundColor: d && i / mixPeaks.length < st.time / d ? "#fff" : C.cardLine }} />
            ))}
          </View>
          <View pointerEvents="none" style={{ position: "absolute", top: 0, bottom: 0, width: 2, borderRadius: 1, backgroundColor: "#fff",
            left: d ? `${Math.min(100, (st.time / d) * 100)}%` : 0 }} />
        </View>

        {/* the parts of the song: tap one to repeat it */}
        {!basic && song.sections?.length ? (
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>
            {song.sections.map((s, i) => {
              const now = st.time >= s.start && st.time < s.end;
              const sel = customName === s.name;
              return (
                <Pressable key={i} onPress={() => loopPart(s)} accessibilityRole="button" accessibilityState={{ selected: sel }}
                  accessibilityLabel={`${sel ? "Stop repeating" : "Repeat"} ${s.name}, ${fmt(s.start)} to ${fmt(s.end)}`}
                  style={{ height: 40, paddingHorizontal: 12, borderRadius: 12, flexDirection: "row", alignItems: "center", gap: 8,
                    backgroundColor: sel ? "#fff" : now ? "rgba(255,255,255,0.12)" : "transparent", borderWidth: 1, borderColor: sel ? "#fff" : C.cardLine }}>
                  <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: SECTION_COLORS[s.kind] || "#8E93A3" }} />
                  <Text style={{ fontFamily: F.semibold, fontSize: 13, color: sel ? C.ink : "#fff" }}>{s.name}</Text>
                  <Text style={{ fontFamily: F.regular, fontSize: 12, color: sel ? C.muted : C.cardMuted }}>{fmt(s.start)}</Text>
                </Pressable>
              );
            })}
          </ScrollView>
        ) : null}

        {/* loop: bars, or your own start and end */}
        {basic ? null : <View style={{ flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.cardMuted, marginRight: 2 }}>Loop</Text>
          <Chip on={!range && pointA === null} label="Off" onPress={loopOff} />
          {LOOP_BARS.map((n) => <Chip key={n} on={loopBars === n && !custom} label={`${n} bars`} onPress={() => startLoop(n)} />)}
          <Chip on={customName === "A–B" || pointA !== null} label={pointA !== null ? "Set B" : "A–B"} onPress={tapAB}
            a11y={pointA !== null ? "Mark the end of the loop here" : "Mark the start of a loop here"} />
          {loopBars && !custom ? (
            <View style={{ flexDirection: "row", gap: 6, marginLeft: "auto" }}>
              <Chip label="‹" onPress={() => moveLoop(-1)} a11y="Move loop back one bar" />
              <Chip label="›" onPress={() => moveLoop(1)} a11y="Move loop forward one bar" />
            </View>
          ) : null}
        </View>}
        {!basic && (saved.length || (range && !saved.some((x) => Math.abs(x.a - range[0]) < 0.05 && Math.abs(x.b - range[1]) < 0.05))) ? (
          <View style={{ flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.cardMuted, marginRight: 2 }}>My loops</Text>
            {saved.map((x, i) => (
              <Chip key={i} on={customName === x.name} label={x.name} a11y={`Repeat ${x.name}, ${fmt(x.a)} to ${fmt(x.b)}`}
                onPress={() => { if (customName === x.name) { loopOff(); return; }
                  setLoopBars(null); setPointA(null); setCustom([x.a, x.b]); setCustomName(x.name); mixer.current?.seek(x.a); }} />
            ))}
            {range && !saved.some((x) => Math.abs(x.a - range[0]) < 0.05 && Math.abs(x.b - range[1]) < 0.05) ? (
              <Chip label="+ Save this loop" a11y="Save this loop for this song"
                onPress={() => keepLoops([...saved, { name: `Loop ${saved.length + 1}`, a: range[0], b: range[1] }].slice(-8))} />
            ) : null}
            {saved.length ? <Chip label="Clear" a11y="Remove my saved loops for this song" onPress={() => { keepLoops([]); if (customName?.startsWith("Loop ")) loopOff(); }} /> : null}
          </View>
        ) : null}
        {pointA !== null ? (
          <Text accessibilityLiveRegion="polite" style={{ marginTop: -4, fontFamily: F.regular, fontSize: 12, color: C.cardMuted }}>
            {`Start marked at ${fmt(pointA)}. Play on and tap Set B where the loop should end.`}
          </Text>
        ) : range ? (
          <Text style={{ marginTop: -4, fontFamily: F.regular, fontSize: 12, color: C.cardMuted }}>
            {custom ? `Repeating ${customName === "A–B" ? "your loop" : customName}, ${fmt(range[0])} to ${fmt(range[1])}`
              : `Bars ${loopStart + 1} to ${loopStart + (loopBars || 0)}, ${fmt(range[0])} to ${fmt(range[1])}`}
          </Text>
        ) : null}
      </View>

      {/* practice controls: speed, key, count-in, download your mix (Unlimited) */}
      {basic ? <Unlock wide={wide} onUnlock={onUnlock} /> : null}
      {basic ? null : <View style={{ flexDirection: wide ? "row" : "column", gap: 10 }}>
        <View style={{ flexDirection: "row", gap: 10, flex: wide ? 1 : undefined }}>
          <Stepper label="Speed" value={`${speed.toFixed(2)}x`} sub={`${Math.round(song.bpm * speed)} BPM`}
            canDown={speed > SPEEDS.min + 1e-6} canUp={speed < SPEEDS.max - 1e-6} changed={speed !== 1}
            onDown={() => setSpeed((s) => Math.max(SPEEDS.min, Math.round((s - SPEEDS.step) * 100) / 100))}
            onUp={() => setSpeed((s) => Math.min(SPEEDS.max, Math.round((s + SPEEDS.step) * 100) / 100))}
            onReset={() => setSpeed(1)} />
          {KEY_CHANGE ? <Stepper label="Key" value={semi === 0 ? "0" : semi > 0 ? `+${semi}` : `${semi}`}
            sub={keyBusy ? "Changing…" : wantKey ? pretty(wantKey) : "Semitones"} busy={keyBusy}
            canDown={semi > -KEY_RANGE} canUp={semi < KEY_RANGE} changed={semi !== 0}
            onDown={() => changeKey(Math.max(-KEY_RANGE, semi - 1))} onUp={() => changeKey(Math.min(KEY_RANGE, semi + 1))}
            onReset={() => changeKey(0)} /> : null}
        </View>
        <View style={{ flexDirection: "row", gap: 10, flex: wide ? 1 : undefined }}>
          {hasClick ? (
            <Pressable onPress={() => setClick(!clickOn)} accessibilityRole="switch" accessibilityState={{ checked: clickOn }}
              accessibilityLabel="Metronome"
              style={({ pressed }) => ({ width: wide ? 110 : 92, borderRadius: 18, borderWidth: 1, borderColor: clickOn ? C.ink : C.line,
                backgroundColor: clickOn ? C.ink : "transparent", padding: 12, gap: 8, opacity: pressed ? 0.85 : 1 })}>
              <Text style={{ fontFamily: F.semibold, fontSize: 12, color: clickOn ? "rgba(255,255,255,0.7)" : C.muted }}>Metronome</Text>
              <Text style={{ fontFamily: F.bold, fontSize: 16, color: clickOn ? "#fff" : C.ink }}>{clickOn ? "On" : "Off"}</Text>
            </Pressable>
          ) : null}
          <View style={{ flex: 1, borderRadius: 18, borderWidth: 1, borderColor: C.line, padding: 12, gap: 8 }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 12, color: C.muted }}>{wide ? "Count-in" : "Count-in, bars"}</Text>
            <View style={{ flexDirection: "row", gap: 6 }} accessibilityRole="radiogroup">
              {[0, 1, 2].map((n) => (
                <Pressable key={n} onPress={() => setCountBars(n)} accessibilityRole="radio" accessibilityState={{ checked: countBars === n }}
                  accessibilityLabel={n ? `Count-in ${n} bar${n > 1 ? "s" : ""}` : "No count-in"}
                  style={{ flex: 1, height: 36, borderRadius: 10, alignItems: "center", justifyContent: "center",
                    backgroundColor: countBars === n ? C.ink : C.chip }}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 13, color: countBars === n ? "#fff" : C.ink }}>{n ? (wide ? `${n} bar${n > 1 ? "s" : ""}` : `${n}`) : "Off"}</Text>
                </Pressable>
              ))}
            </View>
          </View>
          <Pressable onPress={() => setExportOpen(true)} accessibilityRole="button" accessibilityLabel="Export"
            style={({ pressed, hovered }: any) => ({ width: wide ? 150 : 118, borderRadius: 18, backgroundColor: hovered || pressed ? "#E6E9FF" : "#EEF0FF",
              padding: 12, justifyContent: "space-between" })}>
            <DownloadIcon color={C.blue} size={20} />
            <Text style={{ fontFamily: F.semibold, fontSize: 14, lineHeight: 18, color: C.blue }}>{"Export\nthis mix"}</Text>
          </Pressable>
        </View>
      </View>}
      {keyErr ? <Text accessibilityLiveRegion="polite" style={{ fontFamily: F.semibold, fontSize: 13, color: C.danger }}>{keyErr}</Text> : null}

      {/* one row per part */}
      {parts.map((p) => {
        const off = mute[p.key] || (anySolo && !solo[p.key]);
        return (
          <View key={p.key} style={{ borderRadius: 20, borderWidth: 1, borderColor: solo[p.key] ? tint(p.color, 0.6) : C.line,
            paddingVertical: 12, paddingHorizontal: 14, gap: 10, opacity: off ? 0.5 : 1 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: tint(p.color, 0.14), alignItems: "center", justifyContent: "center" }}>
                <InstrumentIcon name={p.key} color={p.color} size={22} />
              </View>
              <View style={{ flex: 1 }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 16, color: C.ink }}>{p.title}</Text>
                {wide ? <Text numberOfLines={1} style={{ marginTop: 1, fontFamily: F.regular, fontSize: 12, color: C.muted }}>{p.note}</Text> : null}
              </View>
              {wide ? (
                <View style={{ width: 260 }}>
                  <Slider value={vol[p.key]} color={p.color} onChange={(v) => setVol((x) => ({ ...x, [p.key]: v }))} label={`${p.title} volume`} />
                </View>
              ) : null}
              <Toggle label="M" on={!!mute[p.key]} color={C.danger} a11y={`Mute ${p.title}`} onPress={() => setMute((x) => ({ ...x, [p.key]: !x[p.key] }))} />
              <Toggle label="S" on={!!solo[p.key]} color={p.color} a11y={`Solo ${p.title}`} onPress={() => setSolo((x) => ({ ...x, [p.key]: !x[p.key] }))} />
              <Pressable onPress={() => onDownload(p)} accessibilityRole="button" accessibilityLabel={`Download ${p.title}`}
                style={({ hovered, pressed }: any) => ({ width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center",
                  backgroundColor: hovered || pressed ? C.chip : "transparent" })}>
                {busy === p.key ? <ActivityIndicator color={C.muted} /> : <DownloadIcon color={C.ink} size={19} />}
              </Pressable>
            </View>
            {wide ? null : (
              <Slider value={vol[p.key]} color={p.color} onChange={(v) => setVol((x) => ({ ...x, [p.key]: v }))} label={`${p.title} volume`} />
            )}
          </View>
        );
      })}

      <ExportSheet key={exportOpen ? JSON.stringify([vol, mute, solo, semi, speed]) : "closed"} open={exportOpen} onClose={() => setExportOpen(false)} song={song} parts={parts}
        gains={Object.fromEntries(parts.map((p) => [p.key, Math.round(effGain(p.key) * 1000) / 1000]))}
        semi={semi} speed={speed} keyName={wantKey} zipUrl={zipUrl} />
    </View>
  );
}

// ---------------------------------------------------------------- chords

function ChordLane({ chords, time, semi, keyName, wide, onSeek, shape, setShape, capo, setCapo, numbers, setNumbers }:
  { chords: [number, number, string][]; time: number; semi: number; keyName: string | null; wide: boolean; onSeek: (t: number) => void;
    shape: "off" | "guitar" | "piano"; setShape: (s: "off" | "guitar" | "piano") => void; capo: number; setCapo: (n: number) => void;
    numbers: boolean; setNumbers: (b: boolean) => void }) {
  const PX = wide ? 30 : 24;                      // pixels per second
  const scroller = useRef<any>(null);
  const [vw, setVw] = useState(0);
  const idx = Math.max(0, chords.findIndex(([s, e]) => time >= s && time < e));
  // with a capo, show the shapes the guitarist plays (the sound stays the same)
  const shift = semi - (shape === "guitar" ? capo : 0);
  // numbers follow the key you hear; a capo changes the shapes, not the numbers
  const name = (c: string) => (c === "N" ? "–" : numbers ? toNumber(transposeChord(c, semi, keyName), keyName) : pretty(transposeChord(c, shift, keyName)));
  const raw = (c: string) => transposeChord(c, shift, keyName);
  const nextIdx = chords.findIndex(([s, , c], i) => i > idx && c !== "N");
  // no-chord stretches (intros, breaks) stay short so the chords themselves fill the lane
  const width = useCallback((s: number, e: number, c: string) => (c === "N" ? Math.min(72, Math.max(36, (e - s) * PX)) : Math.max(48, (e - s) * PX)), [PX]);
  const xs = useMemo(() => { const a: number[] = []; let x = 0; for (const [s, e, c] of chords) { a.push(x); x += width(s, e, c) + 6; } return a; }, [chords, width]);
  useEffect(() => {
    if (vw) scroller.current?.scrollTo({ x: Math.max(0, xs[idx] - vw * 0.3), animated: true });
  }, [idx, vw, xs]);
  const cur = chords[idx];
  const silent = !cur || cur[2] === "N";
  const upNext = nextIdx > 0 ? name(chords[nextIdx][2]) : "–";
  const shapeChord = !silent ? raw(cur[2]) : nextIdx > 0 ? raw(chords[nextIdx][2]) : null;
  return (
    <View style={{ borderRadius: 24, borderWidth: 1, borderColor: C.line, paddingVertical: 14, gap: 12 }}>
    <View style={{ paddingLeft: 16, flexDirection: "row", alignItems: "center", gap: 14 }}>
      {shape !== "off" && shapeChord ? (
        <View style={{ opacity: silent ? 0.45 : 1 }}>
          {shape === "guitar" ? <Guitar chord={shapeChord} size={wide ? 1 : 0.85} /> : <Piano chord={shapeChord} size={wide ? 0.9 : 0.62} />}
        </View>
      ) : null}
      <View style={{ width: wide ? 120 : 84 }} accessibilityLiveRegion="polite"
        accessibilityLabel={silent ? `No chord, next ${upNext}` : `Chord ${name(cur[2])}`}>
        <Text style={{ fontFamily: F.semibold, fontSize: 12, color: C.muted }}>{silent ? "Coming up" : "Chord"}</Text>
        <Text numberOfLines={1} adjustsFontSizeToFit style={{ fontFamily: F.bold, fontSize: wide ? 44 : 36, lineHeight: wide ? 50 : 42, letterSpacing: -1.2,
          color: silent ? "#B4B8C4" : C.ink }}>
          {silent ? upNext : name(cur[2])}
        </Text>
        <Text numberOfLines={1} style={{ fontFamily: F.regular, fontSize: 12, color: C.muted }}>
          {!silent && nextIdx > 0 ? `then ${upNext}` : " "}
        </Text>
      </View>
      <ScrollView ref={scroller} horizontal showsHorizontalScrollIndicator={false} onLayout={(e) => setVw(e.nativeEvent.layout.width)}
        contentContainerStyle={{ paddingRight: 16, gap: 6, alignItems: "center" }} style={{ flex: 1 }}>
        {chords.map(([s, e, c], i) => {
          const on = i === idx;
          const n = c === "N";
          return (
            <Pressable key={`${s}-${i}`} onPress={() => onSeek(s + 0.01)} accessibilityRole="button"
              accessibilityLabel={n ? `No chord at ${fmt(s)}` : `${name(c)} at ${fmt(s)}`}
              style={{ width: width(s, e, c), height: 52, borderRadius: 12, justifyContent: "center", alignItems: n ? "center" : "flex-start",
                paddingHorizontal: n ? 0 : 10, overflow: "hidden",
                backgroundColor: on && !n ? C.blue : n ? "transparent" : C.chip,
                borderWidth: n ? 1.5 : 0, borderStyle: "dashed", borderColor: on ? C.ink : "#D3D6DF" }}>
              <Text numberOfLines={1} style={{ fontFamily: F.bold, fontSize: 16, color: on && !n ? "#fff" : n ? "#B4B8C4" : C.ink }}>{name(c)}</Text>
              {on && !n ? (
                <View pointerEvents="none" style={{ position: "absolute", left: 0, bottom: 0, height: 4, borderBottomLeftRadius: 12,
                  width: `${Math.min(100, ((time - s) / (e - s)) * 100)}%`, backgroundColor: "rgba(255,255,255,0.7)" }} />
              ) : null}
            </Pressable>
          );
        })}
      </ScrollView>
    </View>
      <View style={{ paddingHorizontal: 16, flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 6 }} accessibilityRole="radiogroup">
        <Pressable onPress={() => setNumbers(!numbers)} accessibilityRole="switch" accessibilityState={{ checked: numbers }}
          accessibilityLabel="Nashville numbers"
          style={{ height: 30, paddingHorizontal: 12, borderRadius: 15, justifyContent: "center", marginRight: 8, backgroundColor: numbers ? C.blue : C.chip }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 12, color: numbers ? "#fff" : C.ink }}>{numbers ? "1 4 5 numbers" : "Numbers"}</Text>
        </Pressable>
        <Text style={{ fontFamily: F.semibold, fontSize: 12, color: C.muted, marginRight: 4 }}>Shapes</Text>
        {(["off", "guitar", "piano"] as const).map((k) => (
          <Pressable key={k} onPress={() => setShape(k)} accessibilityRole="radio" accessibilityState={{ checked: shape === k }}
            style={{ height: 30, paddingHorizontal: 12, borderRadius: 15, justifyContent: "center", backgroundColor: shape === k ? C.ink : C.chip }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 12, color: shape === k ? "#fff" : C.ink }}>{k === "off" ? "Off" : k === "guitar" ? "Guitar" : "Piano"}</Text>
          </Pressable>
        ))}
        {shape === "guitar" ? (
          <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginLeft: "auto" }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 12, color: C.muted }}>Capo</Text>
            <Pressable onPress={() => setCapo(Math.max(0, capo - 1))} disabled={capo === 0} accessibilityRole="button" accessibilityLabel="Capo down"
              style={{ width: 30, height: 30, borderRadius: 15, backgroundColor: C.chip, alignItems: "center", justifyContent: "center", opacity: capo === 0 ? 0.4 : 1 }}>
              <Text style={{ fontFamily: F.bold, fontSize: 16, color: C.ink }}>−</Text>
            </Pressable>
            <Text accessibilityLiveRegion="polite" style={{ minWidth: 44, textAlign: "center", fontFamily: F.bold, fontSize: 13, color: C.ink }}>
              {capo ? `Fret ${capo}` : "None"}
            </Text>
            <Pressable onPress={() => setCapo(Math.min(7, capo + 1))} disabled={capo === 7} accessibilityRole="button" accessibilityLabel="Capo up"
              style={{ width: 30, height: 30, borderRadius: 15, backgroundColor: C.chip, alignItems: "center", justifyContent: "center", opacity: capo === 7 ? 0.4 : 1 }}>
              <Text style={{ fontFamily: F.bold, fontSize: 16, color: C.ink }}>+</Text>
            </Pressable>
          </View>
        ) : null}
      </View>
    </View>
  );
}

// ---------------------------------------------------------------- download your mix

function ExportSheet({ open, onClose, song, parts, gains, semi, speed, keyName, zipUrl }:
  { open: boolean; onClose: () => void; song: Song; parts: Part[]; gains: Record<string, number>; semi: number; speed: number;
    keyName: string | null; zipUrl?: string }) {
  // a fresh sheet (and state) each time it opens with new settings: see the key on <ExportSheet>
  const [mode, setMode] = useState<"mix" | "tracks" | "studio">("mix");
  const [state, setState] = useState<{ busy?: boolean; url?: string; error?: string }>({});
  const on = parts.filter((p) => gains[p.key] > 0.001);
  const off = parts.filter((p) => gains[p.key] <= 0.001 && p.key !== "click");
  const changed = semi !== 0 || speed !== 1;

  const makeMix = async () => {
    setState({ busy: true });
    try {
      let r = await api(`/api/jobs/${song.id}/export`, { method: "POST", body: JSON.stringify({ gains, semitones: semi, speed }) });
      while (r.status === "working") {
        await new Promise((res) => setTimeout(res, 1200));
        r = await api(`/api/jobs/${song.id}/export/${r.id}`);
      }
      if (r.status !== "done") throw new Error(r.error || "That didn't work. Try again.");
      setState({ url: r.url });
      await download(fileUrl(r.url), `${song.title} - ${off.length ? `no ${off.map((p) => p.title.toLowerCase()).join(", ")}` : "mix"}.mp3`);
    } catch (e: any) { setState({ error: e.message }); }
  };
  const getZip = async () => {
    if (!zipUrl) return;
    setState({ busy: true });
    const url = mode === "studio" ? `${zipUrl}?format=flac` : zipUrl;
    try { await download(fileUrl(url), `${song.title} - ${mode === "studio" ? "studio pack" : "separated tracks"}.zip`); setState({ url }); }
    catch (e: any) { setState({ error: e.message || "That didn't work. Try again." }); }
  };

  const option = (m: "mix" | "tracks" | "studio", title: string, body: string) => {
    const sel = mode === m;
    return (
      <Pressable onPress={() => { setMode(m); setState({}); }} accessibilityRole="radio" accessibilityState={{ checked: sel }}
        style={{ flex: 1, borderRadius: 16, borderWidth: 2, borderColor: sel ? C.blue : C.line, backgroundColor: sel ? "#F5F6FF" : C.bg, padding: 14, gap: 4 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          <View style={{ width: 18, height: 18, borderRadius: 9, borderWidth: 2, borderColor: sel ? C.blue : "#C5C8D2", alignItems: "center", justifyContent: "center" }}>
            {sel ? <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: C.blue }} /> : null}
          </View>
          <Text style={{ fontFamily: F.bold, fontSize: 15, color: C.ink }}>{title}</Text>
        </View>
        <Text style={{ fontFamily: F.regular, fontSize: 12, lineHeight: 17, color: C.muted }}>{body}</Text>
      </Pressable>
    );
  };

  return (
    <Modal visible={open} transparent animationType="fade" onRequestClose={onClose}>
      <Pressable onPress={onClose} accessibilityLabel="Close" style={{ flex: 1, backgroundColor: "rgba(21,22,28,0.4)", justifyContent: "center", padding: 18 }}>
        <Pressable onPress={() => {}} style={{ width: "100%", maxWidth: 480, alignSelf: "center", backgroundColor: C.bg, borderRadius: 26, padding: 22,
          shadowColor: "#15161C", shadowOpacity: 0.22, shadowRadius: 34, shadowOffset: { width: 0, height: 14 }, elevation: 12 }}>
          <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 22, letterSpacing: -0.5, color: C.ink }}>Export</Text>
          <Text numberOfLines={1} style={{ marginTop: 2, fontFamily: F.regular, fontSize: 14, color: C.muted }}>{song.title}</Text>

          <View accessibilityRole="radiogroup" style={{ marginTop: 16, flexDirection: "row", gap: 10 }}>
            {option("mix", "Audio mix", "One file of what you hear")}
            {option("tracks", "Separate tracks", "Every part, MP3")}
            {option("studio", "Studio pack", "24-bit, MIDI, charts")}
          </View>

          {mode === "mix" ? (
            <View style={{ marginTop: 16, borderRadius: 16, backgroundColor: "#F6F7FA", padding: 14, gap: 9 }}>
              {on.length ? on.map((p) => (
                <View key={p.key} style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                  <InstrumentIcon name={p.key} color={p.color} size={17} />
                  <Text style={{ flex: 1, fontFamily: F.regular, fontSize: 14, color: C.ink }}>{p.title}</Text>
                  <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted }}>{`${Math.round(Math.sqrt(gains[p.key]) * 100)}%`}</Text>
                </View>
              )) : <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.danger }}>Every part is muted. Turn one up first.</Text>}
              {off.length ? (
                <Text style={{ fontFamily: F.regular, fontSize: 12, lineHeight: 17, color: C.muted }}>
                  {`Left out: ${off.map((p) => p.title).join(", ")}`}
                </Text>
              ) : null}
              <View style={{ flexDirection: "row", gap: 6, flexWrap: "wrap" }}>
                {[semi ? `Key ${semi > 0 ? "+" : ""}${semi}${keyName ? ` (${pretty(keyName)})` : ""}` : "Original key",
                  speed !== 1 ? `Speed ${speed.toFixed(2)}x` : "Original speed", "MP3 320 kbps"].map((t) => (
                  <View key={t} style={{ height: 26, paddingHorizontal: 10, borderRadius: 13, backgroundColor: C.bg, justifyContent: "center" }}>
                    <Text style={{ fontFamily: F.semibold, fontSize: 12, color: C.ink }}>{t}</Text>
                  </View>
                ))}
              </View>
            </View>
          ) : mode === "studio" ? (
            <View style={{ marginTop: 16, borderRadius: 16, backgroundColor: "#F6F7FA", padding: 14, gap: 8 }}>
              {[["Every part as 24-bit FLAC", "Lossless, named with the BPM and key, all the same length"],
                ["Tempo map (MIDI)", "Follows the band's real timing, so your DAW's bars line up"],
                ["Chords (MIDI)", "Chord notes and names as markers, on the same grid"],
                ["Chord charts", "Bar by bar, with letters and with Nashville numbers"]].map(([t, b]) => (
                <View key={t}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.ink }}>{t}</Text>
                  <Text style={{ fontFamily: F.regular, fontSize: 12, lineHeight: 17, color: C.muted }}>{b}</Text>
                </View>
              ))}
              <Text style={{ fontFamily: F.regular, fontSize: 12, lineHeight: 17, color: C.muted }}>
                {`Place everything at the start of the session.${changed ? " In the original key and speed." : ""}`}
              </Text>
            </View>
          ) : (
            <View style={{ marginTop: 16, borderRadius: 16, backgroundColor: "#F6F7FA", padding: 14, gap: 9 }}>
              {parts.filter((p) => p.key !== "click").map((p) => (
                <View key={p.key} style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                  <InstrumentIcon name={p.key} color={p.color} size={17} />
                  <Text style={{ flex: 1, fontFamily: F.regular, fontSize: 14, color: C.ink }}>{p.title}</Text>
                </View>
              ))}
              <Text style={{ fontFamily: F.regular, fontSize: 12, lineHeight: 17, color: C.muted }}>
                {`All parts plus the instrumental, the metronome, a tempo map and chord charts, in one zip${changed ? ", in the original key and speed" : ""}.`}
              </Text>
            </View>
          )}

          {state.error ? <Text style={{ marginTop: 12, fontFamily: F.semibold, fontSize: 13, color: C.danger }}>{state.error}</Text> : null}
          <View style={{ marginTop: 18, flexDirection: "row", gap: 10 }}>
            <Pressable onPress={onClose} accessibilityRole="button"
              style={{ flex: 1, height: 52, borderRadius: 16, backgroundColor: C.chip, alignItems: "center", justifyContent: "center" }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{state.url ? "Done" : "Cancel"}</Text>
            </Pressable>
            <Pressable onPress={mode === "mix" ? (state.url ? () => download(fileUrl(state.url!), `${song.title} - mix.mp3`) : makeMix) : getZip}
              disabled={state.busy || (mode === "mix" && !on.length)} accessibilityRole="button"
              accessibilityLabel={mode === "mix" ? (state.url ? "Download again" : "Export audio mix") : "Download zip"}
              style={{ flex: 1.5, height: 52, borderRadius: 16, backgroundColor: C.blue, opacity: mode === "mix" && !on.length ? 0.5 : 1,
                alignItems: "center", justifyContent: "center", flexDirection: "row", gap: 8 }}>
              {state.busy ? <><ActivityIndicator color="#fff" /><Text style={{ fontFamily: F.semibold, fontSize: 15, color: "#fff" }}>
                {mode === "mix" ? "Mixing…" : "Preparing…"}</Text></>
                : <>
                  <DownloadIcon color="#fff" size={18} />
                  <Text style={{ fontFamily: F.semibold, fontSize: 15, color: "#fff" }}>
                    {mode === "mix" ? (state.url ? "Download again" : "Export audio mix") : "Download zip"}
                  </Text>
                </>}
            </Pressable>
          </View>
        </Pressable>
      </Pressable>
    </Modal>
  );
}

// ---------------------------------------------------------------- small controls

function Stepper({ label, value, sub, onDown, onUp, onReset, canDown, canUp, changed, busy }:
  { label: string; value: string; sub: string; onDown: () => void; onUp: () => void; onReset: () => void;
    canDown: boolean; canUp: boolean; changed: boolean; busy?: boolean }) {
  const btn = (txt: string, f: () => void, ok: boolean, a11y: string) => (
    <Pressable onPress={f} disabled={!ok} accessibilityRole="button" accessibilityLabel={a11y}
      style={({ pressed, hovered }: any) => ({ width: 38, height: 38, borderRadius: 19, alignItems: "center", justifyContent: "center",
        backgroundColor: pressed || hovered ? C.line : C.chip, opacity: ok ? 1 : 0.35 })}>
      <Text style={{ fontFamily: F.bold, fontSize: 20, lineHeight: 22, color: C.ink }}>{txt}</Text>
    </Pressable>
  );
  return (
    <View style={{ flex: 1, borderRadius: 18, borderWidth: 1, borderColor: changed ? "#C9D0FF" : C.line,
      backgroundColor: changed ? "#F7F8FF" : C.bg, padding: 12, gap: 6 }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Text style={{ fontFamily: F.semibold, fontSize: 12, color: C.muted }}>{label}</Text>
        {changed ? (
          <Pressable onPress={onReset} accessibilityRole="button" accessibilityLabel={`Reset ${label.toLowerCase()}`} hitSlop={8}>
            <Text style={{ fontFamily: F.semibold, fontSize: 12, color: C.blue }}>Reset</Text>
          </Pressable>
        ) : null}
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
        {btn("−", onDown, canDown, `${label} down`)}
        <View style={{ flex: 1, alignItems: "center", minWidth: 0 }} accessibilityLiveRegion="polite">
          {busy ? <ActivityIndicator size="small" color={C.blue} style={{ height: 26 }} />
            : <Text style={{ fontFamily: F.bold, fontSize: 20, letterSpacing: -0.4, color: C.ink }}>{value}</Text>}
          <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
            <Text numberOfLines={1} style={{ fontFamily: busy ? F.semibold : F.regular, fontSize: 11, color: busy ? C.blue : C.muted }}>{sub}</Text>
          </View>
        </View>
        {btn("+", onUp, canUp, `${label} up`)}
      </View>
    </View>
  );
}

function Chip({ label, on, onPress, a11y }: { label: string; on?: boolean; onPress: () => void; a11y?: string }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={a11y || label} accessibilityState={{ selected: !!on }}
      style={{ minWidth: 36, height: 32, paddingHorizontal: 12, borderRadius: 16, alignItems: "center", justifyContent: "center",
        backgroundColor: on ? "#fff" : "transparent", borderWidth: 1, borderColor: on ? "#fff" : C.cardLine }}>
      <Text style={{ fontFamily: F.semibold, fontSize: 13, color: on ? C.ink : "#fff" }}>{label}</Text>
    </Pressable>
  );
}

function Toggle({ label, on, color, onPress, a11y }: { label: string; on: boolean; color: string; onPress: () => void; a11y: string }) {
  return (
    <Pressable onPress={onPress} accessibilityRole="switch" accessibilityLabel={a11y} accessibilityState={{ checked: on }}
      style={{ width: 36, height: 36, borderRadius: 10, alignItems: "center", justifyContent: "center",
        backgroundColor: on ? color : C.chip }}>
      <Text style={{ fontFamily: F.bold, fontSize: 13, color: on ? "#fff" : C.muted }}>{label}</Text>
    </Pressable>
  );
}

// a free-plan song: what Unlimited adds, and one way to get it
function Unlock({ wide, onUnlock }: { wide: boolean; onUnlock?: () => void }) {
  const items = ["Drums, bass, guitar, piano and every other part", "Chords in time, shapes and Nashville numbers",
    "Printable chord charts", "Change the key and the speed", "Song sections, loops, click and count-in",
    "Export your mix, or a studio pack for your DAW"];
  return (
    <View style={{ borderRadius: 24, borderWidth: 1, borderColor: C.line, padding: wide ? 22 : 18, gap: 14 }}>
      <View>
        <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 18, color: C.ink }}>This song has vocals and the rest</Text>
        <Text style={{ marginTop: 4, fontFamily: F.regular, fontSize: 14, lineHeight: 20, color: C.muted }}>
          Free songs are split into two parts. Unlimited gives every song all of this:
        </Text>
      </View>
      <View style={{ gap: 8 }}>
        {items.map((t) => (
          <View key={t} style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
            <View style={{ width: 20, height: 20, borderRadius: 10, backgroundColor: "#E4E7FF", alignItems: "center", justifyContent: "center" }}>
              <Text style={{ fontFamily: F.bold, fontSize: 11, color: C.blue }}>✓</Text>
            </View>
            <Text style={{ flex: 1, fontFamily: F.regular, fontSize: 14, color: C.ink }}>{t}</Text>
          </View>
        ))}
      </View>
      <Pressable onPress={onUnlock} accessibilityRole="button"
        style={({ pressed }) => ({ height: 50, borderRadius: 16, backgroundColor: C.blue, opacity: pressed ? 0.85 : 1, alignItems: "center", justifyContent: "center" })}>
        <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.onBlue }}>See Unlimited</Text>
      </Pressable>
    </View>
  );
}
