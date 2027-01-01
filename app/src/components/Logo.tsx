import { View, Text } from "react-native";
import Svg, { Rect, Path, G } from "react-native-svg";
import { C, F } from "@/theme";

export const NAME = "Tunewell";

// the mark: a note whose head is the song in its parts, layer on layer
export function Mark({ size = 24 }: { size?: number; light?: boolean }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24">
      <Rect x="0" y="0" width="24" height="24" rx="7" fill={C.blue} />
      <G transform="translate(0.8 0)">
        <Rect x="4.6" y="12.2" width="8.6" height="2.1" rx="1.05" fill="#fff" />
        <Rect x="4.0" y="14.9" width="9.2" height="2.1" rx="1.05" fill="#fff" opacity={0.78} />
        <Rect x="4.6" y="17.6" width="8.0" height="2.1" rx="1.05" fill="#fff" opacity={0.56} />
        <Rect x="11.5" y="4.3" width="1.7" height="10" rx="0.85" fill="#fff" />
        <Path d="M12.4 4.6 C15.6 5.4 18.6 7.4 18.4 11.2 C17.6 9.4 15.6 8.5 13.0 8.4 Z" fill="#fff" />
      </G>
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
