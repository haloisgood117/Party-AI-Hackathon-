// Member C. The patient's screens. The server decides everything: this file shows
// the view it sends. checkin-api.js makes the calls. See docs/part-c-guide.md.
const $ = (id) => document.getElementById(id);

const NAMES = { mood: "Mood", pain: "Pain", sleep_hours: "Sleep", symptoms: "Symptoms" };
const MOODS = { 1: "Very low", 2: "Low", 3: "Okay", 4: "Good", 5: "Very good" };
const REFER = "Please ask your care team about that.";
const RECORD_FIELDS = ["mood", "pain", "sleep_hours", "symptoms", "confirmed"];

let said = {};        // the patient's words behind each answer, so they can be checked
let shown = null;     // the last view on screen
let readyAt = 0;      // taps before this moment are ignored. See tooSoon()
let pending = 0;      // calls still waiting for the server

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;   // textContent, never innerHTML, so replies can't run code
  return node;
}

function bubble(who, text) {
  const p = el("p", who, text);
  $("chat").append(p);
  return p;
}

// The care-team line gets its own bubble, before the next question. Returns the first bubble.
function say(message) {
  if (!message.startsWith(REFER + " ")) return bubble("bot", message);
  const first = bubble("bot", REFER);
  bubble("bot", message.slice(REFER.length + 1));
  return first;
}

// Values in plain words. null means no answer, and 0 is a real answer.
function plain(field, value, short) {
  if (value === null) return short ? "" : "Not answered";
  if (field === "mood") return MOODS[value];
  if (field === "pain") return short ? `${value}/10` : `${value} out of 10`;
  if (field === "sleep_hours") {
    const all = Math.round(value * 60), h = Math.floor(all / 60), m = all % 60;
    if (short) return `${h} h${m ? ` ${m} min` : ""}`;
    return `${h} ${h === 1 ? "hour" : "hours"}${m ? ` ${m} minutes` : ""}`;
  }
  return value;
}

// The patient's words under a value, unless the value already is those words.
function wordsFor(field, value) {
  if (said[field]) return said[field] === value ? null : el("div", "said", `You said: “${said[field]}”`);
  return value === null ? el("div", "said", "Skipped") : null;
}

// ---- answer buttons ----

// For hands that find a keyboard hard. A button sends words the patient could have typed,
// so the server checks it like any other reply. Each entry is [button text, words sent].
function choicesFor(topic, half) {
  if (topic === "mood") return Object.values(MOODS).map((mood) => [mood, mood]);
  if (topic === "pain") return [...Array(11).keys()].map((n) => [n ? `${n}` : "0 No pain", `${n}`]);
  if (topic === "sleep_hours") return Array.from({ length: 12 }, (_, i) => i + 1).map((h) =>
    half ? [`${h}½`, `${h} and a half hours`] : [`${h}`, h === 1 ? "1 hour" : `${h} hours`]);
  return [["No symptoms", "No symptoms"]];
}

function choice(label, words) {
  const button = el("button", "choice", label);
  button.type = "button";
  button.disabled = pending > 0;
  button.setAttribute("aria-label", words);
  button.onclick = () => {
    if (tooSoon()) return;
    $("reply").value = "";                                 // drop words left from a failed try
    send(words);
  };
  return button;
}

function showChoices(topic, half = false) {
  const box = $("choices");
  box.hidden = !topic;
  box.className = topic || "";
  box.replaceChildren();
  if (!topic) return;
  box.append(...choicesFor(topic, half).map(([label, words]) => choice(label, words)));
  if (topic === "pain") box.append(el("p", "small", "10 is the worst pain."));
  if (topic === "sleep_hours") {
    const toggle = el("button", "choice", "Add half an hour");
    toggle.type = "button";
    toggle.id = "half";
    toggle.disabled = pending > 0;
    toggle.setAttribute("aria-pressed", half);
    toggle.onclick = () => {
      if (tooSoon()) return;
      showChoices(topic, !half);
      holdTaps();
      $("half").focus({ preventScroll: true });
    };
    box.append(choice("No sleep", "No sleep"), toggle);
  }
}

// A shaky hand can tap twice. The second tap must not land on whatever just appeared.
function holdTaps() { readyAt = performance.now() + 600; }
function tooSoon() { return performance.now() < readyAt; }

// ---- showing a view ----

function show(view) {
  if (shown && shown.state === "stopped") return;          // nothing follows a stop
  shown = view;
  holdTaps();
  const { state } = view, stopped = state === "stopped", over = stopped || state === "done";
  document.body.classList.toggle("is-stopped", stopped);
  if (state === "done") patientData.add(view, said);       // a stopped check-in is never kept
  $("welcome").hidden = true;
  $("data").hidden = true;
  $("seeData").hidden = state !== "done";
  $("checkin").hidden = stopped;
  $("stopped").hidden = !stopped;
  $("slots").hidden = state !== "ask";
  $("form").hidden = over;
  $("again").hidden = state !== "done";                    // a stop shows only its message. Reload to start again.
  if (stopped) return showStop(view.message);

  const line = say(view.message);
  $("skip").hidden = state !== "ask";
  $("label").textContent = state === "review" ? "Say yes, or what to change" : "Or type your answer";
  showChoices(state === "ask" ? view.topic : null);
  showSlots(view);
  showReview(view);
  if (!over && matchMedia("(pointer: fine)").matches) $("reply").focus({ preventScroll: true });
  // Show the whole form if it fits. On a small screen, keep the question in sight instead.
  const top = line.getBoundingClientRect().top - $("top").offsetHeight - 12;
  const bottom = $("form").getBoundingClientRect().bottom + 12 - innerHeight;
  window.scrollBy(0, state === "ask" ? Math.min(top, bottom) : top);
}

function showStop(message) {
  $("chat").replaceChildren();
  $("review").replaceChildren();
  $("reply").value = "";
  $("stopText").replaceChildren(...message.split(/(?<=\.) /).map((part) => el("span", "", part)));
  window.scrollTo(0, 0);
}

function showSlots(view) {
  $("slots").replaceChildren(...Object.keys(NAMES).map((field) => {
    const value = view.draft[field];
    const li = el("li", (field === view.topic ? "now " : "") + (value === null ? "" : "filled"), NAMES[field]);
    li.append(el("b", "", plain(field, value, true)));
    return li;
  }));
}

function showReview(view) {
  $("review").replaceChildren();
  $("review").hidden = view.state === "ask";
  if (view.state === "done") $("review").append(recordSheet(view.record));
  if (view.state === "review") $("review").append(summarySheet(view.draft));
}

function summarySheet(draft) {
  const sheet = el("div", "sheet");
  sheet.append(el("h2", "", "Your summary"));
  for (const field of Object.keys(NAMES)) {
    const line = el("div", "line"), left = el("div");
    left.append(el("div", "name", NAMES[field]), el("div", "value", plain(field, draft[field])));
    left.append(wordsFor(field, draft[field]) ?? "");
    const change = el("button", "change", "Change");
    change.type = "button";
    change.setAttribute("aria-label", `Change ${NAMES[field].toLowerCase()}`);
    change.onclick = () => press(() => checkin.edit(field));
    line.append(left, change);
    sheet.append(line);
  }
  const yes = el("button", "primary", "Yes, confirm");
  yes.type = "button";
  yes.id = "confirm";
  yes.onclick = () => press(() => checkin.confirm(), "Yes, confirm");
  sheet.append(yes);
  return sheet;
}

function recordSheet(record) {
  const sheet = el("div", "sheet"), table = el("table");
  sheet.id = "record";
  sheet.append(el("h2", "", "Finished record"));
  for (const field of RECORD_FIELDS) {
    const value = record[field], row = el("tr"), cell = el("td");
    cell.append(el("span", value === null ? "empty" : "", value === null ? "(empty)" : String(value)));
    if (field in NAMES) {
      if (field === "pain" && value !== null) cell.append(el("span", "means", " out of 10"));
      else if (typeof value === "number") cell.append(el("span", "means", ` (${plain(field, value)})`));
      cell.append(wordsFor(field, value) ?? "");
    }
    row.append(el("th", "", field), cell);
    table.append(row);
  }
  sheet.append(table, el("p", "small", "This prototype doesn’t send the record to anyone."));
  return sheet;
}

// ---- sending ----

// Buttons wait their turn. The reply box never locks, so an emergency word always gets through.
function setPending(change) {
  pending += change;
  for (const button of document.querySelectorAll("#choices button, #skip, #review button")) button.disabled = pending > 0;
}

function problem(error) {
  if (shown?.state === "stopped") return;
  if (String(error.message).includes("404")) {
    bubble("bot", "This check-in has ended. Please start a new one.");
    $("form").hidden = true;
    $("again").hidden = false;
    return;
  }
  bubble("bot", shown.state === "ask"
    ? "That didn’t go through. Nothing was lost. Please try again, or skip this question."
    : "That didn’t go through. Nothing was lost. Please try again.");
  $("form").scrollIntoView({ block: "end" });
}

async function press(call, words) {
  if (tooSoon()) return;
  const line = words && bubble("you", words);
  setPending(1);
  try {
    show(await call());
  } catch (error) {
    if (line) line.remove();
    problem(error);
  }
  setPending(-1);
}

async function send(text) {
  const before = checkin.view, line = bubble("you", text), wait = bubble("wait", "Reading your answer…");
  if (before.state === "ask") $("form").scrollIntoView({ block: "end" });
  else line.scrollIntoView({ block: "center" });
  $("send").textContent = "Send";
  setPending(1);
  try {
    const view = await checkin.reply(text);
    wait.remove();
    if (view.state !== "stopped" && view.revision === before.revision) {
      line.remove();                                       // the server was still reading the last answer
      giveBack(text);
      $("label").textContent = "One moment, still reading your last answer. Then send this:";
    } else {
      remember(before, view, text);
      show(view);
    }
  } catch (error) {
    wait.remove();
    line.remove();
    giveBack(text);
    $("send").textContent = "Try again";
    problem(error);
  }
  setPending(-1);
}

function giveBack(text) {
  if (!$("reply").value) $("reply").value = text;          // never lose the patient's words
}

// Keep the patient's own reply beside each answer it changed.
function remember(before, view, text) {
  for (const field of Object.keys(NAMES)) {
    const old = before.draft[field], now = view.draft[field];
    const answered = field === before.topic && view.topic !== field;
    const added = field === "symptoms" && old && now !== old && now?.startsWith(old);
    if (added) said[field] = `${said[field]} ${text}`;     // one more symptom joins the first
    else if (answered || now !== old) said[field] = text;
  }
}

// ---- controls ----

$("form").onsubmit = (event) => {
  event.preventDefault();
  const text = $("reply").value.trim();
  if (!text) return;
  $("reply").value = "";
  send(text);
};

$("skip").onclick = () => press(async () => {
  const { topic } = shown, view = await checkin.skip();
  delete said[topic];                                      // only once the server has skipped it
  $("reply").value = "";
  return view;
}, "Skip");

$("start").onclick = async () => {
  $("start").disabled = true;
  $("startProblem").textContent = "";
  try {
    show(await checkin.start());
  } catch {
    $("startProblem").textContent = "The check-in could not start. Check that the server is running, then try again.";
  }
  $("start").disabled = false;
};

$("again").onclick = () => location.reload();
