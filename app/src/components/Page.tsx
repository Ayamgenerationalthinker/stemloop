import { ReactNode } from "react";
import { View, Text, Pressable, ScrollView } from "react-native";
import { router } from "expo-router";
import Logo from "@/components/Logo";
import { BackIcon } from "@/components/Icon";
import LegalLinks from "@/components/LegalLinks";
import { C, F } from "@/theme";

// A simple page anyone can open, signed in or not: logo, back, a title and its content.
export default function Page({ title, lead, children, width = 680 }: { title: string; lead?: string; children: ReactNode; width?: number }) {
  const back = () => (router.canGoBack() ? router.back() : router.replace("/"));
  return (
    <ScrollView contentContainerStyle={{ paddingBottom: 48 }} keyboardShouldPersistTaps="handled">
      <View style={{ borderBottomWidth: 1, borderBottomColor: C.line }}>
        <View style={{ width: "100%", maxWidth: 1120, alignSelf: "center", paddingHorizontal: 20, height: 64, justifyContent: "center" }}>
          <Pressable onPress={() => router.replace("/")} accessibilityRole="link" accessibilityLabel="Home" style={{ alignSelf: "flex-start" }}><Logo /></Pressable>
        </View>
      </View>
      <View style={{ width: "100%", maxWidth: width, alignSelf: "center", paddingHorizontal: 20, paddingTop: 12 }}>
        <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
          style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
          <BackIcon color={C.muted} />
          <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back</Text>
        </Pressable>
        <View style={{ marginTop: 8, borderRadius: 24, backgroundColor: "#EEF0FF", paddingHorizontal: 24, paddingVertical: 26, overflow: "hidden" }}>
          <View pointerEvents="none" style={{ position: "absolute", right: -60, top: -80, width: 200, height: 200, borderRadius: 100, backgroundColor: "rgba(46,68,240,0.10)" }} />
          <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 30, lineHeight: 36, letterSpacing: -0.8, color: C.ink }}>{title}</Text>
          {lead ? <Text style={{ marginTop: 8, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: "#3C4160" }}>{lead}</Text> : null}
        </View>
        <View style={{ marginTop: 12 }}>{children}</View>
        <View style={{ marginTop: 40 }}><LegalLinks /></View>
      </View>
    </ScrollView>
  );
}

export function P({ children }: { children: ReactNode }) {
  return <Text style={{ marginTop: 12, fontFamily: F.regular, fontSize: 16, lineHeight: 25, color: C.ink }}>{children}</Text>;
}
export function H({ children }: { children: ReactNode }) {
  return <Text accessibilityRole="header" style={{ marginTop: 28, fontFamily: F.bold, fontSize: 19, lineHeight: 25, color: C.ink }}>{children}</Text>;
}
