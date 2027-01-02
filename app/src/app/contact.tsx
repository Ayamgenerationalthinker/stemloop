import { Linking, Pressable, Text, View } from "react-native";
import Page, { P } from "@/components/Page";
import { useInfo } from "@/info";
import { C, F } from "@/theme";

export default function Contact() {
  const info = useInfo();
  const mail = info?.support_email;
  return (
    <Page title="Contact" lead="Questions about a song, payments or refunds: we read every message.">
      {mail ? (
        <View style={{ marginTop: 16, borderRadius: 20, borderWidth: 1, borderColor: C.line, padding: 20, gap: 14 }}>
          <Text style={{ fontFamily: F.semibold, fontSize: 13, color: C.muted }}>Email</Text>
          <Text selectable style={{ fontFamily: F.bold, fontSize: 18, color: C.ink }}>{mail}</Text>
          <Pressable onPress={() => Linking.openURL(`mailto:${mail}`)} accessibilityRole="link"
            style={({ pressed }) => ({ alignSelf: "flex-start", height: 46, paddingHorizontal: 20, borderRadius: 14, backgroundColor: C.blue,
              opacity: pressed ? 0.85 : 1, alignItems: "center", justifyContent: "center" })}>
            <Text style={{ fontFamily: F.semibold, fontSize: 15, color: "#fff" }}>Write to us</Text>
          </Pressable>
        </View>
      ) : null}
      <P>Write from your account's email and include the song's name or your payment reference, so we can find it quickly.</P>
    </Page>
  );
}
