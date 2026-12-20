import { useState } from "react";
import { View, Pressable } from "react-native";

// A waveform drawn from the server's peaks; tap to jump.
export default function Wave({ peaks, progress, color, played, onSeek, height = 46, gap = 3, label = "Position" }:
  { peaks: number[]; progress: number; color: string; played: string; onSeek?: (f: number) => void;
    height?: number; gap?: number; label?: string }) {
  const [w, setW] = useState(0);
  const n = peaks.length || 1;
  return (
    <Pressable
      accessibilityRole="adjustable" accessibilityLabel={label} disabled={!onSeek}
      onLayout={(e) => setW(e.nativeEvent.layout.width)}
      onPress={(e) => { if (onSeek && w) onSeek(Math.min(1, Math.max(0, e.nativeEvent.locationX / w))); }}
      style={{ flexDirection: "row", alignItems: "center", gap, height }}>
      {peaks.map((p, i) => (
        <View key={i} pointerEvents="none"
          style={{ flex: 1, height: Math.max(3, p * height), borderRadius: 2, backgroundColor: i / n < progress ? played : color }} />
      ))}
    </Pressable>
  );
}
