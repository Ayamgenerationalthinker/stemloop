import { Linking, Text } from "react-native";
import Page, { P } from "@/components/Page";
import { useInfo } from "@/info";
import { C, F } from "@/theme";

export default function Contact() {
  const info = useInfo();
  const mail = info?.support_email;
  return (
    <Page title="Contact">
      <P>Questions, a song that didn't come out right, payments or refunds: we read every message.</P>
      {mail ? (
        <Text accessibilityRole="link" onPress={() => Linking.openURL(`mailto:${mail}`)}
          style={{ marginTop: 16, fontFamily: F.bold, fontSize: 18, color: C.blue }}>{mail}</Text>
      ) : (
        <P>Our support email is being set up.</P>
      )}
      <P>Write from your account's email and include the song's name or your payment reference, so we can find it quickly.</P>
    </Page>
  );
}
