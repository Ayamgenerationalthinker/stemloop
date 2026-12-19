import { useEffect, useState } from "react";
import { View, Text, Pressable, ScrollView, ActivityIndicator, Platform, Share } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import { useAudioPlayer, useAudioPlayerStatus, setAudioModeAsync } from "expo-audio";
import { getJob, fileUrl, Job, API } from "@/api";
import { saveRecent } from "@/recent";
import { download } from "@/download";
import Ring from "@/components/Ring";
import Wave from "@/components/Wave";
import Logo from "@/components/Logo";
import { PlayIcon, PauseIcon, DownloadIcon, BackIcon } from "@/components/Icon";
import { C, F } from "@/theme";

const STEMS = [
  { key: "vocals", title: "Vocals only" },
  { key: "instrumental", title: "Instrumental" },
  { key: "drums", title: "Drums" },
  { key: "bass", title: "Bass" },
  { key: "other", title: "Keys and other instruments" },
];

const STAGE_TEXT: Record<string, string> = {
  "waiting for a GPU": "Waiting to start", starting: "Getting ready", loading: "Getting ready",
  separating: "Separating the instruments", "taking out the loop": "Taking out the loop",
  "cleaning the loop": "Cleaning the loop", "saving stems": "Saving the stems",
  "finding the tempo": "Finding the tempo", "making the click": "Making the click",
  "finishing the loop": "Finishing the loop", "uploading results": "Almost done",
};

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

export default function JobScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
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
        // time left, from how fast it has moved since this screen opened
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

  // switching the click while the loop plays keeps the position
  const setClick = (on: boolean) => {
    setWithClick(on);
    if (playing === "loop" || playing === "loop_click") {
      const t = status.currentTime;
      const key = on ? "loop_click" : "loop";
      player.replace({ uri: fileUrl(u[on ? "loop_click_mp3" : "loop_mp3"]) });
      player.seekTo(t).finally(() => player.play());
      setPlaying(key);
    }
  };

  const save = async (key: string, path: string | undefined, name: string) => {
    if (!path) return;
    setBusy(key);
    try { await download(fileUrl(path), name); } finally { setBusy(null); }
  };

  const share = async () => {
    const link = Platform.OS === "web" ? window.location.href : `${API}/job/${id}`;
    try { await Share.share({ message: `${title}: stems on StemLoop ${link}` }); } catch {}
  };

  const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

  // ---------- states ----------
  if (!job) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 24 }}>
        {err ? <Message text={err} onBack={back} /> : <ActivityIndicator color={C.blue} />}
      </View>
    );
  }
  if (job.status === "error" || job.status === "deleted") {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: 24 }}>
        <Message text={job.status === "deleted" ? "This song was removed after 7 days. Upload it again to get new files." : job.error || "This song couldn't be processed. Try another file."} onBack={back} />
      </View>
    );
  }
  if (job.status !== "done" || !job.report) {
    const pct = Math.max(1, job.progress || 0);
    const left = minsLeft;
    return (
      <View style={{ flex: 1, paddingHorizontal: 24, paddingTop: 24, paddingBottom: 28 }}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Pressable onPress={back} accessibilityRole="button" style={{ minWidth: 60, minHeight: 44, justifyContent: "center" }}>
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Close</Text>
          </Pressable>
          <Logo />
          <View style={{ minWidth: 60 }} />
        </View>
        <View style={{ marginTop: 70, alignItems: "center", gap: 28 }}>
          <Ring pct={pct} sub={left ? `about ${left} min left` : "starting"} />
          <View style={{ alignItems: "center", paddingHorizontal: 12 }}>
            <Text numberOfLines={2} style={{ textAlign: "center", fontFamily: F.bold, fontSize: 22, letterSpacing: -0.4, color: C.ink }}>{title}</Text>
            <Text style={{ marginTop: 6, fontFamily: F.regular, fontSize: 15, color: C.muted }}>{STAGE_TEXT[job.stage || ""] || "Working on it"}</Text>
          </View>
        </View>
        <Text style={{ marginTop: "auto", textAlign: "center", fontFamily: F.regular, fontSize: 13, lineHeight: 20, color: C.muted }}>
          You can close this screen. The song stays in Recent until it&apos;s ready.
        </Text>
      </View>
    );
  }

  const r = job.report;
  const loopKey = withClick ? "loop_click" : "loop";
  const loopOn = (playing === "loop" || playing === "loop_click") && status.playing;
  const loopProgress = (playing === "loop" || playing === "loop_click") && status.duration ? status.currentTime / status.duration : 0;
  const peaks = r.loop_peaks?.length ? r.loop_peaks : Array.from({ length: 48 }, () => 0.15);

  return (
    <ScrollView contentContainerStyle={{ paddingHorizontal: 24, paddingTop: 12, paddingBottom: 40 }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
          style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6 }}>
          <BackIcon color={C.muted} />
          <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back</Text>
        </Pressable>
        <Pressable onPress={share} accessibilityRole="button" style={{ minHeight: 44, justifyContent: "center" }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.blue }}>Share</Text>
        </Pressable>
      </View>

      <Text accessibilityRole="header" style={{ marginTop: 10, fontFamily: F.bold, fontSize: 30, letterSpacing: -0.9, color: C.ink }}>{title}</Text>
      <Text style={{ marginTop: 4, fontFamily: F.regular, fontSize: 15, color: C.muted }}>
        {Math.round(r.bpm)} BPM in {r.time_signature}, {fmt(r.duration_seconds)}
      </Text>
      {r.warnings.map((w) => (
        <Text key={w} style={{ marginTop: 10, fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>{w}</Text>
      ))}

      {/* the loop (only when the server made one) */}
      {u.loop_mp3 ? <View style={{ marginTop: 22, borderRadius: 24, backgroundColor: C.card, padding: 20, gap: 16 }}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <View style={{ flex: 1, paddingRight: 12 }}>
            <Text style={{ fontFamily: F.bold, fontSize: 18, color: C.cardInk }}>The loop</Text>
            <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.cardMuted }}>From the song, full length</Text>
          </View>
          <Pressable onPress={() => toggle(loopKey, u[withClick ? "loop_click_mp3" : "loop_mp3"])}
            accessibilityRole="button" accessibilityLabel={loopOn ? "Pause the loop" : "Play the loop"}
            style={{ width: 56, height: 56, borderRadius: 28, backgroundColor: C.blue, alignItems: "center", justifyContent: "center" }}>
            {status.isBuffering && (playing === "loop" || playing === "loop_click") ? <ActivityIndicator color={C.onBlue} />
              : loopOn ? <PauseIcon color={C.onBlue} /> : <PlayIcon color={C.onBlue} />}
          </Pressable>
        </View>
        <Wave peaks={peaks} progress={loopProgress} color={C.cardLine} played={C.blue}
          onSeek={(f) => { if ((playing === "loop" || playing === "loop_click") && status.duration) player.seekTo(f * status.duration); }} />
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.cardMuted }}>
            {(playing === "loop" || playing === "loop_click") ? `${fmt(status.currentTime)} / ${fmt(status.duration || r.duration_seconds)}` : fmt(r.duration_seconds)}
          </Text>
          <Pressable onPress={() => setClick(!withClick)} accessibilityRole="switch" accessibilityState={{ checked: withClick }}
            style={{ flexDirection: "row", alignItems: "center", gap: 8, minHeight: 44 }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.cardInk }}>Click</Text>
            <View style={{ width: 40, height: 24, borderRadius: 12, padding: 3, backgroundColor: withClick ? C.blue : C.cardLine }}>
              <View style={{ width: 18, height: 18, borderRadius: 9, backgroundColor: "#fff", marginLeft: withClick ? 16 : 0 }} />
            </View>
          </Pressable>
        </View>
        <View style={{ flexDirection: "row", gap: 8 }}>
          <Pressable onPress={() => save("dl_loop", u.loop_mp3, `${title} - loop.mp3`)} accessibilityRole="button"
            style={{ flex: 1, height: 46, borderRadius: 14, backgroundColor: C.blue, alignItems: "center", justifyContent: "center" }}>
            {busy === "dl_loop" ? <ActivityIndicator color={C.onBlue} /> : <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.onBlue }}>Download loop</Text>}
          </Pressable>
          <Pressable onPress={() => save("dl_click", u.loop_click_mp3, `${title} - loop with click.mp3`)} accessibilityRole="button"
            style={{ flex: 1, height: 46, borderRadius: 14, borderWidth: 1, borderColor: C.cardLine, alignItems: "center", justifyContent: "center" }}>
            {busy === "dl_click" ? <ActivityIndicator color={C.cardInk} /> : <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.cardInk }}>With click</Text>}
          </Pressable>
        </View>
      </View> : null}

      {/* stems */}
      <Text style={{ marginTop: 26, marginBottom: 4, fontFamily: F.semibold, fontSize: 13, color: C.muted }}>Stems</Text>
      {STEMS.filter((s) => u[`stem_${s.key}_mp3`]).map((s) => {
        const on = playing === s.key && status.playing;
        const prog = playing === s.key && status.duration ? status.currentTime / status.duration : 0;
        return (
          <View key={s.key} style={{ borderTopWidth: 1, borderTopColor: C.line }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 14, paddingVertical: 12 }}>
              <Pressable onPress={() => toggle(s.key, u[`stem_${s.key}_mp3`])} accessibilityRole="button"
                accessibilityLabel={`${on ? "Pause" : "Play"} ${s.title}`}
                style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: on ? C.blue : C.chip, alignItems: "center", justifyContent: "center" }}>
                {on ? <PauseIcon size={15} color={C.onBlue} /> : <PlayIcon size={15} color={C.ink} />}
              </Pressable>
              <Text style={{ flex: 1, fontFamily: F.semibold, fontSize: 16, color: C.ink }}>{s.title}</Text>
              <Pressable onPress={() => save(s.key, u[`stem_${s.key}_mp3`], `${title} - ${s.title}.mp3`)}
                accessibilityRole="button" accessibilityLabel={`Download ${s.title}`}
                style={{ width: 44, height: 44, alignItems: "center", justifyContent: "center" }}>
                {busy === s.key ? <ActivityIndicator color={C.muted} /> : <DownloadIcon color={C.muted} />}
              </Pressable>
            </View>
            {playing === s.key ? (
              <View style={{ height: 3, backgroundColor: C.line, borderRadius: 2, marginBottom: 10, marginLeft: 58 }}>
                <View style={{ height: 3, width: `${prog * 100}%`, backgroundColor: C.blue, borderRadius: 2 }} />
              </View>
            ) : null}
          </View>
        );
      })}
      <View style={{ borderTopWidth: 1, borderTopColor: C.line, flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingTop: 14 }}>
        <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted }}>Click track for the whole song</Text>
        <Pressable onPress={() => save("dl_clicktrack", u.click_song_mp3, `${title} - click.mp3`)} accessibilityRole="button"
          style={{ minHeight: 44, justifyContent: "center" }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.blue }}>{busy === "dl_clicktrack" ? "Saving…" : "Download"}</Text>
        </Pressable>
      </View>
    </ScrollView>
  );
}

function Message({ text, onBack }: { text: string; onBack: () => void }) {
  return (
    <View style={{ alignItems: "center", gap: 18, maxWidth: 320 }}>
      <Text style={{ textAlign: "center", fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.ink }}>{text}</Text>
      <Pressable onPress={onBack} accessibilityRole="button"
        style={{ height: 50, paddingHorizontal: 24, borderRadius: 16, backgroundColor: C.blue, alignItems: "center", justifyContent: "center" }}>
        <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.onBlue }}>Upload a song</Text>
      </Pressable>
    </View>
  );
}
