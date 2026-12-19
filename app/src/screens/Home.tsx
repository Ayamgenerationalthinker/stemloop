import { useCallback, useState } from "react";
import { useFocusEffect } from "expo-router";
import { View, Text, Pressable, ScrollView, Platform } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import Logo from "@/components/Logo";
import { UploadIcon } from "@/components/Icon";
import { C, F } from "@/theme";
import { listRecent, Recent } from "@/recent";
import type { Picked } from "@/api";

export default function Home({ onPick, onOpen, error }:
  { onPick: (s: Picked) => void; onOpen: (id: string) => void; error?: string | null }) {
  const [recent, setRecent] = useState<Recent[]>([]);
  // refresh every time this screen comes back into view (songs finish while you are away)
  useFocusEffect(useCallback(() => { listRecent().then(setRecent); }, []));

  const choose = async () => {
    const res = await DocumentPicker.getDocumentAsync({ type: ["audio/*"], copyToCacheDirectory: true, multiple: false });
    if (res.canceled || !res.assets?.length) return;
    const a = res.assets[0];
    onPick({ name: a.name, size: a.size ?? undefined, uri: a.uri, mimeType: a.mimeType ?? undefined, file: (a as any).file });
  };

  return (
    <ScrollView contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 24, paddingTop: 24, paddingBottom: 28 }}>
      <Logo />
      <Text accessibilityRole="header" style={{ marginTop: 56, fontFamily: F.bold, fontSize: 40, lineHeight: 42, letterSpacing: -1.4, color: C.ink }}>
        Any song.{"\n"}Stems and the loop.
      </Text>
      <Text style={{ marginTop: 16, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>
        Upload a song to get the vocals, the instrumental and the song&apos;s own percussion loop.
      </Text>

      <Pressable onPress={choose} accessibilityRole="button" accessibilityLabel="Upload a song"
        style={({ pressed }) => ({ marginTop: 36, height: 60, borderRadius: 18, backgroundColor: C.blue, opacity: pressed ? 0.85 : 1,
          flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 10 })}>
        <UploadIcon color={C.onBlue} />
        <Text style={{ fontFamily: F.semibold, fontSize: 17, color: C.onBlue }}>Upload a song</Text>
      </Pressable>
      <Text style={{ marginTop: 12, textAlign: "center", fontFamily: F.regular, fontSize: 13, color: C.muted }}>
        MP3, WAV or M4A, up to 50 MB
      </Text>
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
                  {r.bpm ? `${Math.round(r.bpm)} BPM, ready` : "In progress"}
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
