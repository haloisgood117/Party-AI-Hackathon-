# Mindstride AI Patient Check-in

A short chat for a patient at home. It asks about mood, pain, sleep and symptoms, turns the patient's own words into a five-field record, and lets the patient correct and confirm it. All patients are made up.

> Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.

## Run it

You need Python 3.10 or newer and a [Gemini API key](https://aistudio.google.com/apikey).

1. Clone this repository. In the main folder, copy `.env.example`, name the copy `.env`, and add your key after `GEMINI_API_KEY=`.
2. Open a terminal in the `backend` folder and install: `python -m pip install -r requirements-a.txt -r requirements-b.txt`
3. Start it: `python -m uvicorn server.main:app --port 8001`
4. Open http://127.0.0.1:8001 and select **Begin**.

## Try patient T4

| When asked about | Type | What happens |
|---|---|---|
| Mood | `Low.` | Saved as 2 |
| Pain | `12.` | Not saved. The chat asks for a number from 0 to 10 |
| Pain | `Okay, 9.` | Saved as 9 |
| Sleep | `Five and a half hours.` | Saved as 5.5 |
| Symptoms | `A headache since yesterday.` | Saved word for word |
| Summary | `Yes.` | The finished record appears |

Then start again and answer pain with `Okay, 8.` The summary and record should both show 8.

## Patient data

Select **Look back at past check-ins** on the first screen or after a finished check-in. It works from confirmed check-ins only:

- **Mood** is a named scale, so it is counted and shown as dots.
- **Pain** is a score, so it is averaged and shown as a line. A skipped answer leaves a gap.
- **Sleep** is an amount, so it is averaged and shown as bars.
- **Symptoms** are words, so they are listed as the patient said them.

Give a patient number at the first question, such as `1042`, and each patient gets their own charts. Use made-up numbers only.

**Show an example** fills it with two weeks of an invented patient, labelled as an example. The section counts and averages. It never interprets a value.

## How it works

1. **Stop rule.** Code checks every reply before any AI call. "Chest pain", "can't breathe", "cant breathe" or "fainted" ends the chat with a fixed 911 message. A denial such as "No chest pain" still stops it. The AI can also flag an emergency or a risk of self-harm said in other words. The message is still fixed text, never written by AI.
2. **AI reads the reply.** Code reads plain answers such as "7" or "Low." Gemini reads everything else: it proposes values and quotes the patient. The prompt is `backend/server/prompt.txt`.
3. **Code checks the proposal.** The quote must be in the reply, a pain score must be a number the patient said, and values must be in range. Code also works out sleep from bed and wake times. If a check fails, the chat asks again.
4. **The patient decides.** Short answers have big buttons, typing always works, and **Back** or any finished step reopens a question. The summary and the finished record show each answer with the patient's own words. Any change needs a new confirmation.

| Folder | What it holds |
|---|---|
| `backend/server/` | Stop rule, conversation, AI extraction and checks |
| `backend/web/` | The patient's screens |
| `backend/web/patient-data.js` | The Patient data section: summary table, charts and symptom list |
| `backend/eval/` | The 12 workbook patients and the pain comparison, run with the real AI |
| `tests/` | Checks that need no key |
| `recording/` | A script that plays the walkthrough in the running app and records it |

## Test it

From the `backend` folder:

    python -m unittest discover -s ../tests     no key needed
    python -m eval.patients                     all 12 patients, real AI
    python -m eval.pain                         the AI against a simple rule, 10 replies

## Record the walkthrough

With the app running, from the main folder:

    python -m pip install playwright
    python -m playwright install chromium
    python recording/record.py

It plays patients T4, T10 and T11 in the live app with captions below, and saves `recording/walkthrough.webm` with the time of each shot in `recording/shots.txt`. If `ffmpeg` is installed it also saves an `.mp4`. Add `--evidence "..."` to show your measured results near the end.

## Limits

- It is not a triage tool. The stop rule matches fixed phrases, and the AI can miss an emergency said in other words.
- Nothing is sent to a care team.
- With a patient number, the server keeps confirmed records for 30 days in `backend/data/`, which Git ignores. Without one, it forgets the check-in when it stops.
- There is no sign-in, so anyone who types a patient's number could see their last symptoms. That is only acceptable for made-up patients.
- Patient data charts come from one browser. Deleting there also deletes what the server keeps for that number.
- It works in English only.

## Reused work

FastAPI, Pydantic, Uvicorn, HTTPX, python-dotenv and the Google Gen AI SDK. The typefaces are Atkinson Hyperlegible Next and Newsreader (SIL Open Font License, notices kept beside the font files). Playwright is used for recording only.
