import { useCallback, useState } from "react";
import { useFocusEffect, router } from "expo-router";
import { View, Text, Pressable, ScrollView, Platform } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import Logo from "@/components/Logo";
import { UploadIcon } from "@/components/Icon";
import { C, F } from "@/theme";
import { listRecent, Recent } from "@/recent";
import { api, refresh, signOut, songsLeft, useAuth } from "@/auth";
import type { Picked } from "@/api";

export default function Home({ onPick, onOpen, error }:
  { onPick: (s: Picked) => void; onOpen: (id: string) => void; error?: string | null }) {
  const auth = useAuth();
  const [recent, setRecent] = useState<Recent[]>([]);
  // refresh every time this screen comes back into view (songs finish while you are away)
  useFocusEffect(useCallback(() => {
    refresh();
    api("/api/my/jobs")
      .then((b) => setRecent(b.jobs.filter((j: any) => j.status !== "error").slice(0, 12)
        .map((j: any) => ({ id: j.id, title: j.title, bpm: j.status === "done" ? j.bpm || -1 : undefined, at: (j.created || 0) * 1000 }))))
      .catch(() => listRecent().then(setRecent));
  }, []));
  const left = songsLeft(auth.me);
  const me = auth.me;

  const out = !!auth.me && songsLeft(auth.me) <= 0;
  const choose = async () => {
    if (out) return router.push("/plans");
    const res = await DocumentPicker.getDocumentAsync({ type: ["audio/*"], copyToCacheDirectory: true, multiple: false });
    if (res.canceled || !res.assets?.length) return;
    const a = res.assets[0];
    onPick({ name: a.name, size: a.size ?? undefined, uri: a.uri, mimeType: a.mimeType ?? undefined, file: (a as any).file });
  };

  return (
    <ScrollView contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 24, paddingTop: 24, paddingBottom: 28 }}>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Logo />
        <Pressable onPress={signOut} accessibilityRole="button" style={{ minHeight: 44, justifyContent: "center" }}>
          <Text style={{ fontFamily: F.regular, fontSize: 14, color: C.muted }}>Sign out</Text>
        </Pressable>
      </View>
      <Text accessibilityRole="header" style={{ marginTop: 56, fontFamily: F.bold, fontSize: 40, lineHeight: 42, letterSpacing: -1.4, color: C.ink }}>
        Any song.{"\n"}Clean stems.
      </Text>
      <Text style={{ marginTop: 16, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>
        Upload a song to get the vocals, the instrumental, drums, bass and keys as separate tracks.
      </Text>

      <Pressable onPress={choose} accessibilityRole="button" accessibilityLabel={out ? "Get more songs" : "Upload a song"}
        style={({ pressed }) => ({ marginTop: 36, height: 60, borderRadius: 18, backgroundColor: C.blue, opacity: pressed ? 0.85 : 1,
          flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10 })}>
        {out ? null : <UploadIcon color={C.onBlue} />}
        <Text style={{ fontFamily: F.semibold, fontSize: 17, color: C.onBlue }}>{out ? "Get more songs" : "Upload a song"}</Text>
      </Pressable>
      <Text style={{ marginTop: 12, textAlign: "center", fontFamily: F.regular, fontSize: 13, color: C.muted }}>
        {out ? "You've used this month's free songs" : "MP3, WAV or M4A, up to 50 MB"}
      </Text>

      {me ? (
        <Pressable onPress={() => router.push("/plans")} accessibilityRole="button" accessibilityLabel="Get more songs"
          style={{ marginTop: 28, borderRadius: 18, backgroundColor: C.chip, paddingHorizontal: 18, paddingVertical: 14,
            flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <View style={{ flex: 1, paddingRight: 12 }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>
              {left} {left === 1 ? "song" : "songs"} left
            </Text>
            <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.muted }}>
              {me.free_left} free this month{me.credits ? `, ${me.credits} paid` : ""}
            </Text>
          </View>
          <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.blue }}>Get more</Text>
        </Pressable>
      ) : null}
      {error ? <Text style={{ marginTop: 16, textAlign: "center", fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{error}</Text> : null}

      {recent.length > 0 && (
        <View style={{ marginTop: "auto", paddingTop: 40 }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted, marginBottom: 6 }}>Recent</Text>
          {recent.map((r) => (
            <Pressable key={r.id} onPress={() => onOpen(r.id)} accessibilityRole="button" accessibilityLabel={`Open ${r.title}`}
              style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingVertical: 16, borderTopWidth: 1, borderTopColor: C.line }}>
              <View style={{ flex: 1, paddingRight: 12 }}>
                <Text numberOfLines={1} style={{ fontFamily: F.semibold, fontSize: 16, color: C.ink }}>{r.title}</Text>
                <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted, marginTop: 2 }}>
                  {r.bpm ? (r.bpm > 0 ? `${Math.round(r.bpm)} BPM, ready` : "Ready") : "In progress"}
                </Text>
              </View>
              <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.blue }}>Open</Text>
            </Pressable>
          ))}
        </View>
      )}
      {Platform.OS === "web" && recent.length === 0 ? <View style={{ flex: 1 }} /> : null}
    </ScrollView>
  );
}
