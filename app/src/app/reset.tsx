import { useState } from "react";
import { View, Text } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import Page, { P } from "@/components/Page";
import Field from "@/components/Field";
import Button from "@/components/Button";
import { resetPassword } from "@/auth";
import { C, F } from "@/theme";

export default function Reset() {
  const { token } = useLocalSearchParams<{ token?: string }>();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true); setError(null);
    try { await resetPassword(String(token || ""), password); router.replace("/"); }
    catch (e: any) { setError(e.message); setBusy(false); }
  };
  return (
    <Page title="Choose a new password" width={480}>
      <P>Every device signed in to your account will be signed out, except this one.</P>
      <View style={{ marginTop: 20 }}>
        <Field label="New password" value={password} onChangeText={setPassword} secure autoComplete="new-password"
          textContentType="newPassword" placeholder="At least 8 characters" onSubmitEditing={save} returnKeyType="go" />
      </View>
      {error ? <Text accessibilityLiveRegion="polite" style={{ marginTop: 14, fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{error}</Text> : null}
      <View style={{ marginTop: 22 }}><Button title="Save new password" onPress={save} busy={busy} disabled={password.length < 8 || !token} /></View>
      {!token ? <P>This link is missing its code. Open the link from your email again.</P> : null}
    </Page>
  );
}
