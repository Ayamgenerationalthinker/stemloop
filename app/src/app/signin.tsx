import { useState } from "react";
import { View, Text, Pressable, ScrollView, KeyboardAvoidingView, Platform, useWindowDimensions, Image } from "react-native";
import { router, Redirect } from "expo-router";
import Logo, { NAME } from "@/components/Logo";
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
  const panel = (
    <View style={wide
        ? { flex: 1, margin: 16, borderRadius: 28, overflow: "hidden", backgroundColor: C.card }
        : { height: 280, marginHorizontal: 12, marginTop: 8, borderRadius: 24, overflow: "hidden", backgroundColor: C.card }}>
      <Image source={BAND} resizeMode="cover" accessibilityLabel="A band recording in a studio"
        style={{ position: "absolute", top: 0, left: 0, width: "100%", height: "100%" }} />
      <Svg style={{ position: "absolute", top: 0, left: 0, right: 0, bottom: 0 }} width="100%" height="100%" preserveAspectRatio="none" viewBox="0 0 1 1">
        <Defs>
          <LinearGradient id="shade" x1="0" y1="0" x2="0" y2="1">
            <Stop offset="0" stopColor="#0D0E13" stopOpacity="0.55" />
            <Stop offset="0.28" stopColor="#0D0E13" stopOpacity="0.05" />
            <Stop offset={wide ? "0.5" : "0.42"} stopColor="#0D0E13" stopOpacity="0.15" />
            <Stop offset="1" stopColor="#0D0E13" stopOpacity="0.92" />
          </LinearGradient>
        </Defs>
        <Rect x="0" y="0" width="1" height="1" fill="url(#shade)" />
      </Svg>
      <View style={{ flex: 1, padding: wide ? 44 : 22, justifyContent: "space-between" }}>
        <Logo light />
        <View>
          <Text style={{ fontFamily: F.bold, fontSize: wide ? 46 : 28, lineHeight: wide ? 50 : 32, letterSpacing: wide ? -1.6 : -0.8, color: "#fff" }}>
            Pull any song apart.
          </Text>
          {wide ? (
            <Text style={{ marginTop: 14, maxWidth: 440, fontFamily: F.regular, fontSize: 17, lineHeight: 26, color: "rgba(255,255,255,0.82)" }}>
              Vocals, drums, bass, guitar and keys, each on its own clean track. Mix them, loop a part, find the key.
            </Text>
          ) : null}
          <Text style={{ marginTop: wide ? 26 : 10, fontFamily: F.regular, fontSize: 11, color: "rgba(255,255,255,0.55)" }}>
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
        {up ? "Your first song is free. Then 10 free minutes every month." : `Sign in to ${NAME}.`}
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
      <Text style={{ marginTop: 16, textAlign: "center", fontFamily: F.regular, fontSize: 13, lineHeight: 19, color: C.muted }}>
        {up ? "No card needed to start." : "Forgot your password? Contact support."}
      </Text>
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
