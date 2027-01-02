import Page, { H, P } from "@/components/Page";
import { useInfo } from "@/info";

export default function Refunds() {
  const info = useInfo();
  const contact = info?.support_email || "the address on our Contact page";
  return (
    <Page title="Refunds">
      <P>Unlimited is paid once and never renews by itself, so you are never charged again without choosing to.</P>
      <H>Change your mind</H>
      <P>Within 7 days of paying, if you've processed 3 songs or fewer on Unlimited, we refund you in full.</P>
      <H>If something doesn't work</H>
      <P>A song that fails to process is never counted. If Tunewell doesn't work for you and we can't fix it, we refund the unused part of your plan.</P>
      <H>How</H>
      <P>Write to {contact} from your account's email with your payment reference (it's on your Account page). Refunds go back through Paystack to the card or mobile money wallet you paid with, usually within 5 to 10 working days.</P>
    </Page>
  );
}
