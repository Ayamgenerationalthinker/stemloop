import { useState } from "react";
import { View, Text , ActivityIndicator } from "react-native";
import { router, Redirect } from "expo-router";
import { useAuth, refresh, songsLeft } from "@/auth";
import Home from "@/screens/Home";
import Ring from "@/components/Ring";
import Logo from "@/components/Logo";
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
      if (e.status === 402) return router.push("/plans");
      setError(e.message || "The upload didn't go through. Try again.");
    }
  };

  if (!auth.ready) return <View style={{ flex: 1, alignItems: "center", justifyContent: "center" }}><ActivityIndicator color={C.blue} /></View>;
  if (!auth.token) return <Redirect href="/signin" />;
  if (uploading) {
    return (
      <View style={{ flex: 1, paddingHorizontal: 24, paddingTop: 24, paddingBottom: 28 }}>
        <View style={{ alignItems: "center" }}><Logo /></View>
        <View style={{ marginTop: 70, alignItems: "center", gap: 28 }}>
          <Ring pct={uploading.pct} sub="uploading" />
          <View style={{ alignItems: "center" }}>
            <Text numberOfLines={1} style={{ fontFamily: F.bold, fontSize: 22, letterSpacing: -0.4, color: C.ink }}>{uploading.name.replace(/\.[^.]+$/, "")}</Text>
            <Text style={{ marginTop: 6, fontFamily: F.regular, fontSize: 15, color: C.muted }}>Uploading the song</Text>
          </View>
        </View>
      </View>
    );
  }
  return <Home onPick={start} onOpen={(id) => router.push({ pathname: "/job/[id]", params: { id } })} error={error} />;
}
