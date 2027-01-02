import { View, Text, Pressable } from "react-native";
import { router } from "expo-router";
import { C, F } from "@/theme";

const LINKS = [["Prices", "/plans"], ["Terms", "/terms"], ["Privacy", "/privacy"], ["Refunds", "/refunds"], ["Contact", "/contact"]] as const;

export default function LegalLinks() {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "center", columnGap: 18, rowGap: 6 }}>
      {LINKS.map(([t, href]) => (
        <Pressable key={href} onPress={() => router.push(href)} accessibilityRole="link" hitSlop={8}>
          <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted }}>{t}</Text>
        </Pressable>
      ))}
    </View>
  );
}
