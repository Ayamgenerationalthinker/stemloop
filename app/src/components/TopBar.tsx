import { useState } from "react";
import { View, Text, Pressable, Modal } from "react-native";
import { router } from "expo-router";
import Logo from "@/components/Logo";
import { canUpload, passActive, planLabel, planSentence, signOut, useAuth } from "@/auth";
import { C, F } from "@/theme";

// Logo, songs left and the account menu. Used on every signed-in screen.
export default function TopBar({ maxWidth = 1120 }: { maxWidth?: number }) {
  const { me } = useAuth();
  const [open, setOpen] = useState(false);
  const unlimited = passActive(me);
  const ok = canUpload(me);
  const initial = (me?.name || "?").trim().charAt(0).toUpperCase();
  return (
    <View style={{ borderBottomWidth: 1, borderBottomColor: C.line }}>
      <View style={{ width: "100%", maxWidth, alignSelf: "center", paddingHorizontal: 20, height: 64,
        flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <Pressable onPress={() => router.replace("/")} accessibilityRole="link" accessibilityLabel="Home"><Logo /></Pressable>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
          {me ? (
            <Pressable onPress={() => router.push("/plans")} accessibilityRole="button"
              accessibilityLabel={`${planLabel(me)}. Plans`}
              style={{ height: 36, paddingHorizontal: 14, borderRadius: 18, backgroundColor: unlimited ? "#EEF0FF" : ok ? C.chip : C.blue,
                flexDirection: "row", alignItems: "center", gap: 6 }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 14, color: unlimited ? C.blue : ok ? C.ink : C.onBlue }}>
                {planLabel(me)}
              </Text>
            </Pressable>
          ) : null}
          {me ? (
            <Pressable onPress={() => setOpen(true)} accessibilityRole="button" accessibilityLabel="Account"
              style={{ width: 36, height: 36, borderRadius: 18, backgroundColor: C.ink, alignItems: "center", justifyContent: "center" }}>
              <Text style={{ fontFamily: F.bold, fontSize: 15, color: "#fff" }}>{initial}</Text>
            </Pressable>
          ) : (
            <Pressable onPress={() => router.push("/signin")} accessibilityRole="button"
              style={{ height: 36, paddingHorizontal: 16, borderRadius: 18, backgroundColor: C.ink, alignItems: "center", justifyContent: "center" }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>Sign in</Text>
            </Pressable>
          )}
        </View>
      </View>

      <Modal visible={open} transparent animationType="fade" onRequestClose={() => setOpen(false)}>
        <Pressable onPress={() => setOpen(false)} style={{ flex: 1, backgroundColor: "rgba(21,22,28,0.18)" }}
          accessibilityLabel="Close menu">
          <View style={{ width: "100%", maxWidth, alignSelf: "center", alignItems: "flex-end", paddingHorizontal: 16, paddingTop: 60 }}>
            <Pressable onPress={() => {}} style={{ width: 280, backgroundColor: C.bg, borderRadius: 18, padding: 8,
              shadowColor: "#15161C", shadowOpacity: 0.14, shadowRadius: 24, shadowOffset: { width: 0, height: 8 }, elevation: 8 }}>
              <View style={{ padding: 12 }}>
                <Text numberOfLines={1} style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{me?.name}</Text>
                <Text numberOfLines={1} style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.muted }}>{me?.email}</Text>
              </View>
              <View style={{ height: 1, backgroundColor: C.line, marginVertical: 4 }} />
              <View style={{ paddingHorizontal: 12, paddingVertical: 10 }}>
                <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted }}>
                  {planSentence(me)}
                </Text>
              </View>
              {[
                { t: "Account", f: () => router.push("/account") },
                { t: unlimited ? "Add more time" : "Go Unlimited", f: () => router.push("/plans") },
                { t: "Sign out", f: () => signOut() },
              ].map((x) => (
                <Pressable key={x.t} onPress={() => { setOpen(false); x.f(); }} accessibilityRole="menuitem"
                  style={({ hovered, pressed }: any) => ({ minHeight: 44, borderRadius: 10, paddingHorizontal: 12, justifyContent: "center",
                    backgroundColor: hovered || pressed ? C.chip : "transparent" })}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 15, color: x.t === "Sign out" ? C.danger : C.ink }}>{x.t}</Text>
                </Pressable>
              ))}
            </Pressable>
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}
