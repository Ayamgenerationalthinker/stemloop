import { View, Text } from "react-native";
import Svg, { Rect } from "react-native-svg";
import { C, F } from "@/theme";

export const NAME = "Unmix";

// the mark: one bar split into its parts
export function Mark({ size = 24, light = false }: { size?: number; light?: boolean }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24">
      <Rect x="0" y="0" width="24" height="24" rx="7" fill={C.blue} />
      <Rect x="5" y="6" width="14" height="3" rx="1.5" fill="#fff" />
      <Rect x="5" y="10.5" width="9" height="3" rx="1.5" fill="#fff" opacity={0.75} />
      <Rect x="5" y="15" width="11.5" height="3" rx="1.5" fill="#fff" opacity={light ? 0.55 : 0.5} />
    </Svg>
  );
}

export default function Logo({ light = false }: { light?: boolean }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 9 }}>
      <Mark light={light} />
      <Text style={{ fontFamily: F.bold, fontSize: 20, letterSpacing: -0.5, color: light ? "#fff" : C.ink }}>{NAME}</Text>
    </View>
  );
}
