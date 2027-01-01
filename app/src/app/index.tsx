import { useRef, useState } from "react";
import { View, Text , ActivityIndicator } from "react-native";
import { router, Redirect } from "expo-router";
import { useAuth, refresh, canUpload, api } from "@/auth";
import Home from "@/screens/Home";
import Ring from "@/components/Ring";
import TopBar from "@/components/TopBar";
import { C, F } from "@/theme";
import { uploadSong, Picked } from "@/api";
import { saveRecent } from "@/recent";

const MAX_BYTES = 50 * 1024 * 1024;

export default function Index() {
  const auth = useAuth();
  const [uploading, setUploading] = useState<{ name: string; pct: number; left?: number; link?: boolean } | null>(null);
  const began = useRef(0);
  const [error, setError] = useState<string | null>(null);

  const start = async (song: Picked) => {
    setError(null);
    if (!canUpload(auth.me)) return router.push("/plans");
    if (song.size && song.size > MAX_BYTES) return setError("That file is over 50 MB. Use an MP3 instead.");
    setUploading({ name: song.name, pct: 0 });
    began.current = Date.now();
    try {
      const id = await uploadSong(song, (pct) => {
        const secs = (Date.now() - began.current) / 1000;   // time left from the speed so far
        const left = pct > 3 && secs > 1.5 ? Math.round((secs * (100 - pct)) / pct) : undefined;
        setUploading({ name: song.name, pct, left });
      }, auth.token);
      refresh();
      const title = song.name.replace(/\.[^.]+$/, "");
      await saveRecent({ id, title, at: Date.now() });
      setUploading(null);
      router.push({ pathname: "/job/[id]", params: { id } });
    } catch (e: any) {
      setUploading(null);
      if (e.status === 402) return router.push({ pathname: "/plans", params: { why: e.message } });
      setError(e.message || "The upload didn't go through. Try again.");
    }
  };

  const startLink = async (url: string) => {
    setError(null);
    if (!canUpload(auth.me)) return router.push("/plans");
    setUploading({ name: "Your song", pct: 0, link: true });
    try {
      const { jobId: id } = await api("/api/jobs/link", { method: "POST", body: JSON.stringify({ url }) });
      refresh();
      await saveRecent({ id, title: "Song from a link", at: Date.now() });
      setUploading(null);
      router.push({ pathname: "/job/[id]", params: { id } });
    } catch (e: any) {
      setUploading(null);
      if (e.status === 402) return router.push({ pathname: "/plans", params: { why: e.message } });
      setError(e.message);
    }
  };

  if (!auth.ready) return <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}><ActivityIndicator color={C.blue} /></View>;
  if (!auth.token) return <Redirect href="/signin" />;
  if (uploading) {
    return (
      <View style={{ flex: 1 }}>
        <TopBar />
        <View style={{ flex: 1, alignItems: "center", paddingTop: 56, paddingHorizontal: 24 }}>
          {uploading.link ? (
            <View style={{ width: 220, height: 220, alignItems: "center", justifyContent: "center" }}>
              <ActivityIndicator size="large" color={C.blue} />
            </View>
          ) : <Ring pct={uploading.pct} sub="sending" />}
          <Text numberOfLines={2} style={{ marginTop: 26, textAlign: "center", fontFamily: F.bold, fontSize: 24, letterSpacing: -0.5, color: C.ink }}>
            {uploading.name.replace(/\.[^.]+$/, "")}
          </Text>
          <Text accessibilityLiveRegion="polite" style={{ marginTop: 6, textAlign: "center", fontFamily: F.regular, fontSize: 15, lineHeight: 22, color: C.muted }}>
            {uploading.link ? "Getting the song from the link…"
              : uploading.pct >= 100 ? "Sent. Starting the separation…"
              : `Sending the song to Tunewell${uploading.left ? `, about ${uploading.left < 60 ? `${uploading.left} s` : `${Math.ceil(uploading.left / 60)} min`} left` : ""}`}
          </Text>
          <Steps at={uploading.pct >= 100 ? 1 : 0} />
        </View>
      </View>
    );
  }
  return <Home onPick={start} onLink={startLink} onOpen={(id) => router.push({ pathname: "/job/[id]", params: { id } })} error={error} />;
}

// where the song is on its way: send, separate, play
function Steps({ at }: { at: number }) {
  return (
    <View style={{ marginTop: 26, flexDirection: "row", alignItems: "center", gap: 8 }} accessibilityLabel={`Step ${at + 1} of 3`}>
      {["Send", "Separate", "Play"].map((t, i) => (
        <View key={t} style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
          {i ? <View style={{ width: 18, height: 1.5, backgroundColor: C.line }} /> : null}
          <View style={{ height: 30, paddingHorizontal: 12, borderRadius: 15, justifyContent: "center", backgroundColor: i === at ? C.blue : i < at ? "#E4E7FF" : C.chip }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 13, color: i === at ? "#fff" : i < at ? C.blue : C.muted }}>{t}</Text>
          </View>
        </View>
      ))}
    </View>
  );
}
