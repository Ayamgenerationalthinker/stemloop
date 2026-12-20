import { useRef, useState } from "react";
import { View } from "react-native";
import { C } from "@/theme";

// A volume slider: drag or tap anywhere on the track. Screen readers can step it up and down.
export default function Slider({ value, onChange, color, label }:
  { value: number; onChange: (v: number) => void; color: string; label: string }) {
  const [w, setW] = useState(0);
  const x0 = useRef(0);
  const set = (x: number) => { if (w) onChange(Math.round(Math.max(0, Math.min(1, x / w)) * 100) / 100); };
  return (
    <View onLayout={(e) => setW(e.nativeEvent.layout.width)}
      onStartShouldSetResponder={() => true} onMoveShouldSetResponder={() => true}
      onResponderTerminationRequest={() => false}
      onResponderGrant={(e) => { x0.current = e.nativeEvent.pageX - e.nativeEvent.locationX; set(e.nativeEvent.locationX); }}
      onResponderMove={(e) => set(e.nativeEvent.pageX - x0.current)}
      accessibilityRole="adjustable" accessibilityLabel={label}
      accessibilityValue={{ min: 0, max: 100, now: Math.round(value * 100), text: `${Math.round(value * 100)} percent` }}
      accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
      onAccessibilityAction={(e) => onChange(Math.max(0, Math.min(1, value + (e.nativeEvent.actionName === "increment" ? 0.1 : -0.1))))}
      style={[{ height: 32, justifyContent: "center" }, { cursor: "pointer", touchAction: "none" } as any]}>
      <View pointerEvents="none" style={{ height: 6, borderRadius: 3, backgroundColor: C.line }}>
        <View style={{ width: `${value * 100}%`, height: 6, borderRadius: 3, backgroundColor: color }} />
      </View>
      <View pointerEvents="none" style={{ position: "absolute", left: `${value * 100}%`, marginLeft: -10, width: 20, height: 20, borderRadius: 10,
        backgroundColor: "#fff", borderWidth: 2, borderColor: color,
        shadowColor: "#000", shadowOpacity: 0.12, shadowRadius: 3, shadowOffset: { width: 0, height: 1 }, elevation: 2 }} />
    </View>
  );
}
