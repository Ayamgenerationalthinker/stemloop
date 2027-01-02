import { useState } from "react";
import LegalLinks from "@/components/LegalLinks";
import { View, Text, Pressable, ScrollView, KeyboardAvoidingView, Platform, useWindowDimensions, Image } from "react-native";
import { router, Redirect } from "expo-router";
import Logo, { NAME } from "@/components/Logo";
import InstrumentIcon from "@/components/InstrumentIcon";
import Svg, { Defs, LinearGradient, Stop, Rect } from "react-native-svg";
import Field from "@/components/Field";
import Button from "@/components/Button";
import { signIn, signUp, useAuth } from "@/auth";
import { C, F } from "@/theme";

const BAND = require("../../assets/images/signin-band.jpg");

export default function SignIn() {
  const auth = useAuth();
  const { width } = useWindowDimensions();
  const wide = width >= 900;
  const [mode, setMode] = useState<"in" | "up">("up");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (auth.ready && auth.token) return <Redirect href="/" />;
  const up = mode === "up";

  const submit = async () => {
    setError(null);
    if (up && !name.trim()) return setError("Enter your name.");
    if (!email.trim()) return setError("Enter your email address.");
    if (password.length < (up ? 8 : 1)) return setError(up ? "Use a password of at least 8 characters." : "Enter your password.");
    setBusy(true);
    try {
      if (up) await signUp(name, email, password);
      else await signIn(email, password);
      router.replace("/");
    } catch (e: any) {
      setError(e.message);
    } finally { setBusy(false); }
  };

  const switchMode = (m: "in" | "up") => { setMode(m); setError(null); };

  // the picture side: a band in the studio (Pexels photo, free to use under the Pexels license)
  // with a frosted preview of what you get: the song's parts, each on its own track
  const panel = (
    <View style={wide
        ? { flex: 1, margin: 16, borderRadius: 28, overflow: "hidden", backgroundColor: C.card }
        : { height: 330, marginHorizontal: 12, marginTop: 8, borderRadius: 26, overflow: "hidden", backgroundColor: C.card }}>
      <Image source={BAND} resizeMode="cover" accessibilityLabel="A band recording in a studio"
        style={{ position: "absolute", top: 0, left: 0, width: "100%", height: "100%" }} />
      <Svg style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0 }} width="100%" height="100%" preserveAspectRatio="none" viewBox="0 0 1 1">
        <Defs>
          <LinearGradient id="shade" x1="0" y1="0" x2="0" y2="1">
            <Stop offset="0" stopColor="#0D0E13" stopOpacity="0.6" />
            <Stop offset="0.25" stopColor="#0D0E13" stopOpacity="0.05" />
            <Stop offset="0.45" stopColor="#0D0E13" stopOpacity="0.1" />
            <Stop offset="1" stopColor="#0D0E13" stopOpacity="0.95" />
          </LinearGradient>
        </Defs>
        <Rect x="0" y="0" width="1" height="1" fill="url(#shade)" />
      </Svg>
      <View style={{ flex: 1, padding: wide ? 40 : 20, justifyContent: "space-between" }}>
        <Logo light />
        <View>
          <Text accessibilityRole="header" style={{ fontFamily: F.bold, fontSize: wide ? 54 : 30, lineHeight: wide ? 56 : 33,
            letterSpacing: wide ? -2 : -0.9, color: "#fff", maxWidth: wide ? 520 : undefined }}>
            Pull any song apart.
          </Text>
          <View style={{ marginTop: wide ? 26 : 14 }}><PartsPreview wide={wide} /></View>
          <Text style={{ marginTop: wide ? 18 : 10, fontFamily: F.regular, fontSize: 10, color: "rgba(255,255,255,0.45)" }}>
            Photo: cottonbro studio, Pexels
          </Text>
        </View>
      </View>
    </View>
  );

  // the form side
  const form = (
    <View style={{ width: "100%", maxWidth: 400, alignSelf: "center" }}>
      {/* sign up / sign in switch */}
      <View accessibilityRole="tablist" style={{ flexDirection: "row", backgroundColor: C.chip, borderRadius: 14, padding: 4 }}>
        {(["up", "in"] as const).map((m) => {
          const on = mode === m;
          return (
            <Pressable key={m} onPress={() => switchMode(m)} accessibilityRole="tab" accessibilityState={{ selected: on }}
              style={{ flex: 1, height: 42, borderRadius: 11, alignItems: "center", justifyContent: "center",
                backgroundColor: on ? C.bg : "transparent",
                ...(on ? { shadowColor: "#15161C", shadowOpacity: 0.08, shadowRadius: 6, shadowOffset: { width: 0, height: 1 }, elevation: 1 } : null) }}>
              <Text style={{ fontFamily: F.semibold, fontSize: 15, color: on ? C.ink : C.muted }}>{m === "up" ? "Sign up" : "Sign in"}</Text>
            </Pressable>
          );
        })}
      </View>

      <Text accessibilityRole="header" style={{ marginTop: 32, fontFamily: F.bold, fontSize: 30, lineHeight: 34, letterSpacing: -0.9, color: C.ink }}>
        {up ? "Create your account" : "Welcome back"}
      </Text>
      <Text style={{ marginTop: 8, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>
        {up ? "Your first song is on us." : `Good to see you again. Sign in to ${NAME}.`}
      </Text>

      <View style={{ marginTop: 28, gap: 16 }}>
        {up ? <Field label="Name" value={name} onChangeText={setName} autoComplete="name" textContentType="name" placeholder="Your name" /> : null}
        <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false}
          keyboardType="email-address" autoComplete="email" textContentType="emailAddress" placeholder="you@example.com" />
        <Field label="Password" value={password} onChangeText={setPassword} secure
          autoComplete={up ? "new-password" : "current-password"} textContentType={up ? "newPassword" : "password"}
          placeholder={up ? "At least 8 characters" : "Your password"} onSubmitEditing={submit} returnKeyType="go" />
      </View>

      {error ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 16, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.danger }}>{error}</Text> : null}

      <View style={{ marginTop: 26 }}>
        <Button title={up ? "Create account" : "Sign in"} onPress={submit} busy={busy} />
      </View>
      {up ? (
        <View style={{ marginTop: 18, flexDirection: "row", flexWrap: "wrap", justifyContent: "center", columnGap: 16, rowGap: 8 }}>
          {["First song free", "No card needed", "Pay with MoMo"].map((t) => (
            <View key={t} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
              <View style={{ width: 16, height: 16, borderRadius: 8, backgroundColor: "#E7EAFF", alignItems: "center", justifyContent: "center" }}>
                <Text style={{ fontFamily: F.bold, fontSize: 10, color: C.blue }}>✓</Text>
              </View>
              <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted }}>{t}</Text>
            </View>
          ))}
        </View>
      ) : (
        <Pressable onPress={() => router.push("/forgot")} accessibilityRole="link" style={{ marginTop: 16, alignSelf: "center", minHeight: 32, justifyContent: "center" }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 14, color: C.blue }}>Forgot your password?</Text>
        </Pressable>
      )}
      <Text style={{ marginTop: 24, textAlign: "center", fontFamily: F.regular, fontSize: 12, lineHeight: 18, color: C.muted }}>
        {up ? "By creating an account you agree to the Terms and Privacy policy." : " "}
      </Text>
      <View style={{ marginTop: 10 }}><LegalLinks /></View>
    </View>
  );

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      {wide ? (
        <View style={{ flex: 1, flexDirection: "row" }}>
          {panel}
          <ScrollView style={{ flex: 1 }} keyboardShouldPersistTaps="handled"
            contentContainerStyle={{ flexGrow: 1, justifyContent: "center", paddingHorizontal: 48, paddingVertical: 40 }}>
            {form}
          </ScrollView>
        </View>
      ) : (
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ flexGrow: 1, paddingBottom: 32 }}>
          {panel}
          <View style={{ paddingHorizontal: 24, paddingTop: 28 }}>{form}</View>
        </ScrollView>
      )}
    </KeyboardAvoidingView>
  );
}


// A frosted card over the photo: the parts you get, each with its icon and a waveform.
const PREVIEW = [
  { key: "vocals", name: "Vocals", color: "#8C9BFF", seed: 1 },
  { key: "drums", name: "Drums", color: "#5B6BFF", seed: 2 },
  { key: "bass", name: "Bass", color: "#F2B33D", seed: 3 },
  { key: "piano", name: "Keys", color: "#B78BFF", seed: 4 },
] as const;
const bars = (seed: number, n: number) =>
  Array.from({ length: n }, (_, i) => {
    const v = Math.abs(Math.sin(i * 0.55 + seed * 1.7) * Math.cos(i * 0.21 + seed)) * 0.85 + 0.15;
    return seed === 2 ? (i % 4 === 0 ? 1 : i % 2 === 0 ? 0.55 : 0.2) : v;   // drums: hits on the beat
  });

function PartsPreview({ wide }: { wide: boolean }) {
  const glass = { backgroundColor: "rgba(20,21,28,0.55)", borderWidth: 1, borderColor: "rgba(255,255,255,0.14)",
    ...(Platform.OS === "web" ? ({ backdropFilter: "blur(16px)", WebkitBackdropFilter: "blur(16px)" } as any) : null) };
  if (!wide) {
    return (
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }} accessibilityLabel="Vocals, drums, bass and keys, each on its own track">
        {PREVIEW.map((p) => (
          <View key={p.key} style={[glass, { height: 34, paddingHorizontal: 11, borderRadius: 17, flexDirection: "row", alignItems: "center", gap: 7 }]}>
            <InstrumentIcon name={p.key} color={p.color} size={16} />
            <Text style={{ fontFamily: F.semibold, fontSize: 13, color: "#fff" }}>{p.name}</Text>
          </View>
        ))}
      </View>
    );
  }
  return (
    <View style={[glass, { maxWidth: 440, borderRadius: 22, padding: 16, gap: 12 }]} accessibilityLabel="Vocals, drums, bass and keys, each on its own track">
      {PREVIEW.map((p) => (
        <View key={p.key} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <View style={{ width: 34, height: 34, borderRadius: 10, backgroundColor: "rgba(255,255,255,0.08)", alignItems: "center", justifyContent: "center" }}>
            <InstrumentIcon name={p.key} color={p.color} size={18} />
          </View>
          <Text style={{ width: 58, fontFamily: F.semibold, fontSize: 14, color: "#fff" }}>{p.name}</Text>
          <View style={{ flex: 1, height: 26, flexDirection: "row", alignItems: "center", gap: 2 }}>
            {bars(p.seed, 34).map((v, i) => (
              <View key={i} style={{ flex: 1, height: Math.max(3, v * 26), borderRadius: 2, backgroundColor: p.color, opacity: 0.35 + v * 0.65 }} />
            ))}
          </View>
        </View>
      ))}
    </View>
  );
}
