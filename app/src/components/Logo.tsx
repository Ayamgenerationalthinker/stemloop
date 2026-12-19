import { View, Text } from "react-native";
import { C, F } from "@/theme";

export default function Logo() {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
      <View style={{ width: 22, height: 22, borderRadius: 7, backgroundColor: C.blue }} />
      <Text style={{ fontFamily: F.bold, fontSize: 19, letterSpacing: -0.4, color: C.ink }}>StemLoop</Text>
    </View>
  );
}
