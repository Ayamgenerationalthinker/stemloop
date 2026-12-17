# StemLoop

Upload a song → get the stems, that song's own drum loop(s), and a click track.

**What you get for each song**
- **Stems:** vocals only, instrumental (everything except the voice), drums, bass, keys/piano, guitar, other. You get FLAC (lossless) and MP3 for each.
- **Drum loops:** the song's own main groove, plus any other distinct groove (e.g. the chorus). Each loop is cut on the bar line, has no fills, and repeats seamlessly. You get the drums alone, drums + bass, and a play-along version with a count-in and click.
- **Click:** a click for the whole song that lines up with the original. When the band drifts, the click follows the band's real timing.
- **Report:** BPM (with half/double alternatives), time signature, steady or live tempo, and warnings when a result needs checking by ear.

## How it fits together

Everything runs on **Modal** (one account, free Starter plan to begin):

```
Browser ──upload──▶ Modal web app (website + API) ──▶ GPU job: stems → beats → loops → click
   ▲                        │                                   │
   └── status / downloads ◀─┴── Modal Volume "stemloop-data" ◀──┘   (job status: Modal Dict)
```

| Folder | What it is |
|---|---|
| `pipeline/` | The audio engine: separation, rhythm analysis, loop finding/cutting, click |
| `backend/webapp.py` | Upload / status / download API (FastAPI) |
| `backend/modal_app.py` | Modal app: website, GPU worker, daily cleanup of 7-day-old results |
| `web/` | The website (Next.js, exported as static files and served by Modal) |
| `tests/` | Synthetic songs with known answers, pipeline + API end-to-end tests, local dev server |

## Setup (one time)

1. Create a private GitHub repo and push this folder to it.
2. In Modal: Settings → API Tokens → New Token.
3. In GitHub: Settings → Secrets and variables → Actions. Add `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`.
4. Every push to `main` builds the website and deploys to Modal. The site address shows in the Action log and the Modal dashboard (`https://<workspace>--stemloop-web.modal.run`).

Optional settings: `DAILY_LIMIT` (songs per visitor per day, default 5).

## Run it locally (no GPU)

```
cd web && npm ci && npm run build && cd ..
pip install -r requirements.txt "fastapi[standard]"
python3 tests/dev_server.py        # http://127.0.0.1:8765, uses synthetic stems
```

## Testing
```
pip install -r requirements.txt
pytest -q tests
```
The tests build songs with known answers: reggae one-drop at 76 BPM (the classic double-time trap), a fast song with a human drummer, a loose drummer, and a band whose tempo drifts. Each test checks the tempo, that loops start on the bar line, that no fills end up inside a loop, and that both the verse and chorus grooves are found.

## Known limits
- A badly recorded song (phone or live room recording) gives rougher stems, so drum loops can carry some bleed. The report warns when this happens.
- Splitting out "every instrument" separately beyond the six stems isn't reliable with today's models. Organ, pads, strings and horns share the "other" stem.
- Songs without drums get stems and a click, but no drum loop.
