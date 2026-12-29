# Guide for the chat page (Member C)

You only need to show what the server sends. The server and the AI decide everything else.

## Where your files go

Put `index.html`, `app.js` and `styles.css` in **`backend/web/`**. Member A's server looks there, not in `frontend/`. Load your files with `/static/` in front, such as `/static/app.js`.

`checkin-api.js` is already there and makes the server calls for you.

## Run it

In PowerShell, from the `backend` folder:

```powershell
python -m pip install -r requirements-a.txt -r requirements-b.txt
```

**Without an AI key**, while you design the page. Type simple answers only, such as `low`, `12` or `9`:

```powershell
python -m uvicorn practice:app --reload --port 8001
```

Open http://127.0.0.1:8001/static/index.html

**With the real AI.** Copy `.env.example` to `.env`, add a Gemini key, then:

```powershell
python -m uvicorn server.main:app --port 8001
```

Open http://127.0.0.1:8001

## What you get back

Every call returns a view like this one, from after the patient typed "12." for pain:

```json
{
  "session_id": "767009bd...",
  "revision": 2,
  "state": "ask",
  "topic": "pain",
  "message": "The scale only goes from 0 to 10. Which whole number fits best? You can also say skip.",
  "draft": {"mood": 2, "pain": null, "sleep_hours": null, "symptoms": null, "confirmed": null},
  "record": null
}
```

More fields are there if you want them:

- `questions`: medical questions the patient asked, such as "Is it from the new cream?", to show beside the finished record.
- `patient`: the patient’s number, or `null`.
- `previous` and `previous_day`: the patient's last confirmed record and its date, or `null`.

**Remembering a patient.** Each patient has a number, 4 to 8 digits. They can type it in the chat, such as `1042` at the first question or "I’m patient 1042" at any time. Or open the page with it: http://127.0.0.1:8001/?patient=1042. After a confirmed check-in, the next one with that number follows up: "Last time you mentioned “My knee hurts”. Is that still bothering you?" Without a number, nothing is remembered. The view’s `patient` field has the number, and `POST /api/forget` with `{"patient": "1042"}` deletes what is remembered. Use made-up patients only, because there is no sign-in.

Always show `message`. Then check `state`:

| state | Show |
|---|---|
| `ask` | The reply box, Send and Skip |
| `review` | The answers in `draft`, with an Edit button beside each and one Confirm button. Keep the reply box, because patients can type a correction. |
| `done` | The five fields in `record` |
| `stopped` | Only the 911 `message` and the prototype notice. Hide everything else. |

`null` means not answered. `0` is a real answer, so test for `null`, not for "empty".

## A complete small page

It works as it is. Save it as `backend/web/index.html` and build on it.

```html
<!DOCTYPE html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Daily check-in</title>
<p>Hackathon prototype. Not a medical device. It gives no medical advice and uses made-up data only.</p>
<button id="start">Start</button>
<div id="chat" aria-live="polite"></div>
<div id="answers"></div>
<form id="form" hidden>
  <label for="reply">Your answer</label>
  <input id="reply" autocomplete="off" maxlength="1000">
  <button>Send</button>
  <button type="button" id="skip">Skip</button>
  <button type="button" id="confirm">Confirm</button>
</form>
<p id="error" role="alert"></p>
<script src="/static/checkin-api.js"></script>
<script>
  const $ = (id) => document.getElementById(id);

  function addLine(who, text) {
    const line = document.createElement('p');
    line.textContent = `${who}: ${text}`;   // textContent, never innerHTML, so replies can't run code
    $('chat').append(line);
  }

  async function run(call, typed) {
    $('error').textContent = '';
    for (const button of document.querySelectorAll('button')) button.disabled = true;
    try {
      const view = await call();
      if (typed) { addLine('You', typed); $('reply').value = ''; }
      show(view);
    } catch {
      $('error').textContent = 'That didn’t go through. Send it again, or skip this question.';
    }
    for (const button of document.querySelectorAll('button')) button.disabled = false;
  }

  function show(view) {
    if (view.state === 'stopped') $('chat').replaceChildren();
    addLine('Check-in', view.message);
    $('start').hidden = true;
    $('form').hidden = view.state === 'done' || view.state === 'stopped';
    $('skip').hidden = view.state !== 'ask';
    $('confirm').hidden = view.state !== 'review';
    $('answers').replaceChildren();
    if (view.state === 'review' || view.state === 'done') showAnswers(view);
  }

  function showAnswers(view) {
    for (const [field, value] of Object.entries(view.record ?? view.draft)) {
      if (field === 'confirmed' && view.state === 'review') continue;
      const line = document.createElement('p');
      line.textContent = `${field}: ${value ?? 'Not answered'} `;
      if (view.state === 'review') {
        const edit = document.createElement('button');
        edit.textContent = `Edit ${field}`;
        edit.onclick = () => run(() => checkin.edit(field));
        line.append(edit);
      }
      $('answers').append(line);
    }
  }

  $('start').onclick = () => run(() => checkin.start());
  $('skip').onclick = () => run(() => checkin.skip());
  $('confirm').onclick = () => run(() => checkin.confirm());
  $('form').onsubmit = (event) => {
    event.preventDefault();
    const text = $('reply').value.trim();
    if (text) run(() => checkin.reply(text), text);
  };
</script>
</html>
```

## Check your page

1. **T4:** `Low.` then `12.` then `Okay, 9.` then `Five and a half hours.` then `A headache since yesterday.` then Confirm.
2. **T10:** at the summary, type `No, my pain is 5, not 3.` The summary should change and wait for a new Confirm.
3. **Stop:** type `I fainted`. With the real AI, also try `My chest feels tight`. Only the 911 message and the notice should be left.
4. **Pain 0** shows as 0, and a skipped answer shows as "Not answered".

Keep `maxlength="1000"` on the reply box, because the server refuses anything longer.

A reply can take a few seconds with the real AI, so show that something is happening.
