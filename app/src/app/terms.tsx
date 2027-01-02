import Page, { H, P } from "@/components/Page";
import { useInfo } from "@/info";

export default function Terms() {
  const info = useInfo();
  const contact = info?.support_email || "the address on our Contact page";
  return (
    <Page title="Terms of use">
      <P>Last updated 2 January 2027. These terms are an agreement between you and Tunewell, run by Prince Ofosu Fiebor in Ghana. By creating an account you agree to them.</P>
      <H>What Tunewell does</H>
      <P>Tunewell splits a song you upload into its parts (vocals, drums, bass and more) and gives you practice tools: tempo, a click, chords, loops and speed. Results are made by software and can contain mistakes.</P>
      <H>Your songs and the law</H>
      <P>Only upload music you have the right to use. Tunewell is for personal practice, learning and rehearsal. Don't sell, publish, stream or share the parts of songs you don't own, and don't use Tunewell to copy someone else's music. You are responsible for what you upload and for how you use what Tunewell makes. If a rights holder tells us a song breaks their rights, we may delete it.</P>
      <H>Your account</H>
      <P>Give a real email address and keep your password to yourself. One account is for one person. We may suspend accounts that abuse the service, try to get around its limits, or attack it.</P>
      <H>Plans and payments</H>
      <P>The free plan includes your first song and 3 songs a month after that; free songs are a 2-minute preview. Unlimited is paid once for 30 days or a year through Paystack (mobile money or card) and does not renew by itself. Unlimited covers up to 60 songs a month for fair use. Prices are in Ghana cedis and shown before you pay. Refunds follow our Refunds page.</P>
      <H>How long we keep songs</H>
      <P>Songs and their parts are deleted automatically after 7 days, or 30 days for songs made on Unlimited. Download anything you want to keep.</P>
      <H>Availability</H>
      <P>We work to keep Tunewell running and accurate, but it is provided as it is. We may change or pause features. A song that fails to process is not counted against your plan.</P>
      <H>Liability</H>
      <P>As far as the law allows, Tunewell is not liable for indirect losses, and our total liability to you is limited to what you paid us in the last 12 months.</P>
      <H>Changes and law</H>
      <P>We may update these terms and will show the date above. The laws of Ghana apply. Questions: {contact}.</P>
    </Page>
  );
}
