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

// A link with an unusable number still starts a check-in. The chat then asks for the number.
if (!/^[0-9]{4,8}$/.test(checkin.patient ?? "")) checkin.patient = null;

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;   // textContent, never innerHTML, so replies can't run code
  return node;
}

function bubble(who, text) {
  const p = el("p", who);
  // The question itself is set larger than the words around it.
  if (who.startsWith("bot")) p.append(...text.split(/(?<=[.?]) /).flatMap((part) => [el("span", part.endsWith("?") ? "question" : "", part), " "]));
  else p.textContent = text;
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

// "None" only when the patient clearly said so. "I'm not sure" is not the same as no symptoms.
const saidNone = (field) => field === "symptoms" && /^\W*(no|none|nope|nothing|no( other| new)? symptoms)\W*$/i.test(said[field] ?? "");

// Values in plain words. null means no answer, and 0 is a real answer.
function plain(field, value, short) {
  if (value === null) return saidNone(field) ? "None" : short ? "" : "Not answered";
  if (field === "mood") return MOODS[value];
  if (field === "pain") return short ? `${value}/10` : `${value} out of 10`;
  if (field === "sleep_hours") {
    const all = Math.round(value * 60), h = Math.floor(all / 60), m = all % 60;
    if (short) return `${h}\u00a0h${m ? ` ${m}\u00a0min` : ""}`;
    return `${h} ${h === 1 ? "hour" : "hours"}${m ? ` ${m} minutes` : ""}`;
  }
  return value;
}

// The server's checked quote comes first. A symptom's value already is the patient's words.
function useEvidence(view) {
  for (const [field, quote] of Object.entries(view.evidence ?? {})) {
    if (field !== "symptoms" || !view.draft.symptoms?.includes(quote)) said[field] = quote;
  }
}

// Medical questions the patient asked. The app never answers them.
function questionList() {
  if (!shown.questions?.length) return "";
  const box = el("div", "ask"), list = el("ul");
  list.append(...shown.questions.map((question) => el("li", "", question)));
  const title = el("h3", "", "To ask your care team");
  title.prepend(drawing("icon-ask", "icon"));
  box.append(title, list);
  return box;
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
  if (topic === "pain") return [...Array(11).keys()].map((n) => [`${n}`, `${n}`]);
  if (topic === "sleep_hours") return Array.from({ length: 12 }, (_, i) => i + 1).map((h) =>
    half ? [`${h}½`, `${h}.5 hours`] : [`${h}`, h === 1 ? "1 hour" : `${h} hours`]);
  const again = shown.previous?.symptoms && shown.message.includes("still bothering you");
  return [...(again ? [["Yes, still", "Yes, still"]] : []), ["No symptoms", "No symptoms"]];
}

// A drawing from index.html
function drawing(id, cls) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", "svg"), use = document.createElementNS("http://www.w3.org/2000/svg", "use");
  node.setAttribute("class", cls);
  node.setAttribute("aria-hidden", "true");
  use.setAttribute("href", `#${id}`);
  node.append(use);
  return node;
}

function choice(label, words, now = false) {
  const button = el("button", "choice", label);
  const mood = Object.values(MOODS).indexOf(label) + 1;
  if (/^\d+$/.test(words)) button.style.setProperty("--heat", `${words * 7}%`);   // the pain scale deepens as it rises
  if (mood) button.prepend(drawing(`sky-icon-${mood}`, "icon sky"));
  button.type = "button";
  button.disabled = pending > 0;
  if (!label.includes(" ")) button.setAttribute("aria-label", words);
  if (now) button.setAttribute("aria-pressed", "true");     // after Back, the earlier answer is marked
  button.onclick = () => {
    if (tooSoon()) return;
    $("reply").value = "";                                 // drop words left from a failed try
    button.classList.add("picked");                        // show at once which one was tapped
    send(words);
  };
  return button;
}

function showChoices(topic, half = false) {
  const value = topic && topic !== "symptoms" ? shown.draft[topic] : null;
  const isNow = (words) => value !== null && (topic === "mood" ? MOODS[value] === words : parseFloat(words) === value);
  const box = $("choices");
  box.hidden = !topic;
  box.className = topic || "";
  box.replaceChildren();
  if (!topic) return;
  box.append(...choicesFor(topic, half).map(([label, words]) => choice(label, words, isNow(words))));
  if (topic === "pain") {                                  // explain the scale once: skip 0 if the chat already did
    const told = /none at all|no pain/i.test(shown.message);
    box.append(el("p", "small", told ? "10 is the worst pain." : "0 is no pain. 10 is the worst pain."));
  }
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
    box.append(choice("No sleep", "0 hours", isNow("0 hours")), toggle);
  }
}

// A shaky hand can tap twice. The second tap must not land on whatever just appeared.
function holdTaps() { readyAt = performance.now() + 600; }
function tooSoon() { return performance.now() < readyAt; }

// ---- showing a view ----

function show(view) {
  if (shown && shown.state === "stopped") return;          // nothing follows a stop
  shown = view;
  useEvidence(view);
  holdTaps();
  const { state } = view, stopped = state === "stopped", over = stopped || state === "done";
  document.body.classList.toggle("is-stopped", stopped);
  if (state === "done") patientData.add(view, said);       // a stopped check-in is never kept
  $("welcome").hidden = true;
  $("data").hidden = true;
  $("seeData").hidden = state !== "done";
  $("checkin").hidden = stopped;
  $("stopped").hidden = !stopped;
  $("slots").hidden = stopped;                              // on a phone the people show only while questions are asked
  document.body.dataset.screen = state;
  $("form").hidden = over;
  $("again").hidden = state !== "done";                    // a stop shows only its message. Reload to start again.
  if (stopped) return showStop(view.message);

  const line = say(view.message);
  $("send").textContent = "Send";                          // not "Try again" once something has worked
  if (over) $("chat").replaceChildren(line);               // the record below already holds the patient's words
  $("skip").hidden = state !== "ask";
  $("label").textContent = state === "review" ? "Say yes, or tell me what to change" : "Or tell me in your own words";
  showChoices(state === "ask" ? view.topic : null, view.topic === "sleep_hours" && view.draft.sleep_hours % 1 === .5);
  const at = Object.keys(NAMES).indexOf(view.topic);
  $("step").textContent = state === "ask" ? `Question ${at + 1} of 4` : state === "review" ? "Check your answers" : "All done";
  $("back").hidden = state !== "ask" || at < 1;
  showSlots(view);
  showReview(view);
  if (!over && matchMedia("(pointer: fine)").matches) $("reply").focus({ preventScroll: true });
  // Show the whole form if it fits. On a small screen, keep the question in sight instead.
  const top = line.getBoundingClientRect().top - $("top").offsetHeight - 12;
  const bottom = $("form").getBoundingClientRect().bottom + 12 - innerHeight;
  window.scrollBy(0, state === "ask" ? Math.min(top, bottom) : top);
  clearEdge(line);
}

// Never leave an earlier message half hidden under the steps: move just past it.
function clearEdge(line) {
  const edge = $("top").getBoundingClientRect().bottom;
  for (const p of $("chat").children) {
    const box = p.getBoundingClientRect();
    if (p !== line && box.top < edge + 4 && box.bottom > edge) window.scrollBy(0, box.bottom - edge + 4);
  }
}

// The server decides when to stop, in safety.py. This is the same check, used only when a reply
// can't reach it: a patient with an emergency must see 911, not "try again".
function urgent(text) {
  const clean = text.toLowerCase().replace(/['’‘`´]/g, "").replace(/[^a-z0-9]+/g, " ");
  return ["chest pain", "cant breath", "cannot breath", "can not breath", "fainted"].some((phrase) => clean.includes(phrase));
}
function stopHere() { show({ state: "stopped", message: "Please call 911 now. This check-in has stopped." }); }

function showStop(message) {
  $("chat").replaceChildren();
  $("review").replaceChildren();
  $("reply").value = "";
  $("stopText").replaceChildren(...message.split(/(?<=\.) /).map((part) => el("span", "", part)));
  window.scrollTo(0, 0);
}

const latest = {};            // the value last shown for each step, so a new one can stand out
const asked = new Set();      // questions already asked, so a skipped one is shown as skipped

// The four steps. Any question already asked can be opened again from here.
function showSlots(view) {
  if (view.topic) asked.add(view.topic);
  $("slots").replaceChildren(...Object.keys(NAMES).map((field) => {
    const value = view.draft[field], now = field === view.topic, past = asked.has(field) && !now;
    const status = value !== null ? "filled" : past ? "passed" : "";
    const li = el("li", `${field} ${now ? "now" : ""} ${status}`);
    li.append(drawing(value !== null && !now ? "icon-check" : status === "passed" ? "icon-dash" : `icon-${field}`, "icon"));
    li.append(el("span", "", NAMES[field]));
    li.append(el("b", "", now && value === null ? "" : plain(field, value, true) || (past ? (said[field] ? "No answer" : "Skipped") : "")));
    if (now) li.setAttribute("aria-current", "step");
    if (past && view.state !== "done") {
      const open = el("button");
      open.type = "button";
      open.disabled = pending > 0;
      open.setAttribute("aria-label", `Change ${NAMES[field].toLowerCase()}`);
      open.onclick = () => press(() => checkin.edit(field));
      li.append(open);
    }
    if (value !== null && latest[field] !== value) li.classList.add("fresh");
    latest[field] = value;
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
  sheet.append(el("h2", "", "Here’s what I heard"));
  for (const field of Object.keys(NAMES)) {
    const line = el("div", `line ${field}`), left = el("div");
    line.append(drawing(`icon-${field}`, "icon"));
    left.append(el("div", "name", NAMES[field]), el("div", "value", plain(field, draft[field])));
    left.append(wordsFor(field, draft[field]) ?? "");
    const change = el("button", "change", "Change");
    change.type = "button";
    change.setAttribute("aria-label", `Change ${NAMES[field].toLowerCase()}`);
    change.onclick = () => press(() => checkin.edit(field));
    line.append(left, change);
    sheet.append(line);
  }
  sheet.append(questionList());
  const yes = el("button", "primary", "Yes, that’s right");
  yes.type = "button";
  yes.id = "confirm";
  yes.onclick = () => press(() => checkin.confirm(), "Yes, that’s right");
  sheet.append(yes);
  return sheet;
}

function recordSheet(record) {
  const sheet = el("div", "sheet"), table = el("table");
  sheet.id = "record";
  const done = el("div", "done");
  const title = el("div");
  title.append(el("h2", "", "Check-in complete"), el("p", "small",
    new Date().toLocaleDateString("en-US", { month: "long", day: "numeric", year: "numeric" })));
  done.append(drawing("icon-check", "icon"), title);
  sheet.append(done);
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
  sheet.append(table, questionList(), el("p", "small", "This prototype doesn’t send the record to a care team."
    + (shown.patient ? ` It keeps it under patient number ${shown.patient} to follow up next time.` : "")));
  return sheet;
}

// ---- sending ----

// Buttons wait their turn. The reply box never locks, so an emergency word always gets through.
function setPending(change) {
  pending += change;
  for (const button of document.querySelectorAll("#choices button, #back, #skip, #slots button, #review button")) button.disabled = pending > 0;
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
    ? "Sorry, that didn’t go through. Your words are safe. Please try again, or skip this one."
    : "Sorry, that didn’t go through. Your answers are safe. Please try again.");
  $("form").scrollIntoView({ block: "end" });
  clearEdge($("chat").lastChild);
}

async function press(call, words) {
  if (tooSoon()) return;
  const line = words && bubble("you", words);
  setPending(1);
  try {
    show(await call());
    $("reply").value = "";                                 // half-typed words belong to the last question
  } catch (error) {
    if (line) line.remove();
    problem(error);
  }
  setPending(-1);
}

async function send(text) {
  const before = checkin.view, line = bubble("you", text), wait = bubble("wait", "One moment, I’m reading that");
  wait.append(el("i"), el("i"), el("i"));                  // three moving dots
  if (before.state === "ask") $("form").scrollIntoView({ block: "end" });
  else line.scrollIntoView({ block: "center" });
  $("send").textContent = "Send";
  setPending(1);
  if (urgent(text)) setTimeout(stopHere, 3000);            // a slow connection can't hold up a stop
  try {
    const view = await checkin.reply(text);
    wait.remove();
    if (view.state !== "stopped" && view.revision === before.revision) {
      line.remove();                                       // the server was still reading the last answer
      giveBack(text);
      $("label").textContent = "One moment, I’m still reading your last answer. Then send this:";
    } else {
      remember(before, view, text);
      show(view);
    }
  } catch (error) {
    if (urgent(text)) stopHere();                          // problem() then adds nothing
    wait.remove();
    line.remove();
    giveBack(text);
    $("send").textContent = "Try again";
    for (const button of document.querySelectorAll(".picked")) button.classList.remove("picked");
    problem(error);
  }
  setPending(-1);
}

function giveBack(text) {
  if (!$("reply").value && shown.state !== "stopped") $("reply").value = text;   // never lose the patient's words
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
  if (text.length > 1000) {                                // the most the server reads at once
    if (urgent(text)) return stopHere();
    if (!$("chat").lastChild.classList.contains("long")) bubble("bot long", "That’s a lot to read at once. Please make it shorter, then send it again.");
    return $("form").scrollIntoView({ block: "end" });
  }
  $("reply").value = "";
  send(text);
};

$("back").onclick = () => {
  const fields = Object.keys(NAMES);
  press(() => checkin.edit(fields[fields.indexOf(shown.topic) - 1]));
};

$("skip").onclick = () => press(async () => {
  const { topic } = shown, view = await checkin.skip();
  delete said[topic];                                      // only once the server has skipped it
  return view;
}, "Skip");

$("start").onclick = async () => {
  $("start").disabled = true;
  $("start").textContent = "Starting…";
  $("startProblem").textContent = "";
  try {
    show(await checkin.start());
  } catch {
    $("startProblem").textContent = "Sorry, the check-in couldn’t start. Check that the server is running, then try again.";
  }
  $("start").disabled = false;
  $("start").textContent = "Begin";
};

$("again").onclick = () => location.reload();
