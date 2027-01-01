import { useEffect, useState } from "react";
import { View, Text, ActivityIndicator, Pressable } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import Svg, { Circle, Path } from "react-native-svg";
import Logo from "@/components/Logo";
import { api, boot, passEnds, setMe, token, type Me } from "@/auth";
import { C, F } from "@/theme";

// Paystack sends the person back here after paying (?reference=...)
export default function Paid() {
  const { reference, trxref } = useLocalSearchParams<{ reference?: string; trxref?: string }>();
  const ref = String(reference || trxref || "");
  const [state, setState] = useState<{ kind: "ok" | "wait" | "fail" | "away"; text: string; me?: Me } | null>(null);

  useEffect(() => {
    let stop = false;
    (async () => {
      await boot();
      if (!token()) return setState({ kind: "away", text: "Payment received. Go back to the Tunewell app; your plan is waiting there." });
      if (!ref) return setState({ kind: "fail", text: "No payment to check." });
      for (let i = 0; i < 8 && !stop; i++) {
        try {
          const r = await api(`/api/pay/confirm/${encodeURIComponent(ref)}`);
          if (r.status === "paid") { setMe(r.me); return setState({ kind: "ok", text: "", me: r.me }); }
          if (r.status !== "pending" && r.status !== "abandoned") return setState({ kind: "fail", text: "The payment didn't go through, so nothing was charged. You can try again." });
        } catch (e: any) { return setState({ kind: "fail", text: e.message }); }
        await new Promise((res) => setTimeout(res, 2500));
      }
      if (!stop) setState({ kind: "wait", text: "We're still waiting for Paystack to confirm. Your plan starts the moment it does; you can close this page." });
    })();
    return () => { stop = true; };
  }, [ref]);

  const me = state?.me;
  const last = me?.payments?.[0];
  return (
    <View style={{ flex: 1, backgroundColor: C.bg }}>
      <View style={{ width: "100%", maxWidth: 520, alignSelf: "center", flex: 1, paddingHorizontal: 22, paddingTop: 22, paddingBottom: 28 }}>
        <Logo />
        <View style={{ flex: 1, justifyContent: "center" }}>
          {!state ? (
            <View style={{ alignItems: "center", gap: 14 }}>
              <ActivityIndicator size="large" color={C.blue} />
              <Text style={{ fontFamily: F.semibold, fontSize: 16, color: C.muted }}>Confirming your payment…</Text>
            </View>
          ) : state.kind === "ok" ? (
            <View style={{ alignItems: "center" }}>
              <Svg width={96} height={96} viewBox="0 0 96 96" accessibilityElementsHidden>
                <Circle cx={48} cy={48} r={46} fill={C.blue} />
                <Path d="M30 49l12 12 24-26" stroke="#fff" strokeWidth={7} strokeLinecap="round" strokeLinejoin="round" fill="none" />
              </Svg>
              <Text accessibilityRole="header" style={{ marginTop: 22, textAlign: "center", fontFamily: F.bold, fontSize: 34, letterSpacing: -1.1, color: C.ink }}>
                {"You're Unlimited"}
              </Text>
              <Text style={{ marginTop: 8, textAlign: "center", fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>
                Thank you. Every song, every part, every feature is yours.
              </Text>
              <View style={{ marginTop: 26, width: "100%", borderRadius: 22, borderWidth: 1, borderColor: C.line, padding: 18, gap: 12 }}>
                {[
                  ["Plan", `Unlimited, ${me?.pass_plan || ""}`],
                  ["Unlimited until", passEnds(me ?? null)],
                  ...(last ? [["Paid", `GH₵${last.amount_ghs}`], ["Reference", last.ref.slice(-8).toUpperCase()]] : []),
                ].map(([k, v]) => (
                  <View key={k} style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
                    <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>{k}</Text>
                    <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{v}</Text>
                  </View>
                ))}
              </View>
            </View>
          ) : (
            <View style={{ gap: 12 }}>
              <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 30, letterSpacing: -0.9, color: C.ink }}>
                {state.kind === "fail" ? "Payment not finished" : state.kind === "wait" ? "Almost there" : "Payment received"}
              </Text>
              <Text style={{ fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>{state.text}</Text>
            </View>
          )}
        </View>
        {state ? (
          <View style={{ gap: 10 }}>
            <Pressable onPress={() => router.replace(state.kind === "fail" ? "/plans" : "/")} accessibilityRole="button"
              style={({ pressed }) => ({ height: 56, borderRadius: 18, backgroundColor: C.blue, opacity: pressed ? 0.85 : 1, alignItems: "center", justifyContent: "center" })}>
              <Text style={{ fontFamily: F.semibold, fontSize: 16, color: "#fff" }}>{state.kind === "fail" ? "Try again" : "Upload a song"}</Text>
            </Pressable>
            {state.kind === "ok" ? (
              <Pressable onPress={() => router.replace("/account")} accessibilityRole="button"
                style={{ height: 50, borderRadius: 16, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>View your account</Text>
              </Pressable>
            ) : null}
          </View>
        ) : null}
      </View>
    </View>
  );
}
