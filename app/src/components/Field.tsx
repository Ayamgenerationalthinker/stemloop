import { useState } from "react";
import { View, Text, TextInput, TextInputProps, Pressable } from "react-native";
import { C, F } from "@/theme";

export default function Field({ label, secure, ...p }: TextInputProps & { label: string; secure?: boolean }) {
  const [focus, setFocus] = useState(false);
  const [show, setShow] = useState(false);
  return (
    <View style={{ gap: 6 }}>
      <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted }}>{label}</Text>
      <View style={{ height: 54, borderRadius: 16, borderWidth: 1.5, borderColor: focus ? C.blue : C.line,
        flexDirection: "row", alignItems: "center", paddingHorizontal: 16 }}>
        <TextInput {...p} secureTextEntry={secure && !show} accessibilityLabel={label}
          onFocus={(e) => { setFocus(true); p.onFocus?.(e); }} onBlur={(e) => { setFocus(false); p.onBlur?.(e); }}
          placeholderTextColor="#9A9EAB"
          style={[{ flex: 1, height: "100%", fontFamily: F.regular, fontSize: 16, color: C.ink }, { outlineStyle: "none" } as any]} />
        {secure ? (
          <Pressable onPress={() => setShow(!show)} accessibilityRole="button" style={{ minHeight: 44, justifyContent: "center", paddingLeft: 10 }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted }}>{show ? "Hide" : "Show"}</Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}
