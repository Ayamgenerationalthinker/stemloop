import { View, Text } from "react-native";
import Svg, { Rect } from "react-native-svg";
import { F } from "@/theme";

// One song on top, pulled apart into its parts below. Drawn, not a photo.
const LANES = [
  { name: "Vocals", color: "#8C9BFF", shape: (t: number) => 0.25 + 0.75 * Math.abs(Math.sin(t * 0.9) * Math.sin(t * 0.23)) },
  { name: "Drums", color: "#2E44F0", shape: (t: number) => (t % 4 < 0.9 ? 1 : t % 2 < 0.6 ? 0.6 : 0.12) },
  { name: "Bass", color: "#F2B33D", shape: (t: number) => 0.35 + 0.4 * Math.abs(Math.sin(t * 0.35)) },
  { name: "Keys", color: "#3CC7B4", shape: (t: number) => 0.2 + 0.55 * Math.abs(Math.cos(t * 0.5) * Math.sin(t * 0.11 + 1)) },
];
const N = 56;
const noise = (i: number, k: number) => ((Math.sin(i * 12.9898 + k * 78.233) * 43758.5453) % 1 + 1) % 1;

function Bars({ values, color, h }: { values: number[]; color: string; h: number }) {
  const w = 100 / N;
  return (
    <Svg width="100%" height={h} viewBox={`0 0 100 ${h}`} preserveAspectRatio="none">
      {values.map((v, i) => {
        const bh = Math.max(1.5, v * h);
        return <Rect key={i} x={i * w + w * 0.18} y={(h - bh) / 2} width={w * 0.64} height={bh} rx={0.6} fill={color} />;
      })}
    </Svg>
  );
}

export default function StemsArt({ compact = false }: { compact?: boolean }) {
  const lanes = LANES.map((l, k) => ({ ...l, v: Array.from({ length: N }, (_, i) => Math.min(1, l.shape(i) * (0.75 + 0.35 * noise(i, k)))) }));
  const raw = Array.from({ length: N }, (_, i) => Math.pow(lanes.reduce((s, l) => s + l.v[i], 0) / 4, 1.6));
  const top = Math.max(...raw);
  const mix = raw.map((v) => 0.12 + 0.88 * (v / top));
  const laneH = compact ? 16 : 30;
  return (
    <View style={{ width: "100%", gap: compact ? 10 : 18 }}>
      <Bars values={mix} color="rgba(255,255,255,0.92)" h={compact ? 34 : 64} />
      <View style={{ height: 1, backgroundColor: "rgba(255,255,255,0.12)" }} />
      <View style={{ gap: compact ? 6 : 12 }}>
        {lanes.map((l) => (
          <View key={l.name} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
            {compact ? null : (
              <Text style={{ width: 54, fontFamily: F.semibold, fontSize: 12, color: "rgba(255,255,255,0.6)" }}>{l.name}</Text>
            )}
            <View style={{ flex: 1 }}><Bars values={l.v} color={l.color} h={laneH} /></View>
          </View>
        ))}
      </View>
    </View>
  );
}
