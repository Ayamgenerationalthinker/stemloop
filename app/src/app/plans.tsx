import { useCallback, useEffect, useRef, useState } from "react";
import { View, Text, Pressable, ScrollView, AppState, Platform, Linking, useWindowDimensions } from "react-native";
import { router, Redirect, useFocusEffect, useLocalSearchParams } from "expo-router";
import Button from "@/components/Button";
import TopBar from "@/components/TopBar";
import { BackIcon } from "@/components/Icon";
import { api, passActive, passEnds, refresh, setMe, songsLeft, useAuth } from "@/auth";
import { C, F, WIDE } from "@/theme";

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
  const packs = auth.packs;
  const best = packs.find((p) => p.kind === "pass")?.id ?? (packs.length > 1 ? packs[1].id : null);
  const chosen = pick ?? best ?? packs[0]?.id ?? null;
  const bundles = packs.filter((p) => p.kind !== "pass" && p.songs);
  const cheapest = bundles.length ? Math.max(...bundles.map((p) => p.price_ghs / p.songs!)) : 0;

  // phones: when the person comes back from the Paystack page, check the payment
  useEffect(() => {
    if (Platform.OS === "web") return;
    const sub = AppState.addEventListener("change", async (s) => {
      if (s !== "active" || !pending.current) return;
      try {
        const r = await api(`/api/pay/confirm/${pending.current}`);
        if (r.status === "paid") { setMe(r.me); pending.current = null; setNote(r.pass ? "Payment received. Unlimited is on." : `Payment received. ${r.songs} songs added.`); }
        else setNote("We haven't received the payment yet. Your songs are added as soon as Paystack confirms it.");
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
  const left = songsLeft(auth.me);
  const price = packs.find((p) => p.id === chosen)?.price_ghs;

  return (
    <View style={{ flex: 1 }}>
      <TopBar />
      <ScrollView contentContainerStyle={{ flexGrow: 1 }}>
        <View style={{ flex: 1, width: "100%", maxWidth: wide ? 960 : 520, alignSelf: "center", paddingHorizontal: wide ? 20 : 22, paddingTop: 12, paddingBottom: 28 }}>
          <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
            style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
            <BackIcon color={C.muted} />
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back</Text>
          </Pressable>

          <Text accessibilityRole="header" style={{ marginTop: wide ? 20 : 12, fontFamily: F.bold, fontSize: wide ? 44 : 34, lineHeight: wide ? 48 : 38, letterSpacing: -1.3, color: C.ink, textAlign: wide ? "center" : "left" }}>
            Get more songs
          </Text>
          <Text style={{ marginTop: 10, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted, textAlign: wide ? "center" : "left" }}>
            {passActive(auth.me) ? `Unlimited is on until ${passEnds(auth.me)}. Buying again adds 30 days. `
              : auth.me ? `You have ${left} ${left === 1 ? "song" : "songs"} left. ` : ""}Pay with mobile money or card. Nothing renews by itself.
          </Text>

          <View accessibilityRole="radiogroup" style={{ marginTop: wide ? 40 : 26, flexDirection: wide ? "row" : "column", gap: wide ? 16 : 10 }}>
            {packs.map((p) => {
              const on = p.id === chosen;
              const pass = p.kind === "pass";
              const each = pass ? 0 : p.price_ghs / (p.songs || 1);
              const save = !pass && cheapest ? Math.round((1 - each / cheapest) * 100) : 0;
              const name = pass ? "Unlimited" : `${p.songs} songs`;
              const sub = pass ? `${p.days || 30} days of unlimited songs` : `GH₵${each.toFixed(2)} a song${save > 0 ? `, save ${save}%` : ""}. Never expire.`;
              return (
                <Pressable key={p.id} onPress={() => setPick(p.id)} accessibilityRole="radio" accessibilityState={{ checked: on }}
                  accessibilityLabel={`${name} for ${p.price_ghs} cedis. ${sub}`}
                  style={({ hovered }: any) => ({ flex: wide ? 1 : undefined, borderRadius: 22, borderWidth: 2, borderColor: on ? C.blue : hovered ? "#C9CDD8" : C.line,
                    backgroundColor: on ? "#F5F6FF" : C.bg, padding: wide ? 24 : 18,
                    flexDirection: wide ? "column" : "row", alignItems: wide ? "flex-start" : "center", gap: wide ? 0 : 14 })}>
                  {wide ? null : (
                    <View style={{ width: 22, height: 22, borderRadius: 11, borderWidth: 2, borderColor: on ? C.blue : "#C5C8D2", alignItems: "center", justifyContent: "center" }}>
                      {on ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: C.blue }} /> : null}
                    </View>
                  )}
                  <View style={{ flex: wide ? undefined : 1 }}>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
                      <Text style={{ fontFamily: F.bold, fontSize: wide ? 20 : 18, color: C.ink }}>{name}</Text>
                      {p.id === best ? (
                        <View style={{ height: 22, paddingHorizontal: 8, borderRadius: 11, backgroundColor: C.blue, justifyContent: "center" }}>
                          <Text style={{ fontFamily: F.semibold, fontSize: 11, color: C.onBlue }}>Best value</Text>
                        </View>
                      ) : null}
                    </View>
                    <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, lineHeight: 18, color: C.muted }}>{sub}</Text>
                  </View>
                  <Text style={{ marginTop: wide ? 22 : 0, fontFamily: F.bold, fontSize: wide ? 34 : 20, letterSpacing: wide ? -1 : -0.4, color: C.ink }}>
                    GH₵{p.price_ghs}{pass ? <Text style={{ fontFamily: F.semibold, fontSize: wide ? 15 : 13, letterSpacing: 0, color: C.muted }}> / 30 days</Text> : null}
                  </Text>
                </Pressable>
              );
            })}
          </View>

          <View style={{ marginTop: 22, gap: 8, alignSelf: wide ? "center" : "stretch", maxWidth: 560 }}>
            {["Every part of the song, the mixer, the key and a click track",
              `${auth.me?.free_per_month ?? 5} free songs every month, up to ${auth.me?.free_max_minutes ?? 6} minutes each`,
              `Paid songs can be up to ${auth.me?.max_minutes ?? 20} minutes long`,
              "Nothing renews by itself, and a song that fails is given back"].map((t) => (
              <View key={t} style={{ flexDirection: "row", gap: 10, alignItems: "flex-start" }}>
                <Text style={{ fontFamily: F.bold, fontSize: 14, color: C.blue, lineHeight: 20 }}>✓</Text>
                <Text style={{ flex: 1, fontFamily: F.regular, fontSize: 14, lineHeight: 20, color: C.ink }}>{t}</Text>
              </View>
            ))}
          </View>

          {why === "long" && !note ? (
            <Text style={{ marginTop: 16, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.ink, textAlign: wide ? "center" : "left" }}>
              {`That song is longer than ${auth.me?.free_max_minutes ?? 6} minutes, so it needs a paid song or Unlimited.`}
            </Text>
          ) : null}
          {note ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 16, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.ink, textAlign: wide ? "center" : "left" }}>{note}</Text> : null}

          <View style={{ marginTop: wide ? 32 : "auto", paddingTop: wide ? 0 : 28, width: "100%", maxWidth: wide ? 360 : undefined, alignSelf: "center" }}>
            {auth.ready && !auth.payments ? (
              <View style={{ height: 56, borderRadius: 18, backgroundColor: C.chip, alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.muted }}>Payments open soon</Text>
              </View>
            ) : (
              <Button title={price ? `Pay GH₵${price}` : "Pay"} onPress={buy} busy={busy} disabled={!chosen} />
            )}
            <Text style={{ marginTop: 12, textAlign: "center", fontFamily: F.regular, fontSize: 12, color: C.muted }}>Secure payment by Paystack. MTN MoMo, Telecel Cash, AirtelTigo Money and cards.</Text>
          </View>
        </View>
      </ScrollView>
    </View>
  );
}
