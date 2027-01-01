# Tunewell (formerly Unmix and StemLoop)

A practice app for church and band musicians: upload a song and get

- **Every part:** vocals (and lead and backing vocals apart), drums, bass, keys, guitar and piano when they're there, and the instrumental.
- **Practice tools:** chords in time, key change through all 12 keys (the singer keeps their own voice), speed, section loops, click and count-in.
- **Charts and downloads:** printable chord charts, your own mix as one file, or every part in a zip.

Live loops (the song's percussion loop for Ableton) is being built as a separate project; its code is on the `live-loops` branch.

## Parts

| Folder | What it is |
|---|---|
| `app/` | The app: React Native (Expo SDK 58, Expo Router), for Android, iPhone and the web |
| `pipeline/` | Audio engine: separation, tempo and bars, chords, key, click |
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

- People create an account (email and password) to upload. Free songs are a preview: only the first
  2 minutes are processed (`FREE_PREVIEW_SECONDS`). The first song has every part and tool; after that
  the free plan gives 3 previews a month (`FREE_SONGS_PER_MONTH`), split into vocals and the rest.
- Monthly compute budget, so Modal stays inside its free credits: free songs pause at about $12 of
  estimated use a month (`BUDGET_FREE_USD`), new songs for everyone at $25 (`BUDGET_TOTAL_USD`).
  An identical file someone already separated is copied, not separated again. Keys one up and one
  down are prepared in advance only for Unlimited songs, idle machines shut down after 20 seconds to 2 minutes, and reserve little so waiting costs almost nothing.
- Unlimited: GH₵49 for 30 days or GH₵399 for a year (change with `STEMLOOP_PACKS`). Paid once by mobile
  money or card through Paystack; nothing renews by itself, buying again adds the time. Fair use:
  `PASS_SONG_CAP`=150 songs a month. A song that fails is given back.
- Payments go through Paystack (mobile money and card). To switch them on, add these GitHub
  repository secrets, then re-run the deploy:
  - `PAYSTACK_SECRET_KEY` (Paystack dashboard: Settings, then API Keys & Webhooks; start with the test key `sk_test_…`)
  - `PAYSTACK_WEBHOOK_SECRET` (the webhook signing secret `whsec_…`, same page; recommended)
  - In Paystack set the webhook URL to `https://<your site>/api/pay/webhook`.
  - Full steps: `PAYSTACK_SETUP.md`.
  Without a key the site works and shows "Payments open soon".

## Results page (the practice player)

- Chords in time with the song (major/minor), with a "coming up" chord; tap a chord to jump there.
- Speed 0.5x to 1.5x without changing the pitch (on the device), with the BPM updated.
- Key change -6 to +6 semitones: every part is re-rendered on the server with ffmpeg's Rubber Band
  (every part keeps its natural tone, so the singer still sounds like the singer), once per key, then it's instant. Chords and the key follow.
- Count-in of 1 or 2 bars before playback, at the song's tempo and the chosen speed.
- Download your mix: one MP3 of the parts and volumes you set, in your key and speed.
- Instrument icons for every part; space bar plays and pauses on computers.

- Mixer: every part plays together with its own volume, mute and solo, plus a loop of 2, 4 or 8 bars.
- The song's key, BPM and time signature. Guitar and piano become their own parts when they are really there
  (`STEMLOOP_EXTRA_PARTS=0` turns that off).
- Download all (zip), or each part on its own.
- Sign-in photo: "A Band Performing in a Recording Studio" by cottonbro studio, Pexels (free to use under
  the Pexels license), saved in `app/assets/images/signin-band.jpg`.

## Speed

- Listening uses light AAC streams (`stem_*_play`, about a quarter of the 320k MP3); downloads stay full quality.
- Song files and the app's hashed scripts are cached by browsers; scripts are sent gzip-compressed.
- Play never waits: pressing play loads every part (iPhones only load then), shows "Loading the parts… %",
  and starts them together. A part that runs dry pauses everything until it's back.
- Without a GPU, songs over 110 s are cut into overlapping ~70 s pieces separated at the same time on
  separate machines (`separate_chunk`), then joined with cross-fades (`pipeline/chunked.py`).
- Export like Moises: "Audio mix" (one file of what you hear, mutes/volumes/key/speed) or
  "Separated tracks" (every part in one zip).
