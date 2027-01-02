import { useState } from "react";
import { View, Text, Pressable, ScrollView, useWindowDimensions, ActivityIndicator } from "react-native";
import { router, Redirect } from "expo-router";
import TopBar from "@/components/TopBar";
import Field from "@/components/Field";
import { BackIcon } from "@/components/Icon";
import { api, changePassword, deleteAccount, passActive, passEnds, setMe, signOut, useAuth } from "@/auth";
import LegalLinks from "@/components/LegalLinks";
import { C, F, WIDE } from "@/theme";

const day = (t?: number) => (t ? new Date(t * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
const nextMonth = () => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth() + 1, 1).toLocaleDateString(undefined, { day: "numeric", month: "short" }); };

export default function Account() {
  const auth = useAuth();
  const { width } = useWindowDimensions();
  const wide = width >= WIDE;
  const me = auth.me;
  if (auth.ready && !auth.token) return <Redirect href="/signin" />;
  if (!me) return <View style={{ flex: 1 }}><TopBar /><ActivityIndicator style={{ marginTop: 60 }} color={C.blue} /></View>;
  const active = passActive(me);
  const usedPct = Math.min(1, Math.max(0, 1 - me.free_songs_left / (me.free_songs_per_month || 3)));
  const back = () => (router.canGoBack() ? router.back() : router.replace("/"));

  return (
    <View style={{ flex: 1 }}>
      <TopBar />
      <ScrollView contentContainerStyle={{ paddingBottom: 48 }}>
        <View style={{ width: "100%", maxWidth: 760, alignSelf: "center", paddingHorizontal: wide ? 20 : 20, paddingTop: 12 }}>
          <Pressable onPress={back} accessibilityRole="button" accessibilityLabel="Back"
            style={{ minHeight: 44, flexDirection: "row", alignItems: "center", gap: 2, marginLeft: -6, alignSelf: "flex-start" }}>
            <BackIcon color={C.muted} />
            <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>Back</Text>
          </Pressable>

          {/* who you are */}
          <View style={{ marginTop: 10, flexDirection: "row", alignItems: "center", gap: 16 }}>
            <View style={{ width: wide ? 72 : 60, height: wide ? 72 : 60, borderRadius: 40, backgroundColor: C.blue, alignItems: "center", justifyContent: "center" }}>
              <Text style={{ fontFamily: F.bold, fontSize: wide ? 30 : 25, color: "#fff" }}>{me.name.trim().charAt(0).toUpperCase()}</Text>
            </View>
            <View style={{ flex: 1 }}>
              <Text accessibilityRole="header" numberOfLines={1} style={{ fontFamily: F.bold, fontSize: wide ? 32 : 26, letterSpacing: -0.8, color: C.ink }}>{me.name}</Text>
              <Text numberOfLines={1} style={{ marginTop: 2, fontFamily: F.regular, fontSize: 14, color: C.muted }}>{me.email}</Text>
              {me.member_since ? (
                <Text style={{ marginTop: 1, fontFamily: F.regular, fontSize: 12, color: C.muted }}>
                  {`Member since ${new Date(me.member_since * 1000).toLocaleDateString(undefined, { month: "long", year: "numeric" })}`}
                </Text>
              ) : null}
            </View>
          </View>

          {/* your plan */}
          <View style={{ marginTop: 24, borderRadius: 26, backgroundColor: C.card, padding: wide ? 26 : 20, overflow: "hidden" }}>
            <View pointerEvents="none" style={{ position: "absolute", right: -110, top: -140, width: 300, height: 300, borderRadius: 150, backgroundColor: "rgba(46,68,240,0.22)" }} />
            <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.cardMuted }}>Your plan</Text>
            <Text style={{ marginTop: 4, fontFamily: F.bold, fontSize: wide ? 30 : 26, letterSpacing: -0.7, color: "#fff" }}>
              {active ? `Unlimited, ${me.pass_plan || "Monthly"}` : "Free"}
            </Text>
            {active ? (
              <Text style={{ marginTop: 6, fontFamily: F.regular, fontSize: 15, lineHeight: 22, color: "rgba(255,255,255,0.82)" }}>
                {`Unlimited songs until ${passEnds(me)}. Nothing renews by itself.`}
              </Text>
            ) : (
              <View style={{ marginTop: 12 }}>
                {me.welcome ? (
                  <Text style={{ fontFamily: F.regular, fontSize: 15, lineHeight: 22, color: "rgba(255,255,255,0.82)" }}>
                    {`Your first song is free: the first ${Math.round((me.preview_seconds ?? 120) / 60)} minutes, with every part and tool.`}
                  </Text>
                ) : (
                  <>
                    <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                      <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>{`${me.free_songs_left} of ${me.free_songs_per_month} free songs left`}</Text>
                      <Text style={{ fontFamily: F.regular, fontSize: 13, color: C.cardMuted }}>{`Resets ${nextMonth()}`}</Text>
                    </View>
                    <View style={{ marginTop: 10, height: 8, borderRadius: 4, backgroundColor: "rgba(255,255,255,0.14)" }}>
                      <View style={{ width: `${(1 - usedPct) * 100}%`, height: 8, borderRadius: 4, backgroundColor: "#7C8CFF" }} />
                    </View>
                  </>
                )}
              </View>
            )}
            <View style={{ marginTop: 18, flexDirection: "row", gap: 10, flexWrap: "wrap" }}>
              <Pressable onPress={() => router.push("/plans")} accessibilityRole="button"
                style={({ pressed }) => ({ height: 46, paddingHorizontal: 20, borderRadius: 14, backgroundColor: "#fff", opacity: pressed ? 0.85 : 1, justifyContent: "center" })}>
                <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{active ? "Add more time" : "Go Unlimited"}</Text>
              </Pressable>
              <View style={{ height: 46, paddingHorizontal: 16, borderRadius: 14, borderWidth: 1, borderColor: "rgba(255,255,255,0.18)", justifyContent: "center" }}>
                <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>{`${me.songs_this_month ?? 0} ${me.songs_this_month === 1 ? "song" : "songs"} this month`}</Text>
              </View>
            </View>
          </View>

          {/* payments */}
          <Section title="Payments">
            {me.payments?.length ? me.payments.map((p, i) => (
              <View key={p.ref} style={{ flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 12, borderTopWidth: i ? 1 : 0, borderTopColor: C.line }}>
                <View style={{ width: 38, height: 38, borderRadius: 12, backgroundColor: "#ECFDF3", alignItems: "center", justifyContent: "center" }}>
                  <Text style={{ fontFamily: F.bold, fontSize: 15, color: "#12805C" }}>✓</Text>
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.ink }}>{`Unlimited, ${p.plan}`}</Text>
                  <Text style={{ marginTop: 1, fontFamily: F.regular, fontSize: 12, color: C.muted }}>{`${day(p.paid_at)}  ·  Ref ${p.ref.slice(-8).toUpperCase()}`}</Text>
                </View>
                <Text style={{ fontFamily: F.bold, fontSize: 15, color: C.ink }}>{`GH₵${p.amount_ghs}`}</Text>
              </View>
            )) : (
              <Text style={{ fontFamily: F.regular, fontSize: 14, lineHeight: 20, color: C.muted }}>No payments yet. When you go Unlimited, your receipts show here.</Text>
            )}
          </Section>

          {/* settings */}
          <Section title="Your details"><NameForm current={me.name} /></Section>
          <Section title="Password"><PasswordForm /></Section>

          <Pressable onPress={signOut} accessibilityRole="button"
            style={({ pressed, hovered }: any) => ({ marginTop: 18, height: 50, borderRadius: 16, borderWidth: 1, borderColor: "#F1C9C9",
              backgroundColor: pressed || hovered ? "#FFF5F5" : C.bg, alignItems: "center", justifyContent: "center" })}>
            <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.danger }}>Sign out</Text>
          </Pressable>
          <Section title="Delete account"><DeleteForm /></Section>
          <View style={{ marginTop: 32 }}><LegalLinks /></View>
        </View>
      </ScrollView>
    </View>
  );
}

function DeleteForm() {
  const [open, setOpen] = useState(false);
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  if (!open) {
    return (
      <>
        <Text style={{ fontFamily: F.regular, fontSize: 14, lineHeight: 20, color: C.muted }}>Deletes your account, your songs and their parts. This can't be undone, and any Unlimited days left are lost.</Text>
        <Pressable onPress={() => setOpen(true)} accessibilityRole="button" style={{ marginTop: 12, minHeight: 40, justifyContent: "center", alignSelf: "flex-start" }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.danger }}>Delete my account</Text>
        </Pressable>
      </>
    );
  }
  const go = async () => {
    setBusy(true); setErr(null);
    try { await deleteAccount(pw); router.replace("/signin"); } catch (e: any) { setErr(e.message); setBusy(false); }
  };
  return (
    <View style={{ gap: 12 }}>
      <Field label="Type your password to confirm" value={pw} onChangeText={setPw} secure autoComplete="current-password" textContentType="password" />
      {err ? <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{err}</Text> : null}
      <View style={{ flexDirection: "row", gap: 16, alignItems: "center" }}>
        <Pressable onPress={go} disabled={busy || !pw} accessibilityRole="button"
          style={{ height: 46, paddingHorizontal: 20, borderRadius: 14, backgroundColor: C.danger, opacity: !pw ? 0.4 : 1, alignItems: "center", justifyContent: "center" }}>
          {busy ? <ActivityIndicator color="#fff" /> : <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>Delete everything</Text>}
        </Pressable>
        <Pressable onPress={() => { setOpen(false); setPw(""); }} accessibilityRole="button"><Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.muted }}>Cancel</Text></Pressable>
      </View>
    </View>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <View style={{ marginTop: 18, borderRadius: 22, borderWidth: 1, borderColor: C.line, padding: 18 }}>
      <Text style={{ fontFamily: F.bold, fontSize: 17, letterSpacing: -0.2, color: C.ink, marginBottom: 10 }}>{title}</Text>
      {children}
    </View>
  );
}

function SaveButton({ busy, title, onPress, disabled }: { busy: boolean; title: string; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable onPress={onPress} disabled={busy || disabled} accessibilityRole="button"
      style={{ height: 46, paddingHorizontal: 20, borderRadius: 14, backgroundColor: C.ink, opacity: disabled ? 0.4 : 1, alignItems: "center", justifyContent: "center", alignSelf: "flex-start" }}>
      {busy ? <ActivityIndicator color="#fff" /> : <Text style={{ fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>{title}</Text>}
    </Pressable>
  );
}

function NameForm({ current }: { current: string }) {
  const [name, setName] = useState(current);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const save = async () => {
    setBusy(true); setMsg(null);
    try { const r = await api("/api/me", { method: "PATCH", body: JSON.stringify({ name }) }); setMe(r.me); setMsg({ ok: true, text: "Saved." }); }
    catch (e: any) { setMsg({ ok: false, text: e.message }); }
    finally { setBusy(false); }
  };
  return (
    <View style={{ gap: 12 }}>
      <Field label="Name" value={name} onChangeText={setName} autoComplete="name" />
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
        <SaveButton busy={busy} title="Save name" onPress={save} disabled={!name.trim() || name.trim() === current} />
        {msg ? <Text style={{ fontFamily: F.semibold, fontSize: 13, color: msg.ok ? "#12805C" : C.danger }}>{msg.text}</Text> : null}
      </View>
    </View>
  );
}

function PasswordForm() {
  const [cur, setCur] = useState("");
  const [nw, setNw] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const save = async () => {
    setBusy(true); setMsg(null);
    try {
      await changePassword(cur, nw);
      setCur(""); setNw(""); setMsg({ ok: true, text: "Password changed. Other devices are signed out." });
    } catch (e: any) { setMsg({ ok: false, text: e.message }); }
    finally { setBusy(false); }
  };
  return (
    <View style={{ gap: 12 }}>
      <Field label="Current password" value={cur} onChangeText={setCur} secure autoComplete="current-password" textContentType="password" />
      <Field label="New password" value={nw} onChangeText={setNw} secure autoComplete="new-password" textContentType="newPassword" placeholder="At least 8 characters" />
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
        <SaveButton busy={busy} title="Change password" onPress={save} disabled={!cur || nw.length < 8} />
        {msg ? <Text style={{ flexShrink: 1, fontFamily: F.semibold, fontSize: 13, color: msg.ok ? "#12805C" : C.danger }}>{msg.text}</Text> : null}
      </View>
    </View>
  );
}
