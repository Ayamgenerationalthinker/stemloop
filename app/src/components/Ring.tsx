import Svg, { Circle } from "react-native-svg";
import { View, Text } from "react-native";
import { C, F } from "@/theme";

export default function Ring({ pct, sub }: { pct: number; sub: string }) {
  const r = 92, circ = 2 * Math.PI * r;
  return (
    <View style={{ width: 220, height: 220 }} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: pct }}>
      <Svg width={220} height={220} viewBox="0 0 220 220">
        <Circle cx={110} cy={110} r={r} fill="none" stroke={C.line} strokeWidth={10} />
        <Circle cx={110} cy={110} r={r} fill="none" stroke={C.blue} strokeWidth={10} strokeLinecap="round"
          strokeDasharray={`${circ}`} strokeDashoffset={circ * (1 - pct / 100)} transform="rotate(-90 110 110)" />
      </Svg>
      <View style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0, alignItems: "center", justifyContent: "center" }}>
        <Text style={{ fontFamily: F.bold, fontSize: 48, letterSpacing: -1.8, color: C.ink }}>{pct}%</Text>
        <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.muted }}>{sub}</Text>
      </View>
    </View>
  );
}
