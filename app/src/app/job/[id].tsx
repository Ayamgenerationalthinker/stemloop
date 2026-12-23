import { useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, ActivityIndicator, Platform, Share, useWindowDimensions } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useAudioPlayer, useAudioPlayerStatus, setAudioModeAsync } from "expo-audio";
import { getJob, fileUrl, Job, API } from "@/api";
import { api } from "@/auth";
import { saveRecent } from "@/recent";
import { download } from "@/download";
import Ring from "@/components/Ring";
import Wave from "@/components/Wave";
import MixerView from "@/mixer/MixerView";
import InstrumentIcon from "@/components/InstrumentIcon";
import TopBar from "@/components/TopBar";
import { PlayIcon, PauseIcon, DownloadIcon, BackIcon } from "@/components/Icon";
import { C, F, WIDE, STEM, STEM_ORDER } from "@/theme";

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
  const [exportOpen, setExportOpen] = useState(false);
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
      ? "This song's files were removed after their keep time. Upload it again to get new files."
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
  const basic = r.tier === "basic";              // a free-plan song: vocals and the rest only
  const unlock = () => router.push("/plans");
  const loopOn = isLoop && status.playing;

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
                {[r.key ? `Key ${r.key}` : null, `${Math.round(r.bpm)} BPM`, r.time_signature, fmt(r.duration_seconds)].filter((t): t is string => !!t).map((t) => (
                  <View key={t} style={{ height: 30, paddingHorizontal: 12, borderRadius: 15, backgroundColor: C.chip, justifyContent: "center" }}>
                    <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.ink }}>{t}</Text>
                  </View>
                ))}
              </View>
            </View>
            <View style={{ flexDirection: "row", gap: 10 }}>
              <Pressable onPress={() => (basic ? unlock() : setExportOpen(true))} accessibilityRole="button" accessibilityLabel={basic ? "Export, part of Unlimited" : "Export"}
                style={({ pressed }) => ({ flex: wide ? undefined : 1, height: 50, paddingHorizontal: 24, borderRadius: 16, backgroundColor: C.blue, opacity: pressed ? 0.85 : 1,
                  flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 })}>
                <DownloadIcon color={C.onBlue} size={18} />
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.onBlue }}>Export</Text>
              </Pressable>
              {!basic && r.chords?.length ? (
                <Pressable onPress={() => router.push({ pathname: "/chart/[id]", params: { id: String(id) } })} accessibilityRole="button"
                  style={({ pressed }) => ({ height: 50, paddingHorizontal: 18, borderRadius: 16, backgroundColor: C.chip, opacity: pressed ? 0.85 : 1, alignItems: "center", justifyContent: "center" })}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>Chart</Text>
                </Pressable>
              ) : null}
              {!basic && r.sections?.length ? (
                <Pressable onPress={() => router.push({ pathname: "/loops/[id]", params: { id: String(id) } })} accessibilityRole="button"
                  style={({ pressed }) => ({ height: 50, paddingHorizontal: 18, borderRadius: 16, backgroundColor: C.chip, opacity: pressed ? 0.85 : 1, alignItems: "center", justifyContent: "center" })}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>Live loops</Text>
                </Pressable>
              ) : null}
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

          {/* mixer: every part together, each with its own volume */}
          <View style={{ marginTop: 26 }}>
            <MixerView key={`${id}-${u.stem_lead_mp3 ? "split" : "one"}`} wide={wide} busy={busy} basic={basic} onUnlock={unlock} exportOpen={exportOpen} setExportOpen={setExportOpen} zipUrl={u.all_zip}
              song={{ id: String(id), title, duration: r.duration_seconds, bpm: r.bpm, meter: r.meter || Number(r.time_signature?.split("/")[0]) || 4,
                key: r.key, downbeats: r.downbeats || [], chords: (r.chords || []) as [number, number, string][], sections: r.sections || [] }}
              parts={[
                // once the vocals are split, lead + backing replace the combined vocals
                ...STEM_ORDER.filter((k) => (basic || k !== "instrumental") && u[`stem_${k}_mp3`]
                  && !(k === "vocals" && u.stem_lead_mp3 && u.stem_backing_mp3)).map((k) => ({
                  // listen to the light stream; older songs only have the full-quality MP3
                  key: k, color: STEM[k].color, url: fileUrl(u[`stem_${k}_play`] || u[`stem_${k}_mp3`]), peaks: r.stem_peaks?.[k],
                  title: k === "other" && (u.stem_piano_mp3 || u.stem_guitar_mp3) ? "Other instruments" : STEM[k].title,
                  note: k === "other" && (u.stem_piano_mp3 || u.stem_guitar_mp3) ? "Horns, strings, pads and the rest" : STEM[k].note,
                })),
                ...(u.click_song_mp3 ? [{ key: "click", color: STEM.click.color, url: fileUrl(u.click_song_play || u.click_song_mp3), title: STEM.click.title,
                  note: "A click on every beat, in time with the song", startGain: 0 }] : []),
              ]}
              onDownload={(p) => save(p.key, p.key === "click" ? u.click_song_mp3 : u[`stem_${p.key}_mp3`], `${title} - ${p.title}.mp3`)} />
          </View>

          {!basic && u.stem_vocals_mp3 && !u.stem_lead_mp3 ? <SplitVoices id={String(id)} onDone={setJob} /> : null}

          {/* the instrumental is a ready-made mix of everything but the vocals: download only */}
          {u.stem_instrumental_mp3 && !basic ? (
            <View style={{ marginTop: 10, borderRadius: 20, backgroundColor: "#F6F7FA", paddingVertical: 12, paddingHorizontal: 14,
              flexDirection: "row", alignItems: "center", gap: 12 }}>
              <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: C.bg, alignItems: "center", justifyContent: "center" }}>
                <InstrumentIcon name="instrumental" color={C.ink} size={21} />
              </View>
              <View style={{ flex: 1 }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 16, color: C.ink }}>Instrumental</Text>
                <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.muted }}>The whole song without vocals, as one track</Text>
              </View>
              <Pressable onPress={() => save("instrumental", u.stem_instrumental_mp3, `${title} - Instrumental.mp3`)}
                accessibilityRole="button" accessibilityLabel="Download instrumental"
                style={({ pressed }) => ({ height: 40, paddingHorizontal: 16, borderRadius: 14, backgroundColor: C.bg, borderWidth: 1, borderColor: C.line,
                  flexDirection: "row", alignItems: "center", gap: 6, opacity: pressed ? 0.8 : 1 })}>
                {busy === "instrumental" ? <ActivityIndicator color={C.muted} /> : <>
                  <DownloadIcon color={C.ink} size={17} />
                  <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.ink }}>Download</Text>
                </>}
              </Pressable>
            </View>
          ) : null}

          <Text style={{ marginTop: 18, fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>
            {`Files are kept for ${job.keep_days || 7} days. Downloads are MP3 at 320 kbps${basic ? "" : ", or 24-bit in the Studio pack"}.`}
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

// Split the vocals into the lead singer and the backing vocals (Unlimited). On a GPU this takes about a minute.
function SplitVoices({ id, onDone }: { id: string; onDone: (j: Job) => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const start = async () => {
    setBusy(true); setMsg(null);
    try {
      let r = await api(`/api/jobs/${id}/voices`, { method: "POST" });
      while (r.status === "working") {
        await new Promise((res) => setTimeout(res, 2500));
        r = await api(`/api/jobs/${id}/voices`);
      }
      if (r.status !== "done") throw new Error(r.error || "The split didn't work. Try again.");
      onDone(await getJob(id));
    } catch (e: any) {
      setMsg(e.message); setBusy(false);
    }
  };
  return (
    <View style={{ marginTop: 10, borderRadius: 20, borderWidth: 1, borderColor: C.line, padding: 14, flexDirection: "row", alignItems: "center", gap: 12 }}>
      <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: "#F1EBFD", alignItems: "center", justifyContent: "center" }}>
        <InstrumentIcon name="backing" color="#A35BE8" size={21} />
      </View>
      <View style={{ flex: 1 }}>
        <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>Lead and backing vocals</Text>
        <Text accessibilityLiveRegion="polite" style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, lineHeight: 18, color: msg ? C.danger : C.muted }}>
          {msg || (busy ? "Splitting the voices. This takes about a minute." : "Hear the main singer and the choir separately.")}
        </Text>
      </View>
      <Pressable onPress={start} disabled={busy} accessibilityRole="button" accessibilityLabel="Split lead and backing vocals"
        style={({ pressed }) => ({ height: 42, paddingHorizontal: 16, borderRadius: 14, backgroundColor: C.ink, opacity: busy ? 0.5 : pressed ? 0.85 : 1,
          alignItems: "center", justifyContent: "center" })}>
        {busy ? <ActivityIndicator color="#fff" /> : <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>Split</Text>}
      </Pressable>
    </View>
  );
}
