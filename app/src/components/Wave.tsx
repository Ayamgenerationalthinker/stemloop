import { useState } from "react";
import { View, Pressable } from "react-native";

// The loop's real shape (peaks from the server); tap to jump.
export default function Wave({ peaks, progress, color, played, onSeek }:
  { peaks: number[]; progress: number; color: string; played: string; onSeek?: (f: number) => void }) {
  const [w, setW] = useState(0);
  const n = peaks.length || 1;
  return (
    <Pressable
      accessibilityRole="adjustable" accessibilityLabel="Loop position"
      onLayout={(e) => setW(e.nativeEvent.layout.width)}
      onPress={(e) => { if (onSeek && w) onSeek(Math.min(1, Math.max(0, e.nativeEvent.locationX / w))); }}
      style={{ flexDirection: "row", alignItems: "center", gap: 3, height: 46 }}>
      {peaks.map((p, i) => (
        <View key={i} pointerEvents="none"
          style={{ flex: 1, height: Math.max(4, p * 46), borderRadius: 2, backgroundColor: i / n < progress ? played : color }} />
      ))}
    </Pressable>
  );
}
