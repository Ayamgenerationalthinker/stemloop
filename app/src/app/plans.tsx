import { useCallback, useEffect, useRef, useState } from "react";
import { View, Text, Pressable, ScrollView, AppState, Platform, Linking, useWindowDimensions, ActivityIndicator } from "react-native";
import { router, Redirect, useFocusEffect, useLocalSearchParams } from "expo-router";
import TopBar from "@/components/TopBar";
import LegalLinks from "@/components/LegalLinks";
import { useInfo } from "@/info";
import InstrumentIcon from "@/components/InstrumentIcon";
import { BackIcon } from "@/components/Icon";
import { api, fmtMin, passActive, passEnds, planSentence, refresh, setMe, useAuth, type Pack } from "@/auth";
import { C, F, WIDE } from "@/theme";

const FEATURES: { icon: string; title: string; text: string }[] = [
  { icon: "instrumental", title: "Every part", text: "Vocals, drums, bass, guitar, keys" },
  { icon: "piano", title: "Chords and charts", text: "Shapes, Nashville numbers, print" },
  { icon: "guitar", title: "Speed", text: "Slow down without changing the key" },
  { icon: "click", title: "Practice tools", text: "Sections, loops, click, count-in" },
  { icon: "drums", title: "Studio pack", text: "24-bit stems, tempo map, MIDI" },
  { icon: "vocals", title: "Mix and keep", text: "Export your mix; songs kept 30 days" },
];
const PAY_WITH = ["MTN MoMo", "Telecel Cash", "AT Money", "Visa", "Mastercard"];
const FAQ = [
  { q: "Does it renew by itself?", a: "No. You pay once for 30 days or a year. When it ends you go back to the free plan, and you can pay again any time." },
  { q: "Can I pay with mobile money?", a: "Yes. Paystack takes MTN MoMo, Telecel Cash, AT Money and cards. You'll confirm the payment on your phone." },
  { q: "Is there a limit?", a: "Unlimited covers up to 60 songs a month, which is about 15 a week. The count starts again on the 1st of each month." },
  { q: "What if a song fails?", a: "A song that can't be processed isn't counted, on any plan." },
];

export default function Plans() {
  const auth = useAuth();
  const { why } = useLocalSearchParams<{ why?: string }>();
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const [yearly, setYearly] = useState(true);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [faq, setFaq] = useState<number | null>(0);
  const pending = useRef<string | null>(null);

  useFocusEffect(useCallback(() => { refresh(); }, []));
  const info = useInfo();
  const plans = (auth.packs.length ? auth.packs : info?.packs || []).filter((p) => p.kind === "pass");
  const monthly = plans.find((p) => (p.days || 30) <= 31);
  const year = plans.find((p) => (p.days || 0) >= 360);
  const chosen: Pack | undefined = yearly ? year ?? monthly : monthly ?? year;
  const save = monthly && year ? Math.round((1 - year.price_ghs / (monthly.price_ghs * 12)) * 100) : 0;
  const me = auth.me;
  const active = passActive(me);

  // phones: when the person comes back from the Paystack page, check the payment
  useEffect(() => {
    if (Platform.OS === "web") return;
    const sub = AppState.addEventListener("change", async (s) => {
      if (s !== "active" || !pending.current) return;
      try {
        const ref = pending.current;
        const r = await api(`/api/pay/confirm/${ref}`);
        if (r.status === "paid") { setMe(r.me); pending.current = null; router.replace({ pathname: "/paid", params: { reference: ref } }); }
        else setNote("We haven't received the payment yet. Your plan starts as soon as Paystack confirms it.");
      } catch {}
    });
    return () => sub.remove();
  }, []);

  // signed out: prices are still shown; buying asks to sign up first

  const buy = async () => {
    if (!chosen) return;
    if (!auth.token) { router.push("/signin"); return; }
    setBusy(true); setNote(null);
    try {
      const web = Platform.OS === "web";
      const stop = new AbortController();
      const timer = setTimeout(() => stop.abort(), 30000);
      let r: any;
      try {
        r = await api("/api/pay/start", { method: "POST", signal: stop.signal,
          body: JSON.stringify({ pack: chosen.id, return_url: web ? `${window.location.origin}/paid` : undefined }) });
      } catch (e: any) {
        throw stop.signal.aborted ? new Error("Paystack is taking too long to open. Check your connection and tap Pay again.") : e;
      } finally { clearTimeout(timer); }
      if (!r?.authorization_url) throw new Error("The payment page didn't open. Tap Pay again.");
      if (web) { window.location.href = r.authorization_url; return; }
      pending.current = r.reference;
      await Linking.openURL(r.authorization_url);
    } catch (e: any) { setNote(e.message); }
    finally { setBusy(false); }
  };
  const back = () => (router.canGoBack() ? router.back() : router.replace("/"));
  const isYear = !!chosen && (chosen.days || 0) >= 360;

  // the dark card: toggle, price, pay
  const card = (
    <View style={{ borderRadius: 28, backgroundColor: C.card, padding: wide ? 30 : 22, overflow: "hidden" }}>
      <View pointerEvents="none" style={{ position: "absolute", right: -90, top: -110, width: 320, height: 320, borderRadius: 160, backgroundColor: "rgba(46,68,240,0.3)" }} />
      <View pointerEvents="none" style={{ position: "absolute", left: -120, bottom: -160, width: 300, height: 300, borderRadius: 150, backgroundColor: "rgba(46,68,240,0.18)" }} />
      <Text style={{ fontFamily: F.semibold, fontSize: 13, color: "#AEB6FF" }}>Tunewell Unlimited</Text>

      {/* monthly / yearly */}
      <View accessibilityRole="radiogroup" style={{ marginTop: 14, flexDirection: "row", backgroundColor: "rgba(255,255,255,0.08)", borderRadius: 14, padding: 4, alignSelf: "flex-start" }}>
        {[{ y: false, t: "Monthly" }, { y: true, t: "Yearly" }].map((o) => {
          const on = yearly === o.y;
          return (
            <Pressable key={o.t} onPress={() => setYearly(o.y)} accessibilityRole="radio" accessibilityState={{ checked: on }}
              style={{ height: 38, paddingHorizontal: 16, borderRadius: 11, backgroundColor: on ? "#fff" : "transparent", flexDirection: "row", alignItems: "center", gap: 6 }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 14, color: on ? C.ink : "#fff" }}>{o.t}</Text>
              {o.y && save > 0 ? (
                <View style={{ height: 20, paddingHorizontal: 7, borderRadius: 10, backgroundColor: on ? C.blue : "rgba(124,140,255,0.3)", justifyContent: "center" }}>
                  <Text style={{ fontFamily: F.bold, fontSize: 11, color: "#fff" }}>{`-${save}%`}</Text>
                </View>
              ) : null}
            </Pressable>
          );
        })}
      </View>

      {chosen ? (
        <>
          <View style={{ marginTop: 22, flexDirection: "row", alignItems: "flex-end", gap: 8 }}>
            <Text style={{ fontFamily: F.bold, fontSize: wide ? 64 : 52, lineHeight: wide ? 66 : 54, letterSpacing: -2.4, color: "#fff" }}>{`GH₵${chosen.price_ghs}`}</Text>
            <Text style={{ fontFamily: F.semibold, fontSize: 16, color: "#B9BDCB", marginBottom: 8 }}>{isYear ? "/ year" : "/ 30 days"}</Text>
          </View>
          <Text style={{ marginTop: 4, fontFamily: F.regular, fontSize: 15, color: "#C9CCD8" }}>
            {isYear ? `That's GH₵${Math.round(chosen.price_ghs / 12)} a month, paid once.` : "Paid once. Switch to yearly and save."}
          </Text>
        </>
      ) : <ActivityIndicator style={{ marginTop: 30 }} color="#fff" />}

      <View style={{ marginTop: 22 }}>
        {auth.ready && auth.token && !auth.payments ? (
          <View style={{ height: 58, borderRadius: 18, backgroundColor: "rgba(255,255,255,0.1)", alignItems: "center", justifyContent: "center" }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 15, color: "#C9CCD8" }}>Payments open soon</Text>
          </View>
        ) : (
          <Pressable onPress={buy} disabled={busy || !chosen} accessibilityRole="button" accessibilityLabel={chosen ? `Pay GH₵${chosen.price_ghs}` : "Pay"}
            style={({ pressed }) => ({ height: 58, borderRadius: 18, backgroundColor: "#fff", opacity: pressed ? 0.88 : 1, alignItems: "center", justifyContent: "center" })}>
            {busy ? <ActivityIndicator color={C.ink} /> : <Text style={{ fontFamily: F.bold, fontSize: 17, color: C.ink }}>{!auth.token ? "Create a free account to start" : chosen ? `Pay GH₵${chosen.price_ghs}` : "Pay"}</Text>}
          </Pressable>
        )}
        <View style={{ marginTop: 14, flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
          {PAY_WITH.map((p) => (
            <View key={p} style={{ height: 26, paddingHorizontal: 10, borderRadius: 13, borderWidth: 1, borderColor: "rgba(255,255,255,0.16)", justifyContent: "center" }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 11, color: "#C9CCD8" }}>{p}</Text>
            </View>
          ))}
        </View>
        <Text style={{ marginTop: 12, fontFamily: F.regular, fontSize: 12, color: "#9DA2B2" }}>Secure checkout by Paystack. Nothing renews by itself.</Text>
      </View>
    </View>
  );

  const features = (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>
      {FEATURES.map((f) => (
        <View key={f.title} style={{ width: wide ? "48.5%" : "100%", flexDirection: "row", alignItems: "center", gap: 12,
          borderRadius: 18, borderWidth: 1, borderColor: C.line, padding: 14 }}>
          <View style={{ width: 40, height: 40, borderRadius: 12, backgroundColor: "#EEF0FF", alignItems: "center", justifyContent: "center" }}>
            <InstrumentIcon name={f.icon} color={C.blue} size={20} />
          </View>
          <View style={{ flex: 1 }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{f.title}</Text>
            <Text style={{ marginTop: 1, fontFamily: F.regular, fontSize: 13, color: C.muted }}>{f.text}</Text>
          </View>
        </View>
      ))}
    </View>
  );

  return (
    <View style={{ flex: 1 }}>
      <TopBar />
      <ScrollView contentContainerStyle={{ paddingBottom: 48 }}>
        <View style={{ width: "100%", maxWidth: wide ? 1040 : 560, alignSelf: "center", paddingHorizontal: 20, paddingTop: 12 }}>
          <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
            style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
            <BackIcon color={C.muted} />
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back</Text>
          </Pressable>

          <Text accessibilityRole="header" style={{ marginTop: 8, fontFamily: F.bold, fontSize: wide ? 46 : 34, lineHeight: wide ? 50 : 38, letterSpacing: -1.5, color: C.ink }}>
            {active ? "Your plan" : "Practise without limits"}
          </Text>
          <Text style={{ marginTop: 8, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted, maxWidth: 560 }}>
            {active ? `${planSentence(me)} Buying again adds the time on top.` : "Every song, every part, every feature. Pay with MoMo or card."}
          </Text>
          {why && !note ? (
            <View style={{ marginTop: 16, borderRadius: 16, backgroundColor: "#FFF6E5", padding: 14, maxWidth: 600 }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: "#6B4A00" }}>{why}</Text>
            </View>
          ) : null}
          {note ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 14, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.ink }}>{note}</Text> : null}

          <View style={{ marginTop: 24, flexDirection: wide ? "row" : "column", gap: wide ? 24 : 18, alignItems: "flex-start" }}>
            <View style={{ width: wide ? 420 : "100%" }}>{card}</View>
            <View style={{ flex: wide ? 1 : undefined, width: wide ? undefined : "100%", gap: 18 }}>
              {features}
              {/* the free plan, for comparison */}
              <View style={{ borderRadius: 18, backgroundColor: "#F6F7FA", padding: 16 }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>Free plan</Text>
                <Text style={{ marginTop: 3, fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>
                  {`Free songs are a preview: the first ${Math.round((me?.preview_seconds ?? 120) / 60)} minutes of the song. Your first one has every part and tool; after that you get ${me?.free_songs_per_month ?? 3} free previews a month, split into vocals and the rest. Whole songs, every part and every tool are Unlimited.`}
                  {me && !active && !me.welcome ? (me.free_songs_left > 0 ? ` You have ${me.free_songs_left} left this month.` : " You've used this month's free songs.") : ""}
                  {active ? ` Your Unlimited plan runs until ${passEnds(me)}.` : ""}
                </Text>
              </View>
              {/* questions */}
              <View>
                {FAQ.map((f, i) => (
                  <Pressable key={f.q} onPress={() => setFaq(faq === i ? null : i)} accessibilityRole="button" accessibilityState={{ expanded: faq === i }}
                    style={{ paddingVertical: 14, borderTopWidth: 1, borderTopColor: C.line }}>
                    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
                      <Text style={{ flex: 1, fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{f.q}</Text>
                      <Text style={{ fontFamily: F.semibold, fontSize: 20, color: C.muted }}>{faq === i ? "−" : "+"}</Text>
                    </View>
                    {faq === i ? <Text style={{ marginTop: 6, fontFamily: F.regular, fontSize: 14, lineHeight: 21, color: C.muted }}>{f.a}</Text> : null}
                  </Pressable>
                ))}
              </View>
            </View>
          </View>
        </View>
        <View style={{ marginTop: 36 }}><LegalLinks /></View>
      </ScrollView>
    </View>
  );
}
