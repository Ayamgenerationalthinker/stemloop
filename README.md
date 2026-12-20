# Unmix (formerly StemLoop)

Upload a song and get:

- **Stems:** vocals only, instrumental (everything except the voice), drums, bass, keys and other instruments.
- **The loop:** the song's own percussion loop (shakers, hand drums, bells, programmed loop sounds), taken out of the recording, with **no kick, no snare, no cymbal crashes** and no voice or instruments. It plays for the full length of the song, with or without a click.
- **Click:** a click track for the whole song, on the song's own bars.

## How the loop is made

1. Separate the song into vocals, drums, bass and other. On a GPU, the BS-RoFormer model removes the voice first, and Demucs `htdemucs_ft` then separates the instrumental. On CPUs, `htdemucs_ft` runs on the whole song.
2. Split the drum stem into kick, snare, toms, hi-hat, ride and crash (MDX23C DrumSep).
3. The loop is toms + hi-hat + ride. Shakers and hats land in the hi-hat part, hand drums in toms, and bells in ride.
4. Clean the loop (`pipeline/loopclean.py`):
   - A spectral mask removes anything that matches the other separated parts: voice, bass, keys, kick, snare and crash.
   - A gate silences the remaining haze between hits.
   - On "Woye Ohen", the level between hits dropped from -42 dB to -92 dB, which is silence.

## Parts

| Folder | What it is |
|---|---|
| `app/` | The app: React Native (Expo SDK 58, Expo Router), for Android, iPhone and the web |
| `pipeline/` | Audio engine: separation, loop extraction and cleaning, tempo and bars, click |
| `backend/webapp.py` | Upload, status and download API (FastAPI). It also serves the web version of the app |
| `backend/modal_app.py` | Modal: the web app, the processing worker (GPU or CPU) and a daily 7-day cleanup |
| `tests/` | Synthetic songs with known answers, pipeline, cleaning and API tests, and a local dev server |

## Deploying (automatic)

Every push to `main` runs `.github/workflows/deploy.yml`, which builds the web app (`expo export`) and deploys everything to Modal. The repo needs `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET` as GitHub secrets.

- Live site: https://princefiebor10--stemloop-web.us-east.modal.run
- **Switching to a GPU:** add a card in Modal, then add the GitHub repo *variable* `STEMLOOP_GPU` = `L4`. This turns on the stronger vocal model and cuts processing from about 2× the song length to about 1–2 minutes.

## Phone apps

The app is in `app/`. Build it in the cloud with EAS; no Mac or Android Studio is needed:

```
cd app
npm install
npx eas-cli@latest login            # free Expo account
npx eas-cli@latest build -p android --profile preview      # an .apk to install and share
npx eas-cli@latest build -p android --profile production   # for the Google Play Store
npx eas-cli@latest build -p ios --profile production       # for the App Store (needs an Apple developer account)
```

## Local development

```
pip install -r requirements.txt "fastapi[standard]" audio-separator
python3 -m pytest -q tests
cd app && npm install && npx expo export --platform web && cd ..
python3 tests/dev_server.py     # http://127.0.0.1:8765 using synthetic stems
```

## Accounts and payments

- People create an account (email and password) to upload. Everyone gets 5 free songs a month
  (`FREE_SONGS_PER_MONTH`), each up to 6 minutes (`FREE_MAX_MINUTES`). Paid songs can be up to 20 minutes.
- What people can buy (change with `STEMLOOP_PACKS`): 5 songs GH₵10, 15 songs GH₵25 (never expire),
  or Unlimited for 30 days GH₵49 (fair use: up to `PASS_SONG_CAP`=150 songs). Nothing renews by itself,
  so it all works with mobile money. A song that fails is given back.
- Payments go through Paystack (mobile money and card). To switch them on, add these GitHub
  repository secrets, then re-run the deploy:
  - `PAYSTACK_SECRET_KEY` (from Paystack: Settings → API Keys & Webhooks; start with the test key)
  - `PAYSTACK_WEBHOOK_SECRET` (optional, the webhook signing secret)
  - In Paystack set the webhook URL to `https://<your site>/api/pay/webhook`.
  Without a key the site works and shows "Payments open soon".
- The loop is switched off for now (`STEMLOOP_LOOP=1` turns it back on), so songs process faster.

## Results page

- Mixer: every part plays together with its own volume, mute and solo, plus a loop of 2, 4 or 8 bars.
- The song's key, BPM and time signature. Guitar and piano become their own parts when they are really there
  (`STEMLOOP_EXTRA_PARTS=0` turns that off).
- Download all (zip), or each part on its own.
- Sign-in photo: "A Band Performing in a Recording Studio" by cottonbro studio, Pexels (free to use under
  the Pexels license), saved in `app/assets/images/signin-band.jpg`.
