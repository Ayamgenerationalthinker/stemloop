import { useEffect, useMemo, useRef, useState } from "react";
import { View, Text, Pressable, ScrollView, ActivityIndicator, Platform, TextInput, Linking, useWindowDimensions } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { createAudioPlayer, AudioPlayer } from "expo-audio";
import { getJob, Job, fileUrl } from "@/api";
import { api, useAuth, passActive } from "@/auth";
import TopBar from "@/components/TopBar";
import { BackIcon, PlayIcon, PauseIcon, DownloadIcon } from "@/components/Icon";
import { C, F, WIDE } from "@/theme";

type Sec = { name: string; start: number; end: number; on: boolean; length: "whole" | number };
type Loop = {
  name: string; start: number; end: number; bars: number; bpm: number; steady: boolean; bpm_range: [number, number] | null;
  time_signature: string | null; repeat: { label: string; text: string }; drums_quality?: { label: string; text: string };
  urls: Record<string, string>; file_names: Record<string, string>;
};
type Result = { status: string; error?: string; id: string; meta?: { loops: Loop[]; notes: string[]; sample_rate: number; bit_depth: number };
  zip_url?: string; zip_name?: string };

const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
const store = {
  get: (k: string) => { try { return Platform.OS === "web" ? window.localStorage.getItem(k) : null; } catch { return null; } },
  set: (k: string, v: string) => { try { if (Platform.OS === "web") window.localStorage.setItem(k, v); } catch {} },
};

// One preview at a time: a part of the song played round and round between two points,
// or a finished loop file played on repeat.
function usePreview() {
  const el = useRef<any>(null);
  const timer = useRef<any>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const stop = () => {
    clearInterval(timer.current);
    try { el.current?.pause(); } catch {}
    try { if (Platform.OS !== "web") el.current?.remove(); } catch {}
    el.current = null;
    setPlaying(null);
  };
  const play = (id: string, url: string, from = 0, to = 0) => {
    stop();
    if (Platform.OS === "web") {
      const a = new Audio(fileUrl(url));
      a.preload = "auto";
      a.loop = !to;
      a.currentTime = from;
      a.play().catch(() => {});
      el.current = a;
      if (to) timer.current = setInterval(() => { if (a.currentTime >= to - 0.03) a.currentTime = from; }, 15);
    } else {
      const p: AudioPlayer = createAudioPlayer({ uri: fileUrl(url) });
      p.loop = !to;
      if (from) p.seekTo(from).catch(() => {});
      p.play();
      el.current = p;
      if (to) timer.current = setInterval(() => { if (p.currentTime >= to - 0.05) p.seekTo(from).catch(() => {}); }, 30);
    }
    setPlaying(id);
  };
  useEffect(() => stop, []);
  return { playing, play, stop };
}

export default function LiveLoops() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const jobId = String(id);
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const { me } = useAuth();
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [secs, setSecs] = useState<Sec[]>([]);
  const [modes, setModes] = useState({ backing: true, drums: true });
  const [drumsInBacking, setDrumsInBacking] = useState(true);
  const [singers, setSingers] = useState(false);
  const [rate, setRate] = useState<44100 | 48000>(44100);
  const [bits, setBits] = useState<24 | 16>(24);
  const [res, setRes] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const pv = usePreview();

  useEffect(() => {
    getJob(jobId).then((j) => {
      setJob(j);
      const r = j.report;
      setSecs((r?.sections || []).map((s, i) => {
        const bars = (r?.downbeats || []).filter((d) => d >= s.start - 0.05 && d < s.end - 0.05).length;
        return { name: s.name, start: s.start, end: s.end, on: i < 4, length: bars > 16 ? 8 : "whole" };
      }));
    }).catch((e) => setErr(e.message || "This song couldn't be loaded."));
  }, [jobId]);

  // coming back later: show the last loops made for this song
  const signedIn = !!me;
  useEffect(() => {
    const last = store.get(`loops:${jobId}`);
    if (last && signedIn) poll(last);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId, signedIn]);

  const r = job?.report;
  const db = r?.downbeats || [];
  const title = (job?.filename || "Song").replace(/\.[^.]+$/, "");
  const paid = passActive(me) || (me?.credits || 0) > 0;
  const basic = r?.tier === "basic";
  const hasSingers = !!r?.files?.stem_backing;
  const barsOf = (s: Sec) => db.filter((d) => d >= s.start - 0.05 && d < s.end - 0.05).length;
  const chosen = secs.filter((s) => s.on);

  const nudge = (i: number, which: "start" | "end", dir: 1 | -1) => setSecs((all) => all.map((s, k) => {
    if (k !== i) return s;
    const t = s[which];
    const idx = db.findIndex((d) => Math.abs(d - t) < 0.06);
    const pos = idx >= 0 ? idx + dir : dir > 0 ? db.findIndex((d) => d > t) : db.length - 1 - [...db].reverse().findIndex((d) => d < t);
    const nt = which === "end" && pos >= db.length ? r!.duration_seconds : db[Math.max(0, Math.min(db.length - 1, pos))];
    const next = { ...s, [which]: nt };
    return next.end - next.start > 1 ? next : s;
  }));

  async function poll(lid: string) {
    try {
      let out: Result = await api(`/api/jobs/${jobId}/liveloops/${lid}`);
      setRes(out);
      while (out.status === "working") {
        await new Promise((ok) => setTimeout(ok, 1500));
        out = await api(`/api/jobs/${jobId}/liveloops/${lid}`);
        setRes(out);
      }
    } catch {}
  }

  async function extract() {
    setMsg(null);
    pv.stop();
    const m = (Object.keys(modes) as ("backing" | "drums")[]).filter((k) => modes[k]);
    if (!chosen.length) return setMsg("Choose at least one section.");
    if (!m.length) return setMsg("Choose the full backing, the drums, or both.");
    setBusy(true);
    try {
      const out: Result = await api(`/api/jobs/${jobId}/liveloops`, { method: "POST", body: JSON.stringify({
        sections: chosen.map((s) => ({ name: s.name, start: s.start, end: s.end, length: s.length })),
        modes: m, rate, bits, drums_in_backing: drumsInBacking, backing_vocals: singers && hasSingers }) });
      store.set(`loops:${jobId}`, out.id);
      setRes(out);
      if (out.status === "working") await poll(out.id);
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  }

  const download = (url: string, name: string) => {
    if (Platform.OS === "web") {
      const a = document.createElement("a");
      a.href = fileUrl(url); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    } else Linking.openURL(fileUrl(url));
  };

  const chip = (on: boolean, text: string, onPress: () => void, a11y?: string, disabled = false) => (
    <Pressable onPress={onPress} disabled={disabled} accessibilityRole="button" accessibilityLabel={a11y || text} accessibilityState={{ selected: on, disabled }}
      style={{ minHeight: 36, paddingHorizontal: 14, borderRadius: 18, justifyContent: "center", backgroundColor: on ? C.ink : C.chip, opacity: disabled ? 0.4 : 1 }}>
      <Text style={{ fontFamily: F.semibold, fontSize: 13, color: on ? "#fff" : C.ink }}>{text}</Text>
    </Pressable>
  );
  const small = (text: string, onPress: () => void, a11y: string) => (
    <Pressable onPress={onPress} accessibilityRole="button" accessibilityLabel={a11y} hitSlop={6}
      style={{ width: 32, height: 32, borderRadius: 16, backgroundColor: C.chip, alignItems: "center", justifyContent: "center" }}>
      <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{text}</Text>
    </Pressable>
  );
  const step = (n: number, text: string) => (
    <Text accessibilityRole="header" style={{ marginTop: 30, marginBottom: 10, fontFamily: F.bold, fontSize: 17, color: C.ink }}>
      <Text style={{ color: C.blue }}>{n}  </Text>{text}
    </Text>
  );
  const back = () => (router.canGoBack() ? router.back() : router.replace({ pathname: "/job/[id]", params: { id: jobId } }));

  // the song as a strip: its outline, with the sections laid over it
  const strip = useMemo(() => {
    if (!r) return null;
    const peaks = r.stem_peaks?.instrumental || r.stem_peaks?.drums || [];
    const D = r.duration_seconds;
    return (
      <View style={{ height: 64, borderRadius: 10, overflow: "hidden", backgroundColor: C.chip, marginTop: 14 }}
        accessibilityLabel={`Song outline with ${secs.length} sections`}>
        <View style={{ position: "absolute", left: 0, right: 0, top: 8, bottom: 8, flexDirection: "row", alignItems: "center", gap: 1, paddingHorizontal: 2 }}>
          {peaks.map((p, i) => <View key={i} style={{ flex: 1, height: `${Math.max(6, p * 100)}%`, borderRadius: 1, backgroundColor: "#C9CCD6" }} />)}
        </View>
        {secs.map((s, i) => (
          <Pressable key={i} onPress={() => setSecs((all) => all.map((x, k) => (k === i ? { ...x, on: !x.on } : x)))}
            accessibilityRole="button" accessibilityLabel={`${s.on ? "Leave out" : "Choose"} ${s.name}`}
            style={{ position: "absolute", top: 0, bottom: 0, left: `${(s.start / D) * 100}%`, width: `${((s.end - s.start) / D) * 100}%`,
              borderLeftWidth: 1, borderColor: "#fff", backgroundColor: s.on ? "rgba(46,68,240,0.22)" : "transparent" }}>
            <Text numberOfLines={1} style={{ margin: 4, fontFamily: F.semibold, fontSize: 10, color: s.on ? C.blue : C.muted }}>{s.name}</Text>
          </Pressable>
        ))}
      </View>
    );
  }, [r, secs]);

  const playKey = (k: string) => pv.playing === k;
  const previewSection = (s: Sec, i: number) => {
    const src = modes.backing ? job?.urls?.stem_instrumental_play : job?.urls?.stem_drums_play;
    if (!src) return;
    const k = `sec${i}`;
    if (playKey(k)) pv.stop();
    else pv.play(k, src, s.start, s.end);
  };

  return (
    <View style={{ flex: 1, backgroundColor: C.bg }}>
      <TopBar />
      <ScrollView contentContainerStyle={{ paddingBottom: 64 }}>
        <View style={{ width: "100%", maxWidth: 760, alignSelf: "center", paddingHorizontal: wide ? 32 : 18, paddingTop: 12 }}>
          <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back to the song"
            style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
            <BackIcon color={C.muted} />
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back to the song</Text>
          </Pressable>

          {!job && !err ? <ActivityIndicator style={{ marginTop: 60 }} color={C.blue} /> : null}
          {err ? <Text style={{ marginTop: 40, fontFamily: F.semibold, fontSize: 15, color: C.danger }}>{err}</Text> : null}

          {r ? (
            <>
              <Text accessibilityRole="header" style={{ marginTop: 8, fontFamily: F.bold, fontSize: wide ? 34 : 28, letterSpacing: -0.8, color: C.ink }}>Live loops</Text>
              <Text style={{ marginTop: 4, fontFamily: F.regular, fontSize: 15, color: C.muted }}>
                {title}   {Math.round(r.bpm)} BPM   {r.time_signature}
              </Text>
              <Text style={{ marginTop: 10, fontFamily: F.regular, fontSize: 15, lineHeight: 22, color: C.ink }}>
                {"Cut the song\u2019s sections into backing loops to play in Ableton Live while you play along. Every loop starts on the first beat of a bar and lasts whole bars."}
              </Text>

              {basic || !paid ? (
                <View style={{ marginTop: 24, padding: 18, borderRadius: 16, backgroundColor: C.chip, gap: 10 }}>
                  <Text style={{ fontFamily: F.bold, fontSize: 17, color: C.ink }}>Live loops are part of Unlimited</Text>
                  <Text style={{ fontFamily: F.regular, fontSize: 15, lineHeight: 22, color: C.muted }}>
                    {basic ? "This song was made on the free plan, with vocals and instrumental only. " : ""}
                    Unlimited (GH₵49 a month or GH₵399 a year) makes loops from any song you separate on it.
                  </Text>
                  <Pressable onPress={() => router.push("/plans")} accessibilityRole="button"
                    style={{ alignSelf: "flex-start", height: 46, paddingHorizontal: 20, borderRadius: 14, backgroundColor: C.blue, justifyContent: "center" }}>
                    <Text style={{ fontFamily: F.semibold, fontSize: 15, color: "#fff" }}>See Unlimited</Text>
                  </Pressable>
                </View>
              ) : !secs.length ? (
                <Text style={{ marginTop: 24, fontFamily: F.regular, fontSize: 15, color: C.muted }}>{"No sections were found in this song, so it can\u2019t be cut into loops."}</Text>
              ) : (
                <>
                  {strip}
                  {step(1, "Choose the sections")}
                  <Text style={{ marginBottom: 10, fontFamily: F.regular, fontSize: 13, color: C.muted }}>
                    Sections were found by listening to the song: rename them, and move their start and end by a bar if needed.
                  </Text>
                  {secs.map((s, i) => {
                    const bars = barsOf(s);
                    return (
                      <View key={i} style={{ paddingVertical: 12, borderTopWidth: 1, borderColor: C.line, gap: 8 }}>
                        <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                          <Pressable onPress={() => setSecs((all) => all.map((x, k) => (k === i ? { ...x, on: !x.on } : x)))}
                            accessibilityRole="checkbox" accessibilityState={{ checked: s.on }} accessibilityLabel={`Use ${s.name}`}
                            style={{ width: 26, height: 26, borderRadius: 7, borderWidth: 2, borderColor: s.on ? C.blue : "#C9CCD6",
                              backgroundColor: s.on ? C.blue : "transparent", alignItems: "center", justifyContent: "center" }}>
                            {s.on ? <Text style={{ color: "#fff", fontFamily: F.bold, fontSize: 14 }}>✓</Text> : null}
                          </Pressable>
                          <TextInput value={s.name} maxLength={40} accessibilityLabel={`Name of section ${i + 1}`}
                            onChangeText={(v) => setSecs((all) => all.map((x, k) => (k === i ? { ...x, name: v } : x)))}
                            style={{ flex: 1, minWidth: 0, fontFamily: F.semibold, fontSize: 16, color: C.ink, paddingVertical: 6,
                              borderBottomWidth: 1, borderColor: C.line }} />
                          <Pressable onPress={() => previewSection(s, i)} accessibilityRole="button"
                            accessibilityLabel={`${playKey(`sec${i}`) ? "Stop" : "Preview"} ${s.name}`}
                            style={{ width: 40, height: 40, borderRadius: 20, backgroundColor: playKey(`sec${i}`) ? C.blue : C.chip, alignItems: "center", justifyContent: "center" }}>
                            {playKey(`sec${i}`) ? <PauseIcon color="#fff" size={16} /> : <PlayIcon color={C.ink} size={16} />}
                          </Pressable>
                        </View>
                        <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted, paddingLeft: 36 }}>
                          {mmss(s.start)} to {mmss(s.end)}   {bars} {bars === 1 ? "bar" : "bars"}
                        </Text>
                        <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 6, paddingLeft: 36 }}>
                          <Text style={{ fontFamily: F.regular, fontSize: 12, color: C.muted }}>Start</Text>
                          {small("−", () => nudge(i, "start", -1), `Start of ${s.name} one bar earlier`)}
                          {small("+", () => nudge(i, "start", 1), `Start of ${s.name} one bar later`)}
                          <Text style={{ fontFamily: F.regular, fontSize: 12, color: C.muted, marginLeft: 14 }}>End</Text>
                          {small("−", () => nudge(i, "end", -1), `End of ${s.name} one bar earlier`)}
                          {small("+", () => nudge(i, "end", 1), `End of ${s.name} one bar later`)}
                        </View>
                        {s.on ? (
                          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6, paddingLeft: 36 }}>
                            {chip(s.length === "whole", "Whole section", () => setSecs((all) => all.map((x, k) => (k === i ? { ...x, length: "whole" } : x))))}
                            {[8, 4, 2].filter((n) => n < bars).map((n) => (
                              <View key={n}>{chip(s.length === n, `Best ${n} bars`, () => setSecs((all) => all.map((x, k) => (k === i ? { ...x, length: n } : x))),
                                `Best ${n}-bar loop in ${s.name}`)}</View>
                            ))}
                          </View>
                        ) : null}
                      </View>
                    );
                  })}

                  {step(2, "Choose what to extract")}
                  <View style={{ gap: 10 }}>
                    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                      {chip(modes.backing, "Full backing", () => setModes({ ...modes, backing: !modes.backing }))}
                      {chip(modes.drums, "Drums and percussion", () => setModes({ ...modes, drums: !modes.drums }))}
                    </View>
                    {modes.backing ? (
                      <View style={{ gap: 8 }}>
                        <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted }}>The band without the lead singer. For a live drummer, leave the drums out.</Text>
                        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                          {chip(drumsInBacking, "Drums in the backing", () => setDrumsInBacking(true))}
                          {chip(!drumsInBacking, "No drums", () => setDrumsInBacking(false))}
                          {chip(singers && hasSingers, singers && hasSingers ? "Backing singers in" : "Add backing singers", () => setSingers(!singers),
                            undefined, !hasSingers)}
                        </View>
                        {!hasSingers ? (
                          <Text style={{ fontFamily: F.regular, fontSize: 12, color: C.muted }}>To keep the backing singers, split lead and backing vocals on the song page first.</Text>
                        ) : null}
                      </View>
                    ) : null}
                  </View>

                  {step(3, "Choose the file format")}
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                    {chip(rate === 44100, "44.1 kHz", () => setRate(44100))}
                    {chip(rate === 48000, "48 kHz", () => setRate(48000))}
                    <View style={{ width: 8 }} />
                    {chip(bits === 24, "24-bit", () => setBits(24))}
                    {chip(bits === 16, "16-bit", () => setBits(16))}
                  </View>
                  <Text style={{ marginTop: 8, fontFamily: F.regular, fontSize: 12, color: C.muted }}>WAV files. Ableton Live opens both rates; 48 kHz suits most live audio interfaces.</Text>

                  <Pressable onPress={extract} disabled={busy} accessibilityRole="button"
                    style={({ pressed }) => ({ marginTop: 26, height: 54, borderRadius: 16, backgroundColor: C.blue, opacity: busy ? 0.6 : pressed ? 0.85 : 1,
                      flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10 })}>
                    {busy ? <ActivityIndicator color="#fff" /> : null}
                    <Text style={{ fontFamily: F.semibold, fontSize: 16, color: "#fff" }}>
                      {busy ? "Making your loops…" : `Make ${chosen.length} ${chosen.length === 1 ? "loop" : "loops"}`}
                    </Text>
                  </Pressable>
                  {msg ? <Text style={{ marginTop: 10, fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{msg}</Text> : null}
                  {res?.status === "error" ? <Text style={{ marginTop: 10, fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{res.error}</Text> : null}

                  {res?.status === "done" && res.meta ? (
                    <View style={{ marginTop: 30 }}>
                      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
                        <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 20, color: C.ink }}>Your loops</Text>
                        {res.zip_url ? (
                          <Pressable onPress={() => download(res.zip_url!, res.zip_name || "Live loops.zip")} accessibilityRole="button" accessibilityLabel="Download all loops as a ZIP"
                            style={{ height: 44, paddingHorizontal: 16, borderRadius: 14, backgroundColor: C.ink, flexDirection: "row", alignItems: "center", gap: 8 }}>
                            <DownloadIcon color="#fff" size={16} />
                            <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>Download all</Text>
                          </Pressable>
                        ) : null}
                      </View>
                      <Text style={{ marginTop: 4, fontFamily: F.regular, fontSize: 13, color: C.muted }}>
                        {res.meta.sample_rate / 1000} kHz, {res.meta.bit_depth}-bit WAV, with a tempo sheet and Ableton notes in the ZIP. Links last 6 hours; open this page again for new ones.
                      </Text>
                      {res.meta.notes.map((n, i) => <Text key={i} style={{ marginTop: 6, fontFamily: F.regular, fontSize: 13, color: C.ink }}>{n}</Text>)}
                      {res.meta.loops.map((l, i) => {
                        const tone = l.repeat.label === "seamless" ? "#1E8A4C" : l.repeat.label === "close" ? "#B7791F" : C.danger;
                        const badge = l.repeat.label === "seamless" ? "Repeats naturally" : l.repeat.label === "close" ? "Nearly repeats" :
                          l.repeat.label === "changes" ? "Music changes at the loop point" : "Repeat not checked";
                        return (
                          <View key={i} style={{ marginTop: 14, padding: 16, borderRadius: 16, borderWidth: 1, borderColor: C.line, gap: 8 }}>
                            <Text style={{ fontFamily: F.bold, fontSize: 17, color: C.ink }}>{l.name}</Text>
                            <Text style={{ fontFamily: F.regular, fontSize: 14, color: C.ink }}>
                              {l.steady ? `${l.bpm} BPM` : `About ${Math.round(l.bpm)} BPM (the band moves)`}   {l.bars} bars{l.time_signature ? `   ${l.time_signature}` : ""}   {mmss(l.start)} to {mmss(l.end)}
                            </Text>
                            <Text style={{ fontFamily: F.semibold, fontSize: 13, color: tone }}>{badge}</Text>
                            <Text style={{ fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>{l.repeat.text}</Text>
                            {l.drums_quality?.text ? <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted }}>Drums: {l.drums_quality.text}</Text> : null}
                            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 4 }}>
                              {(["backing", "drums"] as const).filter((m) => l.urls[m]).map((m) => {
                                const k = `loop${i}${m}`;
                                const label = m === "backing" ? "Backing" : "Drums";
                                return (
                                  <View key={m} style={{ flexDirection: "row", gap: 6 }}>
                                    <Pressable onPress={() => (playKey(k) ? pv.stop() : pv.play(k, l.urls[m]))} accessibilityRole="button"
                                      accessibilityLabel={`${playKey(k) ? "Stop" : "Play"} ${l.name} ${label} on repeat`}
                                      style={{ height: 40, paddingHorizontal: 14, borderRadius: 12, backgroundColor: playKey(k) ? C.blue : C.chip,
                                        flexDirection: "row", alignItems: "center", gap: 6 }}>
                                      {playKey(k) ? <PauseIcon color="#fff" size={14} /> : <PlayIcon color={C.ink} size={14} />}
                                      <Text style={{ fontFamily: F.semibold, fontSize: 13, color: playKey(k) ? "#fff" : C.ink }}>{label}</Text>
                                    </Pressable>
                                    <Pressable onPress={() => download(l.urls[m], l.file_names[m])} accessibilityRole="button"
                                      accessibilityLabel={`Download ${l.name} ${label}`}
                                      style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: C.chip, alignItems: "center", justifyContent: "center" }}>
                                      <DownloadIcon color={C.ink} size={16} />
                                    </Pressable>
                                  </View>
                                );
                              })}
                            </View>
                          </View>
                        );
                      })}
                    </View>
                  ) : null}
                </>
              )}
            </>
          ) : null}
        </View>
      </ScrollView>
    </View>
  );
}
