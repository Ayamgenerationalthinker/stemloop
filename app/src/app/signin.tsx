import { useState } from "react";
import { View, Text, Pressable, ScrollView, KeyboardAvoidingView, Platform } from "react-native";
import { router, Redirect } from "expo-router";
import Logo from "@/components/Logo";
import Field from "@/components/Field";
import Button from "@/components/Button";
import { signIn, signUp, useAuth } from "@/auth";
import { C, F } from "@/theme";

export default function SignIn() {
  const auth = useAuth();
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

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ flexGrow: 1, paddingHorizontal: 24, paddingTop: 24, paddingBottom: 28 }}>
        <Logo />
        <Text accessibilityRole="header" style={{ marginTop: 48, fontFamily: F.bold, fontSize: 34, lineHeight: 38, letterSpacing: -1.1, color: C.ink }}>
          {up ? "Create your account" : "Welcome back"}
        </Text>
        <Text style={{ marginTop: 10, fontFamily: F.regular, fontSize: 16, lineHeight: 24, color: C.muted }}>
          {up ? "Your first 3 songs every month are free." : "Sign in to get your stems."}
        </Text>

        <View style={{ marginTop: 32, gap: 16 }}>
          {up ? <Field label="Name" value={name} onChangeText={setName} autoComplete="name" textContentType="name" placeholder="Your name" /> : null}
          <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false}
            keyboardType="email-address" autoComplete="email" textContentType="emailAddress" placeholder="you@example.com" />
          <Field label="Password" value={password} onChangeText={setPassword} secure
            autoComplete={up ? "new-password" : "current-password"} textContentType={up ? "newPassword" : "password"}
            placeholder={up ? "At least 8 characters" : "Your password"} onSubmitEditing={submit} returnKeyType="go" />
        </View>

        {error ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 16, fontFamily: F.semibold, fontSize: 14, lineHeight: 20, color: C.danger }}>{error}</Text> : null}

        <View style={{ marginTop: 28 }}>
          <Button title={up ? "Create account" : "Sign in"} onPress={submit} busy={busy} />
        </View>

        <View style={{ marginTop: "auto", paddingTop: 32, flexDirection: "row", justifyContent: "center", alignItems: "center" }}>
          <Text style={{ fontFamily: F.regular, fontSize: 15, color: C.muted }}>{up ? "Already have an account?" : "New to StemLoop?"}</Text>
          <Pressable onPress={() => { setMode(up ? "in" : "up"); setError(null); }} accessibilityRole="button"
            style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: 6 }}>
            <Text style={{ fontFamily: F.semibold, fontSize: 15, color: C.blue }}>{up ? "Sign in" : "Create account"}</Text>
          </Pressable>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
