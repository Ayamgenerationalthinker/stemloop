import Page, { H, P } from "@/components/Page";
import { useInfo } from "@/info";

export default function Privacy() {
  const info = useInfo();
  const contact = info?.support_email || "the address on our Contact page";
  return (
    <Page title="Privacy">
      <P>Last updated 2 January 2027. Tunewell is run by Prince Ofosu Fiebor in Ghana. This page says what we keep about you and why.</P>
      <H>What we keep</H>
      <P>Your name, email address and a scrambled form of your password (we can't read it). The songs you upload and the parts made from them. Your plan, payments (amount, date, a Paystack reference) and how many songs you've used. A scrambled form of your network address, only to stop abuse.</P>
      <H>What we don't keep</H>
      <P>Card numbers and mobile money PINs. Payments are handled by Paystack, which has its own privacy policy. We don't sell your information and we don't show ads.</P>
      <H>How long</H>
      <P>Songs and their parts are deleted after 7 days, or 30 days for songs made on Unlimited. Your account stays until you delete it. Payment records are kept for our accounts, without your name or email once you delete your account.</P>
      <H>Who else sees it</H>
      <P>Our service providers, only to run Tunewell: Modal (computers and storage, in the United States), Paystack (payments) and our email provider (password reset emails). Nobody else, unless the law requires it.</P>
      <H>Your choices</H>
      <P>You can change your name and password, download your parts, and delete your account and songs at any time from your Account page. To ask what we hold about you, write to {contact}.</P>
      <H>Security</H>
      <P>Connections are encrypted, passwords are stored scrambled with a slow hash, sign-in attempts are limited, and we keep daily backups of accounts.</P>
    </Page>
  );
}
