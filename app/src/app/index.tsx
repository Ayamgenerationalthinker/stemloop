import { useState } from "react";
import { View, Text , ActivityIndicator } from "react-native";
import { router, Redirect } from "expo-router";
import { useAuth, refresh, songsLeft } from "@/auth";
import Home from "@/screens/Home";
import Ring from "@/components/Ring";
import TopBar from "@/components/TopBar";
import { C, F } from "@/theme";
import { uploadSong, Picked } from "@/api";
import { saveRecent } from "@/recent";

const MAX_BYTES = 50 * 1024 * 1024;

export default function Index() {
  const auth = useAuth();
  const [uploading, setUploading] = useState<{ name: string; pct: number } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const start = async (song: Picked) => {
    setError(null);
    if (auth.me && songsLeft(auth.me) <= 0) return router.push("/plans");
    if (song.size && song.size > MAX_BYTES) return setError("That file is over 50 MB. Use an MP3 instead.");
    setUploading({ name: song.name, pct: 0 });
    try {
      const id = await uploadSong(song, (pct) => setUploading({ name: song.name, pct }), auth.token);
      refresh();
      const title = song.name.replace(/\.[^.]+$/, "");
      await saveRecent({ id, title, at: Date.now() });
      setUploading(null);
      router.push({ pathname: "/job/[id]", params: { id } });
    } catch (e: any) {
      setUploading(null);
      if (e.status === 402) return router.push({ pathname: "/plans", params: /minutes/.test(e.message) ? { why: "long" } : {} });
      setError(e.message || "The upload didn't go through. Try again.");
    }
  };

  if (!auth.ready) return <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}><ActivityIndicator color={C.blue} /></View>;
  if (!auth.token) return <Redirect href="/signin" />;
  if (uploading) {
    return (
      <View style={{ flex: 1 }}>
        <TopBar />
        <View style={{ flex: 1, alignItems: "center", paddingTop: 56, paddingHorizontal: 24 }}>
          <Ring pct={uploading.pct} sub="uploading" />
          <Text numberOfLines={2} style={{ marginTop: 26, textAlign: "center", fontFamily: F.bold, fontSize: 24, letterSpacing: -0.5, color: C.ink }}>
            {uploading.name.replace(/\.[^.]+$/, "")}
          </Text>
          <Text style={{ marginTop: 6, fontFamily: F.regular, fontSize: 15, color: C.muted }}>Uploading the song</Text>
        </View>
      </View>
    );
  }
  return <Home onPick={start} onOpen={(id) => router.push({ pathname: "/job/[id]", params: { id } })} error={error} />;
}
