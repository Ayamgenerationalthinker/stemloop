import { useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, ActivityIndicator, Platform, Share, useWindowDimensions } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useAudioPlayer, useAudioPlayerStatus, setAudioModeAsync } from "expo-audio";
import { getJob, fileUrl, Job, API } from "@/api";
import { saveRecent } from "@/recent";
import { download } from "@/download";
import Ring from "@/components/Ring";
import Wave from "@/components/Wave";
import TopBar from "@/components/TopBar";
import { PlayIcon, PauseIcon, DownloadIcon, BackIcon } from "@/components/Icon";
import { C, F, WIDE, STEM, STEM_ORDER, tint } from "@/theme";

const STAGE_TEXT: Record<string, string> = {
  "waiting for a GPU": "Waiting to start", starting: "Getting ready", loading: "Getting ready",
  separating: "Separating the instruments", "taking out the loop": "Taking out the loop",
  "cleaning the loop": "Cleaning the loop", "saving stems": "Saving the stems",
  "finding the tempo": "Finding the tempo", "making the click": "Making the click track",
  "finishing the loop": "Finishing up", "uploading results": "Almost done",
};
const STEPS = ["Separating the instruments", "Saving the stems", "Finding the tempo", "Making the click track"];

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function JobScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const [job, setJob] = useState<Job | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [playing, setPlaying] = useState<string | null>(null); // key of what's loaded
  const [withClick, setWithClick] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const player = useAudioPlayer(null);
  const status = useAudioPlayerStatus(player);
  const [minsLeft, setMinsLeft] = useState<number | null>(null);

  useEffect(() => { setAudioModeAsync({ playsInSilentMode: true }).catch(() => {}); }, []);

  // poll until finished
  useEffect(() => {
    let stop = false;
    const t0 = Date.now();
    const tick = async () => {
      try {
        const j = await getJob(String(id));
        if (stop) return;
        setJob(j); setErr(null);
        const pct = j.progress || 0;
        const elapsed = (Date.now() - t0) / 1000;
        setMinsLeft(pct > 8 && pct < 100 ? Math.max(1, Math.round(((elapsed / pct) * (100 - pct)) / 60)) : null);
        if (j.status === "done" && j.report) {
          saveRecent({ id: String(id), title: j.filename.replace(/\.[^.]+$/, ""), bpm: j.report.bpm, at: Date.now() });
        }
        if (["done", "error", "deleted"].includes(j.status)) return;
      } catch (e: any) {
        if (stop) return;
        setErr(e.message);
        if (e.message.startsWith("This song")) return;
      }
      setTimeout(tick, 2500);
    };
    tick();
    return () => { stop = true; player.pause(); };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const u = job?.urls || {};
  const title = (job?.filename || "").replace(/\.[^.]+$/, "");
  const isLoop = playing === "loop" || playing === "loop_click";

  const toggle = (key: string, path?: string) => {
    if (!path) return;
    if (playing === key) {
      if (status.playing) player.pause();
      else player.play();
      return;
    }
    player.replace({ uri: fileUrl(path) });
    player.play();
    setPlaying(key);
  };
  const seek = (key: string, f: number) => { if (playing === key && status.duration) player.seekTo(f * status.duration); };

  const setClick = (on: boolean) => {
    setWithClick(on);
    if (isLoop) {
      const t = status.currentTime;
      player.replace({ uri: fileUrl(u[on ? "loop_click_mp3" : "loop_mp3"]) });
      player.seekTo(t).finally(() => player.play());
      setPlaying(on ? "loop_click" : "loop");
    }
  };

  const save = async (key: string, path: string | undefined, name: string) => {
    if (!path) return;
    setBusy(key);
    try { await download(fileUrl(path), name); } finally { setBusy(null); }
  };

  const share = async () => {
    const link = Platform.OS === "web" ? window.location.href : `${API}/job/${id}`;
    try { await Share.share({ message: `${title}: stems on Unmix ${link}` }); } catch {}
  };

  const back = () => (router.canGoBack() ? router.back() : router.replace("/"));
  const column = { width: "100%" as const, maxWidth: wide ? 880 : 560, alignSelf: "center" as const, paddingHorizontal: wide ? 20 : 22 };

  // ---------- states ----------
  if (!job || job.status === "error" || job.status === "deleted") {
    const text = !job ? err : job.status === "deleted"
      ? "This song was removed after 7 days. Upload it again to get new files."
      : job.error || "This song couldn't be processed. Try another file.";
    return (
      <View style={{ flex: 1 }}>
        <TopBar />
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 24 }}>
          {text ? <Message text={text} onBack={back} /> : <ActivityIndicator color={C.blue} />}
        </View>
      </View>
    );
  }
  if (job.status !== "done" || !job.report) {
    const pct = Math.max(1, job.progress || 0);
    const stage = STAGE_TEXT[job.stage || ""] || "Getting ready";
    const at = Math.max(0, STEPS.indexOf(stage));
    return (
      <View style={{ flex: 1 }}>
        <TopBar />
        <ScrollView contentContainerStyle={{ flexGrow: 1 }}>
          <View style={[column, { flex: 1, paddingTop: wide ? 64 : 36, paddingBottom: 28, alignItems: "center" }]}>
            <Ring pct={pct} sub={minsLeft ? `about ${minsLeft} min left` : "starting"} />
            <Text numberOfLines={2} style={{ marginTop: 26, textAlign: "center", fontFamily: F.bold, fontSize: 24, letterSpacing: -0.5, color: C.ink }}>{title}</Text>
            <View style={{ marginTop: 22, gap: 12, alignSelf: "center" }}>
              {STEPS.map((s, i) => {
                const done = i < at, now = i === at;
                return (
                  <View key={s} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
                    <View style={{ width: 20, height: 20, borderRadius: 10, alignItems: "center", justifyContent: "center",
                      backgroundColor: done ? C.blue : "transparent", borderWidth: done ? 0 : 2, borderColor: now ? C.blue : C.line }}>
                      {done ? <Text style={{ color: "#fff", fontSize: 11, fontFamily: F.bold }}>✓</Text> : null}
                    </View>
                    <Text style={{ fontFamily: now ? F.semibold : F.regular, fontSize: 15, color: done || now ? C.ink : C.muted }}>{s}</Text>
                  </View>
                );
              })}
            </View>
            <Text style={{ marginTop: "auto", paddingTop: 32, textAlign: "center", fontFamily: F.regular, fontSize: 13, lineHeight: 20, color: C.muted }}>
              You can leave this page. The song keeps processing and waits in Your songs.
            </Text>
          </View>
        </ScrollView>
      </View>
    );
  }

  const r = job.report;
  const loopOn = isLoop && status.playing;
  const stems = STEM_ORDER.filter((k) => u[`stem_${k}_mp3`]);

  return (
    <View style={{ flex: 1 }}>
      <TopBar />
      <ScrollView contentContainerStyle={{ paddingBottom: 48 }}>
        <View style={[column, { paddingTop: 12 }]}>
          <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
            style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
            <BackIcon color={C.muted} />
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Your songs</Text>
          </Pressable>

          {/* title, facts and the main actions */}
          <View style={{ marginTop: 8, flexDirection: wide ? "row" : "column", alignItems: wide ? "flex-end" : "stretch", gap: 18 }}>
            <View style={{ flex: wide ? 1 : undefined }}>
              <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: wide ? 38 : 30, lineHeight: wide ? 42 : 34, letterSpacing: -1, color: C.ink }}>{title}</Text>
              <View style={{ marginTop: 12, flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                {[`${Math.round(r.bpm)} BPM`, r.time_signature, fmt(r.duration_seconds)].map((t) => (
                  <View key={t} style={{ height: 30, paddingHorizontal: 12, borderRadius: 15, backgroundColor: C.chip, justifyContent: "center" }}>
                    <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.ink }}>{t}</Text>
                  </View>
                ))}
              </View>
            </View>
            <View style={{ flexDirection: "row", gap: 10 }}>
              <Pressable onPress={() => save("all", u.all_zip, `${title} - stems.zip`)} accessibilityRole="button" accessibilityLabel="Download all"
                style={({ pressed }) => ({ flex: wide ? undefined : 1, height: 50, paddingHorizontal: 22, borderRadius: 16, backgroundColor: C.blue, opacity: pressed ? 0.85 : 1,
                  flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 })}>
                {busy === "all" ? <ActivityIndicator color={C.onBlue} /> : <>
                  <DownloadIcon color={C.onBlue} size={18} />
                  <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.onBlue }}>Download all</Text>
                </>}
              </Pressable>
              <Pressable onPress={share} accessibilityRole="button" accessibilityLabel="Share"
                style={({ pressed }) => ({ height: 50, paddingHorizontal: 20, borderRadius: 16, backgroundColor: C.chip, opacity: pressed ? 0.85 : 1, alignItems: "center", justifyContent: "center" })}>
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>Share</Text>
              </Pressable>
            </View>
          </View>
          {r.warnings.filter((w) => !w.includes("loop")).map((w) => (
            <Text key={w} style={{ marginTop: 14, fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>{w}</Text>
          ))}

          {/* the loop (only when the server made one) */}
          {u.loop_mp3 ? (
            <View style={{ marginTop: 24, borderRadius: 24, backgroundColor: C.card, padding: 20, gap: 16 }}>
              <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                <View style={{ flex: 1, paddingRight: 12 }}>
                  <Text style={{ fontFamily: F.bold, fontSize: 18, color: C.cardInk }}>The loop</Text>
                  <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.cardMuted }}>From the song, full length</Text>
                </View>
                <Pressable onPress={() => toggle(withClick ? "loop_click" : "loop", u[withClick ? "loop_click_mp3" : "loop_mp3"])}
                  accessibilityRole="button" accessibilityLabel={loopOn ? "Pause the loop" : "Play the loop"}
                  style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: C.blue, alignItems: "center", justifyContent: "center" }}>
                  {loopOn ? <PauseIcon color={C.onBlue} /> : <PlayIcon color={C.onBlue} />}
                </Pressable>
              </View>
              <Wave peaks={r.loop_peaks?.length ? r.loop_peaks : Array(48).fill(0.15)} progress={isLoop && status.duration ? status.currentTime / status.duration : 0}
                color={C.cardLine} played={C.blue} onSeek={(f) => { if (isLoop && status.duration) player.seekTo(f * status.duration); }} label="Loop position" />
              <View style={{ flexDirection: "row", gap: 8 }}>
                <Pressable onPress={() => setClick(!withClick)} accessibilityRole="switch" accessibilityState={{ checked: withClick }}
                  style={{ flex: 1, height: 46, borderRadius: 14, borderWidth: 1, borderColor: C.cardLine, alignItems: "center", justifyContent: "center" }}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.cardInk }}>{withClick ? "Click on" : "Click off"}</Text>
                </Pressable>
                <Pressable onPress={() => save("dl_loop", u[withClick ? "loop_click_mp3" : "loop_mp3"], `${title} - loop.mp3`)} accessibilityRole="button"
                  style={{ flex: 1, height: 46, borderRadius: 14, backgroundColor: C.blue, alignItems: "center", justifyContent: "center" }}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.onBlue }}>Download loop</Text>
                </Pressable>
              </View>
            </View>
          ) : null}

          {/* stems */}
          <View style={{ marginTop: 28, gap: 10 }}>
            {stems.map((k) => {
              const s = STEM[k];
              const on = playing === k && status.playing;
              const prog = playing === k && status.duration ? status.currentTime / status.duration : 0;
              const peaks = r.stem_peaks?.[k] || Array(64).fill(0.25);
              return (
                <View key={k} style={{ borderRadius: 20, borderWidth: 1, borderColor: on ? tint(s.color, 0.5) : C.line,
                  padding: 14, paddingLeft: 16, flexDirection: "row", alignItems: "center", gap: 14 }}>
                  <Pressable onPress={() => toggle(k, u[`stem_${k}_mp3`])} accessibilityRole="button"
                    accessibilityLabel={`${on ? "Pause" : "Play"} ${s.title}`}
                    style={{ width: 46, height: 46, borderRadius: 23, backgroundColor: s.color, alignItems: "center", justifyContent: "center" }}>
                    {on ? <PauseIcon size={16} color="#fff" /> : <PlayIcon size={16} color="#fff" />}
                  </Pressable>
                  <View style={{ width: wide ? 190 : undefined, flex: wide ? undefined : 1 }}>
                    <Text style={{ fontFamily: F.semibold, fontSize: 16, color: C.ink }}>{s.title}</Text>
                    <Text numberOfLines={1} style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.muted }}>
                      {playing === k ? `${fmt(status.currentTime)} / ${fmt(status.duration || r.duration_seconds)}` : s.note}
                    </Text>
                  </View>
                  {wide ? (
                    <View style={{ flex: 1 }}>
                      <Wave peaks={peaks} progress={prog} color={tint(s.color, 0.28)} played={s.color} height={38} gap={2}
                        onSeek={(f) => seek(k, f)} label={`${s.title} position`} />
                    </View>
                  ) : null}
                  <Pressable onPress={() => save(k, u[`stem_${k}_mp3`], `${title} - ${s.title}.mp3`)}
                    accessibilityRole="button" accessibilityLabel={`Download ${s.title}`}
                    style={({ hovered, pressed }: any) => ({ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center",
                      backgroundColor: hovered || pressed ? C.chip : "transparent" })}>
                    {busy === k ? <ActivityIndicator color={C.muted} /> : <DownloadIcon color={C.ink} />}
                  </Pressable>
                  {!wide && playing === k ? (
                    <View pointerEvents="none" style={{ position: "absolute", left: 16, right: 16, bottom: 6, height: 3, borderRadius: 2, backgroundColor: tint(s.color, 0.2) }}>
                      <View style={{ height: 3, width: `${prog * 100}%`, borderRadius: 2, backgroundColor: s.color }} />
                    </View>
                  ) : null}
                </View>
              );
            })}

            {/* click track */}
            <View style={{ borderRadius: 20, backgroundColor: "#F6F7FA", padding: 14, paddingLeft: 16, flexDirection: "row", alignItems: "center", gap: 14 }}>
              <Pressable onPress={() => toggle("click", u.click_song_mp3)} accessibilityRole="button"
                accessibilityLabel={`${playing === "click" && status.playing ? "Pause" : "Play"} click track`}
                style={{ width: 46, height: 46, borderRadius: 23, backgroundColor: C.bg, borderWidth: 1, borderColor: C.line, alignItems: "center", justifyContent: "center" }}>
                {playing === "click" && status.playing ? <PauseIcon size={16} color={C.ink} /> : <PlayIcon size={16} color={C.ink} />}
              </Pressable>
              <View style={{ flex: 1 }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 16, color: C.ink }}>Click track</Text>
                <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.muted }}>
                  {`On the beat at ${Math.round(r.bpm)} BPM, whole song`}
                </Text>
              </View>
              <Pressable onPress={() => save("click", u.click_song_mp3, `${title} - click.mp3`)} accessibilityRole="button" accessibilityLabel="Download click track"
                style={{ width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" }}>
                {busy === "click" ? <ActivityIndicator color={C.muted} /> : <DownloadIcon color={C.ink} />}
              </Pressable>
            </View>
          </View>

          <Text style={{ marginTop: 18, fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>
            Files are kept for 7 days. MP3 at 320 kbps.
          </Text>
        </View>
      </ScrollView>
    </View>
  );
}

function Message({ text, onBack }: { text: string; onBack: () => void }) {
  return (
    <View style={{ alignItems: "center", gap: 18, maxWidth: 340 }}>
      <Text style={{ textAlign: "center", fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.ink }}>{text}</Text>
      <Pressable onPress={onBack} accessibilityRole="button"
        style={{ height: 50, paddingHorizontal: 24, borderRadius: 16, backgroundColor: C.blue, alignItems: "center", justifyContent: "center" }}>
        <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.onBlue }}>Back to your songs</Text>
      </Pressable>
    </View>
  );
}
