// Member C. The patient's screens. The server decides everything: this file shows
// the view it sends. checkin-api.js makes the calls. See docs/part-c-guide.md.
const $ = (id) => document.getElementById(id);

const NAMES = { mood: "Mood", pain: "Pain", sleep_hours: "Sleep", symptoms: "Symptoms" };
const MOODS = { 1: "Very low", 2: "Low", 3: "Okay", 4: "Good", 5: "Very good" };
const REFER = "Please ask your care team about that.";
const RECORD_FIELDS = ["mood", "pain", "sleep_hours", "symptoms", "confirmed"];

let said = {};        // the reply that set each answer, so the patient can check it
let shown = null;     // the last view on screen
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

// ---- showing a view ----

function show(view) {
  if (shown && shown.state === "stopped") return;          // nothing follows a stop
  shown = view;
  const { state } = view, stopped = state === "stopped", over = stopped || state === "done";
  document.body.classList.toggle("is-stopped", stopped);
  $("welcome").hidden = true;
  $("checkin").hidden = stopped;
  $("stopped").hidden = !stopped;
  $("slots").hidden = state !== "ask";
  $("form").hidden = over;
  $("again").hidden = state !== "done";                    // a stop shows only its message. Reload to start again.
  if (stopped) return showStop(view.message);

  const line = say(view.message);
  $("skip").hidden = state !== "ask";
  $("label").textContent = state === "review" ? "Say yes, or what to change" : "Your answer";
  showSlots(view);
  showReview(view);
  if (!over && matchMedia("(pointer: fine)").matches) $("reply").focus({ preventScroll: true });
  if (state === "ask") $("form").scrollIntoView({ block: "end" });
  else window.scrollTo(0, line.getBoundingClientRect().top + scrollY - $("top").offsetHeight - 12);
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
    if (said[field] && said[field] !== draft[field]) left.append(el("div", "said", `You said: “${said[field]}”`));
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
    const value = record[field], row = el("tr");
    row.append(el("th", "", field), el("td", value === null ? "empty" : "", value === null ? "(empty)" : String(value)));
    table.append(row);
  }
  sheet.append(table, el("p", "small", "This prototype doesn’t send the record to anyone."));
  return sheet;
}

// ---- sending ----

// Buttons wait their turn. The reply box never locks, so an emergency word always gets through.
function setPending(change) {
  pending += change;
  for (const button of document.querySelectorAll("#skip, #review button")) button.disabled = pending > 0;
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
    const answered = field === before.topic && view.topic !== field;
    if (answered || view.draft[field] !== before.draft[field]) said[field] = text;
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

$("skip").onclick = () => {
  delete said[shown.topic];
  press(() => checkin.skip(), "Skip");
};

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
