import { useState } from "react";
import { View, Text } from "react-native";
import { router } from "expo-router";
import Page, { P } from "@/components/Page";
import Field from "@/components/Field";
import Button from "@/components/Button";
import { api } from "@/auth";
import { useInfo } from "@/info";
import { C, F } from "@/theme";

export default function Forgot() {
  const info = useInfo();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  if (info && !info.reset_by_email) {
    return (
      <Page title="Forgot your password?">
        <P>Send us a message with the email you signed up with, and we'll help you back into your account.</P>
        <View style={{ marginTop: 24, gap: 10 }}>
          <Button title="Send us a message" onPress={() => router.push({ pathname: "/contact", params: { topic: "Sign-in" } })} />
          <Button title="Back to sign in" kind="plain" onPress={() => router.replace("/signin")} />
        </View>
      </Page>
    );
  }
  const send = async () => {
    setBusy(true); setError(null);
    try {
      const r = await api("/api/auth/forgot", { method: "POST", body: JSON.stringify({ email }) });
      setDone(r.message);
    } catch (e: any) { setError(e.message); }
    setBusy(false);
  };
  return (
    <Page title="Forgot your password?" width={480}>
      {done ? (
        <>
          <P>{done}</P>
          <View style={{ marginTop: 24 }}><Button title="Back to sign in" kind="plain" onPress={() => router.replace("/signin")} /></View>
        </>
      ) : (
        <>
          <P>Enter your account's email and we'll send you a link to choose a new password.</P>
          <View style={{ marginTop: 20 }}>
            <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false}
              keyboardType="email-address" autoComplete="email" textContentType="emailAddress" placeholder="you@example.com"
              onSubmitEditing={send} returnKeyType="send" />
          </View>
          {error ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 14, fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{error}</Text> : null}
          <View style={{ marginTop: 22 }}><Button title="Send reset link" onPress={send} busy={busy} disabled={!email.trim()} /></View>
        </>
      )}
    </Page>
  );
}
