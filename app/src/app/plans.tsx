import { useCallback, useEffect, useRef, useState } from "react";
import { View, Text, Pressable, ScrollView, AppState, Platform, Linking } from "react-native";
import { router, Redirect, useFocusEffect } from "expo-router";
import Button from "@/components/Button";
import { BackIcon } from "@/components/Icon";
import { api, refresh, setMe, songsLeft, useAuth } from "@/auth";
import { C, F } from "@/theme";

export default function Plans() {
  const auth = useAuth();
  const [pick, setPick] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const pending = useRef<string | null>(null);

  useFocusEffect(useCallback(() => { refresh(); }, []));
  const packs = auth.packs;
  const chosen = pick ?? packs[1]?.id ?? packs[0]?.id ?? null;

  // phones: when the person comes back from the Paystack page, check the payment
  useEffect(() => {
    if (Platform.OS === "web") return;
    const sub = AppState.addEventListener("change", async (s) => {
      if (s !== "active" || !pending.current) return;
      try {
        const r = await api(`/api/pay/confirm/${pending.current}`);
        if (r.status === "paid") { setMe(r.me); pending.current = null; setNote(`Payment received. ${r.songs} songs added.`); }
        else setNote("We haven't received the payment yet. It is added as soon as Paystack confirms it.");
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

  return (
    <ScrollView contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 24, paddingTop: 12, paddingBottom: 28 }}>
      <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
        style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
        <BackIcon color={C.muted} />
        <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back</Text>
      </Pressable>

      <Text accessibilityRole="header" style={{ marginTop: 16, fontFamily: F.bold, fontSize: 34, lineHeight: 38, letterSpacing: -1.1, color: C.ink }}>
        Get more songs
      </Text>
      <Text style={{ marginTop: 10, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>
        {auth.me ? `You have ${left} ${left === 1 ? "song" : "songs"} left. ` : ""}Paid songs never expire. Pay with mobile money or card.
      </Text>

      <View style={{ marginTop: 28, gap: 10 }} accessibilityRole="radiogroup">
        {packs.map((p) => {
          const on = p.id === chosen;
          const each = (p.price_ghs / p.songs).toFixed(2);
          return (
            <Pressable key={p.id} onPress={() => setPick(p.id)} accessibilityRole="radio" accessibilityState={{ checked: on }}
              accessibilityLabel={`${p.songs} songs for ${p.price_ghs} cedis`}
              style={{ borderRadius: 20, borderWidth: on ? 2 : 1, borderColor: on ? C.blue : C.line,
                padding: on ? 19 : 20, flexDirection: "row", alignItems: "center", gap: 14 }}>
              <View style={{ width: 22, height: 22, borderRadius: 11, borderWidth: 2, borderColor: on ? C.blue : "#C5C8D2", alignItems: "center", justifyContent: "center" }}>
                {on ? <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: C.blue }} /> : null}
              </View>
              <View style={{ flex: 1 }}>
                <Text style={{ fontFamily: F.bold, fontSize: 18, color: C.ink }}>{p.songs} songs</Text>
                <Text style={{ marginTop: 2, fontFamily: F.regular, fontSize: 13, color: C.muted }}>GH₵{each} a song</Text>
              </View>
              <Text style={{ fontFamily: F.bold, fontSize: 20, letterSpacing: -0.4, color: C.ink }}>GH₵{p.price_ghs}</Text>
            </Pressable>
          );
        })}
      </View>

      <Text style={{ marginTop: 18, fontFamily: F.regular, fontSize: 13, lineHeight: 20, color: C.muted }}>
        Every month you also get {auth.me?.free_per_month ?? 3} free songs. Free songs are used first.
      </Text>
      {note ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 14, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.ink }}>{note}</Text> : null}

      <View style={{ marginTop: "auto", paddingTop: 28 }}>
        {auth.ready && !auth.payments ? (
          <Text style={{ textAlign: "center", fontFamily: F.regular, fontSize: 14, color: C.muted }}>Payments open soon.</Text>
        ) : (
          <Button title={chosen ? `Pay GH₵${packs.find((p) => p.id === chosen)?.price_ghs ?? ""}` : "Pay"} onPress={buy} busy={busy} disabled={!chosen} />
        )}
        <Text style={{ marginTop: 12, textAlign: "center", fontFamily: F.regular, fontSize: 12, color: C.muted }}>Secure payment by Paystack</Text>
      </View>
    </ScrollView>
  );
}
