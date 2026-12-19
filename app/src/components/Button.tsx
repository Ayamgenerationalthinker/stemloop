import { Pressable, Text, ActivityIndicator } from "react-native";
import { C, F } from "@/theme";

export default function Button({ title, onPress, busy, kind = "primary", disabled }:
  { title: string; onPress: () => void; busy?: boolean; kind?: "primary" | "plain"; disabled?: boolean }) {
  const primary = kind === "primary";
  return (
    <Pressable onPress={onPress} disabled={busy || disabled} accessibilityRole="button" accessibilityLabel={title}
      style={({ pressed }) => ({ height: 56, borderRadius: 18, alignItems: "center", justifyContent: "center",
        backgroundColor: primary ? C.blue : C.chip, opacity: disabled ? 0.45 : pressed ? 0.85 : 1 })}>
      {busy ? <ActivityIndicator color={primary ? C.onBlue : C.ink} />
        : <Text style={{ fontFamily: F.semibold, fontSize: 16, color: primary ? C.onBlue : C.ink }}>{title}</Text>}
    </Pressable>
  );
}
