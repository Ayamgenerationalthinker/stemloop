import { useEffect, useMemo, useRef, useState } from "react";
import { View, Text, Pressable, ScrollView, ActivityIndicator, Platform, TextInput, Linking, useWindowDimensions } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { createAudioPlayer, AudioPlayer } from "expo-audio";
import { getJob, Job, fileUrl } from "@/api";
import { api, useAuth, passActive } from "@/auth";
import TopBar from "@/components/TopBar";
import { BackIcon, PlayIcon, PauseIcon, DownloadIcon } from "@/components/Icon";
import { C, F, WIDE } from "@/theme";

type Sec = { name: string; start: number; end: number; on: boolean };
type Loop = {
  name: string; start: number; end: number; bars: number; bpm: number; steady: boolean;
  time_signature: string | null; status: { label: string; title: string; text: string };
  urls: Record<string, string>; file_names: Record<string, string>;
};
type Result = { status: string; error?: string; id: string; meta?: { loops: Loop[]; sample_rate: number; bit_depth: number };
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
  const [length, setLength] = useState<2 | 4 | 8>(4);
  const [rate, setRate] = useState<44100 | 48000>(44100);
  const [res, setRes] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const pv = usePreview();

  useEffect(() => {
    getJob(jobId).then((j) => {
      setJob(j);
      const r = j.report;
      setSecs((r?.sections || []).map((s, i) => ({ name: s.name, start: s.start, end: s.end, on: i < 3 })));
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
  const title = (job?.filename || "Song").replace(/\.[^.]+$/, "");
  const paid = passActive(me) || (me?.credits || 0) > 0;
  const basic = r?.tier === "basic";
  const chosen = secs.filter((s) => s.on);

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
    if (!chosen.length) return setMsg("Tick at least one part of the song.");
    setBusy(true);
    try {
      const out: Result = await api(`/api/jobs/${jobId}/liveloops`, { method: "POST", body: JSON.stringify({
        sections: chosen.map((s) => ({ name: s.name, start: s.start, end: s.end, length })), rate, bits: 24 }) });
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
    // the percussion alone once a loop has been made for this song; before that, the song itself
    const src = job?.urls?.stem_percussion_play || job?.urls?.stem_instrumental_play;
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
                {"Take the song\u2019s percussion loop (the bell, shaker and hits that repeat all through) from any part, with no drums, ready for Ableton Live."}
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
                  {step(1, "Tick the parts you want")}
                  {secs.map((s, i) => (
                    <View key={i} style={{ minHeight: 60, flexDirection: "row", alignItems: "center", gap: 12, borderTopWidth: 1, borderColor: C.line, paddingVertical: 8 }}>
                      <Pressable onPress={() => setSecs((all) => all.map((x, k) => (k === i ? { ...x, on: !x.on } : x)))}
                        accessibilityRole="checkbox" accessibilityState={{ checked: s.on }} accessibilityLabel={`Use ${s.name}`}
                        style={{ width: 28, height: 28, borderRadius: 8, borderWidth: 2, borderColor: s.on ? C.blue : "#C9CCD6",
                          backgroundColor: s.on ? C.blue : "transparent", alignItems: "center", justifyContent: "center" }}>
                        {s.on ? <Text style={{ color: "#fff", fontFamily: F.bold, fontSize: 15 }}>✓</Text> : null}
                      </Pressable>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <TextInput value={s.name} maxLength={40} accessibilityLabel={`Name of part ${i + 1}`}
                          onChangeText={(v) => setSecs((all) => all.map((x, k) => (k === i ? { ...x, name: v } : x)))}
                          style={{ fontFamily: F.semibold, fontSize: 16, color: C.ink, paddingVertical: 2 }} />
                        <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted }}>{mmss(s.start)} to {mmss(s.end)}</Text>
                      </View>
                      <Pressable onPress={() => previewSection(s, i)} accessibilityRole="button"
                        accessibilityLabel={`${playKey(`sec${i}`) ? "Stop" : "Hear"} ${s.name}`}
                        style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: playKey(`sec${i}`) ? C.blue : C.chip, alignItems: "center", justifyContent: "center" }}>
                        {playKey(`sec${i}`) ? <PauseIcon color="#fff" size={16} /> : <PlayIcon color={C.ink} size={16} />}
                      </Pressable>
                    </View>
                  ))}

                  {step(2, "Choose the loop length")}
                  <View style={{ flexDirection: "row", gap: 8 }}>
                    {([2, 4, 8] as const).map((n) => <View key={n}>{chip(length === n, `${n} bars`, () => setLength(n))}</View>)}
                  </View>
                  <Text style={{ marginTop: 8, fontFamily: F.regular, fontSize: 13, color: C.muted }}>
                    {"Unmix picks the bars where the loop runs most cleanly. No kick, snare, toms or cymbals, and no other instruments."}
                  </Text>
                  <View style={{ marginTop: 14, flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                    <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted }}>WAV, 24-bit, at</Text>
                    {chip(rate === 44100, "44.1 kHz", () => setRate(44100))}
                    {chip(rate === 48000, "48 kHz", () => setRate(48000))}
                  </View>

                  <Pressable onPress={extract} disabled={busy} accessibilityRole="button"
                    style={({ pressed }) => ({ marginTop: 26, height: 56, borderRadius: 16, backgroundColor: C.blue, opacity: busy ? 0.6 : pressed ? 0.85 : 1,
                      flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10 })}>
                    {busy ? <ActivityIndicator color="#fff" /> : null}
                    <Text style={{ fontFamily: F.semibold, fontSize: 17, color: "#fff" }}>
                      {busy ? "Getting the loops…" : `Get ${chosen.length} ${chosen.length === 1 ? "loop" : "loops"}`}
                    </Text>
                  </Pressable>
                  {msg ? <Text style={{ marginTop: 10, fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{msg}</Text> : null}
                  {res?.status === "error" ? <Text style={{ marginTop: 10, fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{res.error}</Text> : null}

                  {res?.status === "done" && res.meta ? (
                    <View style={{ marginTop: 32 }}>
                      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 10 }}>
                        <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 22, color: C.ink }}>Your loops</Text>
                        {res.zip_url ? (
                          <Pressable onPress={() => download(res.zip_url!, res.zip_name || "Live loops.zip")} accessibilityRole="button" accessibilityLabel="Download all loops as a ZIP"
                            style={{ height: 44, paddingHorizontal: 16, borderRadius: 14, backgroundColor: C.ink, flexDirection: "row", alignItems: "center", gap: 8 }}>
                            <DownloadIcon color="#fff" size={16} />
                            <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>Download all</Text>
                          </Pressable>
                        ) : null}
                      </View>
                      {res.meta.loops.map((l, i) => {
                        const k = `loop${i}`;
                        const dot = l.status.label === "good" ? "#1E8A4C" : l.status.label === "check" ? "#B7791F" : C.danger;
                        return (
                          <View key={i} style={{ marginTop: 12, padding: 16, borderRadius: 16, borderWidth: 1, borderColor: C.line, gap: 6 }}>
                            <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
                              <View style={{ flex: 1, minWidth: 0 }}>
                                <Text style={{ fontFamily: F.bold, fontSize: 17, color: C.ink }}>{l.name}</Text>
                                <Text style={{ fontFamily: F.regular, fontSize: 14, color: C.muted }}>
                                  {l.steady ? `${l.bpm} BPM` : `About ${Math.round(l.bpm)} BPM`}   {l.bars} bars{l.time_signature ? `   ${l.time_signature}` : ""}
                                </Text>
                              </View>
                              <Pressable onPress={() => (playKey(k) ? pv.stop() : pv.play(k, l.urls.loop))} accessibilityRole="button"
                                accessibilityLabel={`${playKey(k) ? "Stop" : "Play"} the ${l.name} loop`}
                                style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: playKey(k) ? C.blue : C.chip, alignItems: "center", justifyContent: "center" }}>
                                {playKey(k) ? <PauseIcon color="#fff" size={18} /> : <PlayIcon color={C.ink} size={18} />}
                              </Pressable>
                              <Pressable onPress={() => download(l.urls.loop, l.file_names.loop)} accessibilityRole="button"
                                accessibilityLabel={`Download the ${l.name} loop`}
                                style={{ width: 48, height: 48, borderRadius: 24, backgroundColor: C.chip, alignItems: "center", justifyContent: "center" }}>
                                <DownloadIcon color={C.ink} size={18} />
                              </Pressable>
                            </View>
                            <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: dot }} />
                              <Text style={{ fontFamily: F.semibold, fontSize: 13, color: dot }}>{l.status.title}</Text>
                            </View>
                            {l.status.label !== "good" ? <Text style={{ fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>{l.status.text}</Text> : null}
                          </View>
                        );
                      })}
                      <Text style={{ marginTop: 12, fontFamily: F.regular, fontSize: 12, color: C.muted }}>
                        {res.meta.sample_rate / 1000} kHz, {res.meta.bit_depth}-bit WAV. The ZIP adds a tempo sheet and a short guide for Ableton Live. Links last 6 hours.
                      </Text>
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
