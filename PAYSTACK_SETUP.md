# Switching on payments (Paystack)

Tunewell takes payment through Paystack, by mobile money (MTN MoMo, Telecel Cash, AT Money) or card, in cedis.
The code is already in place. It needs a Paystack business, two keys stored as GitHub secrets, and a webhook address.

Never paste a key into a chat, an email or the code. Keys go only into GitHub secrets (step 4).

## 1. Create the Paystack business

1. Sign up at https://dashboard.paystack.com/#/signup with your email. Choose **Ghana**.
2. Pick the business type:
   - **Starter business**: no business registration yet. You need a Ghana Card (or passport) and a personal mobile money or bank account for payouts. All the names must match.
   - **Registered business**: once "Tunewell" (or your company) is registered with the Registrar-General, you add the certificate, the registration form, your TIN and a bank account in the business name.
3. You start in **Test mode**. Nothing real is charged.

## 2. Fill in Compliance (to go live later)

Dashboard, then **Compliance**: Profile, Contact, Owner (Starter) or Documents (Registered), and Account (where payouts go).
Paystack reviews it. After approval you can switch to **Live mode**. Payouts reach your account the next working day.

## 3. Copy the two keys (Test first)

Dashboard, then **Settings**, then **API Keys & Webhooks** (with the switch at the top set to **Test**):

- **Secret key**: starts with `sk_test_` (later `sk_live_`).
- **Webhook signing secret**: starts with `whsec_`. If you don't see one, create it on the same page (Developers, API configuration).

The public key (`pk_…`) isn't needed: the app never takes card details itself, it sends people to Paystack's own payment page.

## 4. Put the keys in GitHub (as secrets)

GitHub, then the **stemloop** repository, then **Settings**, then **Secrets and variables**, then **Actions**, then **New repository secret**:

| Name | Value |
|---|---|
| `PAYSTACK_SECRET_KEY` | the `sk_test_…` key |
| `PAYSTACK_WEBHOOK_SECRET` | the `whsec_…` secret |

These two should already be there (they deploy the site):

| Name | Value |
|---|---|
| `MODAL_TOKEN_ID` | from Modal |
| `MODAL_TOKEN_SECRET` | from Modal |

Under the **Variables** tab (not Secrets), add `STEMLOOP_GPU` = `T4` to use a GPU.

## 5. Set the webhook address in Paystack

Dashboard, then **Settings**, then **API Keys & Webhooks**, in Test mode:

- **Test Webhook URL**: `https://princefiebor10--stemloop-web.us-east.modal.run/api/pay/webhook`
- **Test Callback URL**: leave it empty. The app sends its own return page (`/paid`) with every payment.

When you go live, put the same address in **Live Webhook URL**.

## 6. Deploy

GitHub, then **Actions**, then **Deploy Tunewell to Modal**, then **Run workflow** (or push anything to `main`).
The deploy copies the keys into Modal. Modal needs credit on the account first.

Until a key is set, the Plans screen says payments open soon.

## 7. Test a payment (Test mode, no real money)

1. Open the site, sign in, go to **Plans**, choose **Monthly (49 cedis)** and tap **Pay**.
2. On Paystack's page use a test card: `4084 0840 8408 4081`, any future expiry date, CVV `408`.
   Or test mobile money with the MTN number `0551234987`.
3. You come back to Tunewell and the plan shows as Unlimited.
4. In the Paystack dashboard, **Transactions** shows the test payment as successful.

If the plan doesn't switch on: check the webhook address in step 5, then in Paystack open the transaction and look at the webhook attempts.

## 8. Go live

After Paystack approves your Compliance:

1. Switch the dashboard to **Live**, copy the live secret key (`sk_live_…`) and the live `whsec_…`.
2. In GitHub, **update** `PAYSTACK_SECRET_KEY` and `PAYSTACK_WEBHOOK_SECRET` with the live values.
3. Set the **Live Webhook URL** (step 5).
4. Run the deploy again (step 6).
5. Make one real payment of 49 cedis yourself to check the whole flow.

## How it works (for reference)

- The app asks the server to start a payment. The server creates it at Paystack with the price in cedis and a reference starting `sl_`, then sends the person to Paystack's page.
- After paying, the person comes back to `/paid`. At the same time Paystack calls the webhook.
- Both ask Paystack directly whether the payment succeeded (amount, currency and reference must match). The plan is added exactly once.
- The webhook is checked with the `whsec_` signing secret (the `Paystack-Signature` header, rejected if older than 5 minutes). The old `x-paystack-signature` check with the secret key also works.
- Prices: `STEMLOOP_PACKS` in `backend/accounts.py` (49 cedis for 30 days, 399 cedis for a year). Nothing renews by itself.
