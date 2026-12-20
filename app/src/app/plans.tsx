import { useCallback, useEffect, useRef, useState } from "react";
import { View, Text, Pressable, ScrollView, AppState, Platform, Linking, useWindowDimensions } from "react-native";
import { router, Redirect, useFocusEffect, useLocalSearchParams } from "expo-router";
import Button from "@/components/Button";
import TopBar from "@/components/TopBar";
import { BackIcon } from "@/components/Icon";
import { api, fmtMin, passActive, passEnds, planSentence, refresh, setMe, useAuth, type Pack } from "@/auth";
import { C, F, WIDE } from "@/theme";

const UNLIMITED = ["Unlimited songs, up to 20 minutes each", "Every part, the mixer, the key and the click track",
  "Download all as one zip"];

export default function Plans() {
  const auth = useAuth();
  const { why } = useLocalSearchParams<{ why?: string }>();
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const [pick, setPick] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const pending = useRef<string | null>(null);

  useFocusEffect(useCallback(() => { refresh(); }, []));
  const plans = auth.packs.filter((p) => p.kind === "pass");
  const monthly = plans.find((p) => (p.days || 30) <= 31);
  const yearly = plans.find((p) => (p.days || 0) >= 360);
  const chosen = pick ?? yearly?.id ?? plans[0]?.id ?? null;
  const yearSave = monthly && yearly ? Math.round((1 - yearly.price_ghs / (monthly.price_ghs * 12)) * 100) : 0;
  const me = auth.me;
  const active = passActive(me);

  // phones: when the person comes back from the Paystack page, check the payment
  useEffect(() => {
    if (Platform.OS === "web") return;
    const sub = AppState.addEventListener("change", async (s) => {
      if (s !== "active" || !pending.current) return;
      try {
        const r = await api(`/api/pay/confirm/${pending.current}`);
        if (r.status === "paid") { setMe(r.me); pending.current = null; setNote(`Payment received. ${planSentence(r.me)}`); }
        else setNote("We haven't received the payment yet. Your plan starts as soon as Paystack confirms it.");
      } catch {}
    });
    return () => sub.remove();
  }, []);

  if (auth.ready && !auth.token) return <Redirect href="/signin" />;

  const buy = async () => {
    if (!chosen) return;
    setBusy(true); setNote(null);
    try {
      const web = Platform.OS === "web";
      const r = await api("/api/pay/start", { method: "POST",
        body: JSON.stringify({ pack: chosen, return_url: web ? `${window.location.origin}/paid` : undefined }) });
      if (web) { window.location.href = r.authorization_url; return; }
      pending.current = r.reference;
      await Linking.openURL(r.authorization_url);
    } catch (e: any) { setNote(e.message); }
    finally { setBusy(false); }
  };

  const back = () => (router.canGoBack() ? router.back() : router.replace("/"));
  const price = plans.find((p) => p.id === chosen)?.price_ghs;

  const card = (p: Pack) => {
    const on = p.id === chosen;
    const year = (p.days || 0) >= 360;
    const name = p.name || (year ? "Yearly" : "Monthly");
    const per = year ? "/ year" : "/ month";
    const sub = year ? `GH₵${Math.round(p.price_ghs / 12)} a month, paid once a year` : "Paid once for 30 days";
    return (
      <Pressable key={p.id} onPress={() => setPick(p.id)} accessibilityRole="radio" accessibilityState={{ checked: on }}
        accessibilityLabel={`${name}, ${p.price_ghs} cedis ${per}. ${sub}`}
        style={({ hovered }: any) => ({ flex: wide ? 1 : undefined, borderRadius: 22, borderWidth: 2,
          borderColor: on ? C.blue : hovered ? "#C9CDD8" : C.line, backgroundColor: on ? "#F5F6FF" : C.bg, padding: wide ? 26 : 18,
          flexDirection: wide ? "column" : "row", alignItems: wide ? "flex-start" : "center", gap: wide ? 0 : 14 })}>
        {wide ? null : (
          <View style={{ width: 22, height: 22, borderRadius: 11, borderWidth: 2, borderColor: on ? C.blue : "#C5C8D2", alignItems: "center", justifyContent: "center" }}>
            {on ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: C.blue }} /> : null}
          </View>
        )}
        <View style={{ flex: wide ? undefined : 1 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <Text style={{ fontFamily: F.bold, fontSize: wide ? 20 : 18, color: C.ink }}>{name}</Text>
            {year && yearSave > 0 ? (
              <View style={{ height: 22, paddingHorizontal: 8, borderRadius: 11, backgroundColor: C.blue, justifyContent: "center" }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 11, color: C.onBlue }}>{`Save ${yearSave}%`}</Text>
              </View>
            ) : null}
          </View>
          <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, lineHeight: 18, color: C.muted }}>{sub}</Text>
        </View>
        <Text style={{ marginTop: wide ? 22 : 0, fontFamily: F.bold, fontSize: wide ? 36 : 20, letterSpacing: wide ? -1 : -0.4, color: C.ink }}>
          GH₵{p.price_ghs}<Text style={{ fontFamily: F.semibold, fontSize: wide ? 15 : 13, letterSpacing: 0, color: C.muted }}> {per}</Text>
        </Text>
      </Pressable>
    );
  };

  return (
    <View style={{ flex: 1 }}>
      <TopBar />
      <ScrollView contentContainerStyle={{ flexGrow: 1 }}>
        <View style={{ flex: 1, width: "100%", maxWidth: wide ? 880 : 520, alignSelf: "center", paddingHorizontal: wide ? 20 : 22, paddingTop: 12, paddingBottom: 28 }}>
          <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
            style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
            <BackIcon color={C.muted} />
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back</Text>
          </Pressable>

          <Text accessibilityRole="header" style={{ marginTop: wide ? 20 : 12, fontFamily: F.bold, fontSize: wide ? 44 : 34, lineHeight: wide ? 48 : 38, letterSpacing: -1.3, color: C.ink, textAlign: wide ? "center" : "left" }}>
            {active ? "Your plan" : "Go Unlimited"}
          </Text>
          <Text style={{ marginTop: 10, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted, textAlign: wide ? "center" : "left" }}>
            {active ? `${planSentence(me)} Buying again adds more time.` : "Pay once with mobile money or card. Nothing renews by itself."}
          </Text>
          {why && !note ? (
            <View style={{ marginTop: 18, borderRadius: 16, backgroundColor: "#FFF6E5", padding: 14, alignSelf: wide ? "center" : "stretch", maxWidth: 560 }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: "#6B4A00" }}>{why}</Text>
            </View>
          ) : null}

          <View accessibilityRole="radiogroup" style={{ marginTop: wide ? 36 : 24, flexDirection: wide ? "row" : "column", gap: wide ? 16 : 10 }}>
            {[monthly, yearly].filter((p): p is Pack => !!p).map(card)}
          </View>

          <View style={{ marginTop: 22, gap: 8, alignSelf: wide ? "center" : "stretch", maxWidth: 560 }}>
            {UNLIMITED.map((t) => (
              <View key={t} style={{ flexDirection: "row", gap: 10, alignItems: "flex-start" }}>
                <Text style={{ fontFamily: F.bold, fontSize: 14, color: C.blue, lineHeight: 20 }}>✓</Text>
                <Text style={{ flex: 1, fontFamily: F.regular, fontSize: 14, lineHeight: 20, color: C.ink }}>{t}</Text>
              </View>
            ))}
          </View>

          {note ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 16, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.ink, textAlign: wide ? "center" : "left" }}>{note}</Text> : null}

          <View style={{ marginTop: wide ? 30 : "auto", paddingTop: wide ? 0 : 26, width: "100%", maxWidth: wide ? 360 : undefined, alignSelf: "center" }}>
            {auth.ready && !auth.payments ? (
              <View style={{ height: 56, borderRadius: 18, backgroundColor: C.chip, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.muted }}>Payments open soon</Text>
              </View>
            ) : (
              <Button title={price ? `Pay GH₵${price}` : "Pay"} onPress={buy} busy={busy} disabled={!chosen} />
            )}
            <Text style={{ marginTop: 12, textAlign: "center", fontFamily: F.regular, fontSize: 12, lineHeight: 17, color: C.muted }}>
              Secure payment by Paystack. MTN MoMo, Telecel Cash, AirtelTigo Money and cards.
            </Text>
          </View>

          {/* the free plan, for comparison */}
          <View style={{ marginTop: 28, borderTopWidth: 1, borderTopColor: C.line, paddingTop: 18, alignSelf: wide ? "center" : "stretch", maxWidth: 560, width: "100%" }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.ink, textAlign: wide ? "center" : "left" }}>Free plan</Text>
            <Text style={{ marginTop: 4, fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted, textAlign: wide ? "center" : "left" }}>
              {`Your first song is free, any length. After that, ${fmtMin(me?.free_minutes_per_month ?? 10)} free minutes of songs every month.`}
              {me && !active && !me.welcome ? (me.free_minutes_left >= 0.5 ? ` You have ${fmtMin(me.free_minutes_left)} minutes left this month.` : " You've used this month's free minutes.") : ""}
              {active ? ` Your plan runs until ${passEnds(me)}.` : ""}
            </Text>
          </View>
        </View>
      </ScrollView>
    </View>
  );
}
