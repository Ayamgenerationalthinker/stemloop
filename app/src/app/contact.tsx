import { useState } from "react";
import { Pressable, Text, TextInput, View, Platform } from "react-native";
import { router, useLocalSearchParams } from "expo-router";
import Page from "@/components/Page";
import Field from "@/components/Field";
import Button from "@/components/Button";
import { api, useAuth } from "@/auth";
import { C, F } from "@/theme";

const TOPICS = ["A song", "Payment", "Refund", "Sign-in", "Other"];

export default function Contact() {
  const auth = useAuth();
  const { topic: given } = useLocalSearchParams<{ topic?: string }>();
  const [name, setName] = useState(auth.me?.name || "");
  const [email, setEmail] = useState(auth.me?.email || "");
  const [topic, setTopic] = useState(TOPICS.includes(String(given)) ? String(given) : "A song");
  const [message, setMessage] = useState("");
  const [trap, setTrap] = useState("");
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async () => {
    setBusy(true); setError(null);
    try {
      await api("/api/contact", { method: "POST", body: JSON.stringify({ name, email, topic, message, website: trap }) });
      setSent(true);
    } catch (e: any) { setError(e.message); }
    setBusy(false);
  };

  if (sent) {
    return (
      <Page title="Message sent" lead="Thanks. We'll reply to your email, usually within a day.">
        <View style={{ marginTop: 16, gap: 10 }}>
          <Button title="Back to Tunewell" onPress={() => router.replace("/")} />
        </View>
      </Page>
    );
  }
  return (
    <Page title="Contact" lead="Questions about a song, payments or refunds: send us a message and we'll reply by email." width={600}>
      <View style={{ marginTop: 8, gap: 16 }}>
        <View>
          <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted, marginBottom: 8 }}>What is it about?</Text>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }} accessibilityRole="radiogroup">
            {TOPICS.map((t) => {
              const on = topic === t;
              return (
                <Pressable key={t} onPress={() => setTopic(t)} accessibilityRole="radio" accessibilityState={{ checked: on }}
                  style={{ height: 38, paddingHorizontal: 16, borderRadius: 19, backgroundColor: on ? C.ink : C.chip, justifyContent: "center" }}>
                  <Text style={{ fontFamily: F.semibold, fontSize: 14, color: on ? "#fff" : C.ink }}>{t}</Text>
                </Pressable>
              );
            })}
          </View>
        </View>
        <Field label="Your name" value={name} onChangeText={setName} autoComplete="name" textContentType="name" placeholder="Your name" />
        <Field label="Your email" value={email} onChangeText={setEmail} autoCapitalize="none" autoCorrect={false}
          keyboardType="email-address" autoComplete="email" textContentType="emailAddress" placeholder="you@example.com" />
        <View>
          <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted, marginBottom: 8 }}>Message</Text>
          <TextInput value={message} onChangeText={setMessage} multiline maxLength={4000} accessibilityLabel="Message"
            placeholder="Tell us what happened. Include the song's name or your payment reference if it's about one."
            placeholderTextColor="#9AA0AE"
            style={{ minHeight: 150, borderRadius: 16, borderWidth: 1, borderColor: C.line, padding: 16, fontFamily: F.regular,
              fontSize: 16, lineHeight: 23, color: C.ink, textAlignVertical: "top", ...(Platform.OS === "web" ? { outlineColor: C.blue } as any : {}) }} />
        </View>
        {/* hidden from people; robots fill it in */}
        <TextInput value={trap} onChangeText={setTrap} accessibilityElementsHidden importantForAccessibility="no-hide-descendants"
          style={{ position: "absolute", left: -9999, width: 1, height: 1, opacity: 0 }} {...({ tabIndex: -1, "aria-hidden": true, name: "website" } as any)} />
        {error ? <Text accessibilityLiveRegion="polite" style={{ fontFamily: F.semibold, fontSize: 14, color: C.danger }}>{error}</Text> : null}
        <Button title="Send message" onPress={send} busy={busy} disabled={!name.trim() || !email.trim() || message.trim().length < 5} />
      </View>
    </Page>
  );
}
