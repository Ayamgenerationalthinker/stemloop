import { useEffect, useState } from "react";
import { View, Text, ActivityIndicator } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import Button from "@/components/Button";
import Logo from "@/components/Logo";
import { api, boot, setMe, token } from "@/auth";
import { C, F } from "@/theme";

// Paystack sends the person back here after paying (?reference=...)
export default function Paid() {
  const { reference, trxref } = useLocalSearchParams<{ reference?: string; trxref?: string }>();
  const ref = String(reference || trxref || "");
  const [state, setState] = useState<{ ok?: boolean; text: string } | null>(null);

  useEffect(() => {
    let stop = false;
    (async () => {
      await boot();
      if (!token()) return setState({ text: "Payment received. Go back to the Unmix app; your songs are added there." });
      if (!ref) return setState({ text: "No payment to check." });
      for (let i = 0; i < 6 && !stop; i++) {
        try {
          const r = await api(`/api/pay/confirm/${encodeURIComponent(ref)}`);
          if (r.status === "paid") { setMe(r.me); return setState({ ok: true, text: r.pass ? `${r.me?.pass_plan || "Unlimited"} plan is on. Unlimited songs until ${new Date(r.me.pass_until * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}.` : `${r.songs} songs added to your account.` }); }
          if (r.status !== "pending" && r.status !== "abandoned") return setState({ text: "The payment didn't go through. No money was taken for songs." });
        } catch (e: any) { return setState({ text: e.message }); }
        await new Promise((res) => setTimeout(res, 2500));
      }
      if (!stop) setState({ text: "We're still waiting for Paystack. Your songs are added as soon as the payment is confirmed." });
    })();
    return () => { stop = true; };
  }, [ref]);

  return (
    <View style={{ flex: 1, paddingHorizontal: 24, paddingTop: 24, paddingBottom: 28 }}>
      <Logo />
      <View style={{ flex: 1, justifyContent: "center", gap: 14 }}>
        {!state ? <ActivityIndicator color={C.blue} /> : (
          <>
            <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: 30, letterSpacing: -0.9, color: C.ink }}>
              {state.ok ? "You're all set" : "Payment"}
            </Text>
            <Text style={{ fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>{state.text}</Text>
          </>
        )}
      </View>
      {state ? <Button title="Upload a song" onPress={() => router.replace("/")} /> : null}
    </View>
  );
}
