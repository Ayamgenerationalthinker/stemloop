import { useEffect, useMemo, useRef, useState } from "react";
import { View, Text, Pressable, ActivityIndicator } from "react-native";
import { Mixer } from "@/mixer/engine";
import Slider from "@/components/Slider";
import { PlayIcon, PauseIcon, DownloadIcon } from "@/components/Icon";
import { C, F, tint } from "@/theme";

export type Part = { key: string; title: string; note: string; color: string; url: string; peaks?: number[]; startGain?: number };

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const LOOP_BARS = [2, 4, 8];

export default function MixerView({ parts, duration, downbeats, wide, onDownload, busy }:
  { parts: Part[]; duration: number; downbeats: number[]; wide: boolean;
    onDownload: (p: Part) => void; busy: string | null }) {
  const mixer = useRef<Mixer | null>(null);
  const [st, setSt] = useState({ ready: false, playing: false, time: 0, duration });
  const [vol, setVol] = useState<Record<string, number>>(() => Object.fromEntries(parts.map((p) => [p.key, p.startGain ?? 0.85])));
  const [mute, setMute] = useState<Record<string, boolean>>({});
  const [solo, setSolo] = useState<Record<string, boolean>>({});
  const [loopBars, setLoopBars] = useState<number | null>(null);
  const [loopStart, setLoopStart] = useState(0); // index into bars

  const urls = parts.map((p) => p.url).join("|");
  useEffect(() => {
    const m = new Mixer(parts.map((p) => ({ key: p.key, url: p.url, gain: p.startGain ?? 0.85 })), duration);
    m.onChange = setSt;
    mixer.current = m;
    return () => { m.dispose(); mixer.current = null; };
  }, [urls]); // eslint-disable-line react-hooks/exhaustive-deps

  // what each part should sound like: its slider, unless muted or another part is soloed
  const anySolo = Object.values(solo).some(Boolean);
  useEffect(() => {
    for (const p of parts) {
      const g = mute[p.key] || (anySolo && !solo[p.key]) ? 0 : vol[p.key];
      mixer.current?.setGain(p.key, g * g); // slider feels even across its range
    }
  }, [vol, mute, solo, anySolo, parts]);

  // bars from the song's downbeats (falls back to 2-second steps)
  const bars = useMemo(() => {
    const d = downbeats.filter((x) => x >= 0 && x < duration);
    if (d.length < 4) return Array.from({ length: Math.ceil(duration / 2) }, (_, i) => i * 2);
    return d;
  }, [downbeats, duration]);
  const barEnd = (i: number) => (i < bars.length ? bars[i] : duration);
  const range: [number, number] | null = loopBars ? [bars[loopStart], barEnd(loopStart + loopBars)] : null;
  useEffect(() => { mixer.current?.setLoop(range); }, [range?.[0], range?.[1]]); // eslint-disable-line react-hooks/exhaustive-deps

  const barIndexAt = (t: number) => { let i = 0; while (i + 1 < bars.length && bars[i + 1] <= t) i++; return i; };
  const startLoop = (n: number) => {
    setLoopStart((cur) => (loopBars ? cur : Math.min(barIndexAt(st.time), Math.max(0, bars.length - n))));
    setLoopBars(n);
  };
  const moveLoop = (by: number) => setLoopStart((i) => Math.max(0, Math.min(bars.length - (loopBars || 1), i + by)));

  const mixPeaks = useMemo(() => {
    const ps = parts.filter((p) => p.peaks?.length).map((p) => p.peaks!);
    if (!ps.length) return Array(64).fill(0.3);
    return ps[0].map((_, i) => Math.max(...ps.map((x) => x[i] || 0)));
  }, [parts]);

  const d = st.duration || duration;
  const [w, setW] = useState(0);
  const seekAt = (x: number) => { if (w && d) mixer.current?.seek((x / w) * d); };

  return (
    <View style={{ gap: 10 }}>
      {/* transport */}
      <View style={{ borderRadius: 24, backgroundColor: C.card, padding: wide ? 20 : 16, gap: 14 }}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 14 }}>
          <Pressable onPress={() => mixer.current?.toggle()} disabled={!st.ready && !st.playing}
            accessibilityRole="button" accessibilityLabel={st.playing ? "Pause" : "Play all parts"}
            style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: C.blue, alignItems: "center", justifyContent: "center", opacity: st.ready || st.playing ? 1 : 0.6 }}>
            {!st.ready && !st.playing ? <ActivityIndicator color="#fff" /> : st.playing ? <PauseIcon color="#fff" /> : <PlayIcon color="#fff" />}
          </Pressable>
          <View style={{ flex: 1 }}>
            <Text style={{ fontFamily: F.bold, fontSize: 17, color: "#fff" }}>Mixer</Text>
            <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.cardMuted }}>
              {st.ready ? `${fmt(st.time)} / ${fmt(d)}` : "Loading the parts…"}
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
          style={{ height: 52, justifyContent: "center" }}>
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

        {/* loop a section */}
        <View style={{ flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.cardMuted, marginRight: 2 }}>Loop</Text>
          <Chip on={!loopBars} label="Off" onPress={() => setLoopBars(null)} />
          {LOOP_BARS.map((n) => <Chip key={n} on={loopBars === n} label={`${n} bars`} onPress={() => startLoop(n)} />)}
          {loopBars ? (
            <View style={{ flexDirection: "row", gap: 6, marginLeft: "auto" }}>
              <Chip label="‹" onPress={() => moveLoop(-1)} a11y="Move loop back one bar" />
              <Chip label="›" onPress={() => moveLoop(1)} a11y="Move loop forward one bar" />
            </View>
          ) : null}
        </View>
        {loopBars ? (
          <Text style={{ marginTop: -4, fontFamily: F.regular, fontSize: 12, color: C.cardMuted }}>
            {`Bars ${loopStart + 1} to ${loopStart + loopBars}, ${fmt(range![0])} to ${fmt(range![1])}`}
          </Text>
        ) : null}
      </View>

      {/* one row per part */}
      {parts.map((p) => {
        const off = mute[p.key] || (anySolo && !solo[p.key]);
        return (
          <View key={p.key} style={{ borderRadius: 20, borderWidth: 1, borderColor: solo[p.key] ? tint(p.color, 0.6) : C.line,
            paddingVertical: 12, paddingHorizontal: 14, gap: 10, opacity: off ? 0.55 : 1 }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: p.color }} />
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
