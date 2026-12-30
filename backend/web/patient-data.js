// Member C. The Patient data section: confirmed check-ins, summarised and charted.
// It counts and averages. It never judges, compares or advises. Only this browser keeps the data.
const patientData = (() => {
  const KEY = "checkins", SHOWN = 14;                      // charts show the latest 14, the table shows all
  const BLUE = "#2a62b8", INK = "#17264d", SOFT = "#465680", GRID = "#d5e0ee";
  const MEASURES = [
    { field: "mood", low: 1, high: 5, ticks: [1, 2, 3, 4, 5], tick: (v) => MOODS[v], mark: "dots" },
    { field: "pain", low: 0, high: 10, ticks: [0, 5, 10], tick: String, mark: "line" },
    { field: "sleep_hours", low: 0, high: 12, ticks: [0, 4, 8, 12], tick: (v) => `${v} h`, mark: "bars" },
  ];
  let kept = read(), example = false, chosen = 0, openedFrom = null;

  // ---- keeping check-ins ----

  function read() {
    try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; }
  }
  function write() {
    try { localStorage.setItem(KEY, JSON.stringify(kept)); } catch { /* private window: kept until the page closes */ }
  }
  function add(view, words) {
    if (kept.some((one) => one.id === view.session_id)) return;
    const { confirmed, ...values } = view.record;
    kept = [...read().filter((one) => one.id !== view.session_id), { id: view.session_id, at: Date.now(), ...values, said: { ...words } }];
    write();
  }

  // Two weeks of an invented patient, so the charts can be seen without 14 check-ins. Never stored.
  function exampleCheckins() {
    const days = [                                         // the values, then the words behind them
      [3, 4, 7, null, "I'm okay.", "4", "7 hours"],
      [3, 5, 6.5, "Stiff knee this morning.", "Not too bad.", "It's a 5.", "Six and a half hours."],
      [2, 6, 5, "Knee is sore on the stairs.", "A bit low.", "6 today.", "5 hours"],
      [2, 7, 4.5, "A headache since yesterday.", "Low", "7", "Four and a half hours."],
      [3, 5, 6, null, "Okay", "5", "6 hours"],
      [null, 5, 7, null, null, "Still a 5.", "7 hours"],
      [4, 3, 8, null, "Good today.", "3", "8 hours, slept well."],
      [4, 3, 7.5, null, "Good", "3", "Seven and a half."],
      [3, 4, 6, "A bit dizzy after lunch.", "Okay", "Maybe a 4.", "6 hours"],
      [3, null, 6.5, null, "So-so.", null, "6 and a half hours"],
      [2, 6, 5.5, "Knee is sore again.", "Low", "6", "5 and a half hours"],
      [3, 4, 7, null, "I'm okay.", "4", "7 hours"],
      [4, 2, 8, null, "Pretty good.", "Only a 2.", "8 hours"],
      [4, 3, 7.5, null, "Good", "3", "7 and a half hours"],
    ];
    return days.map(([mood, pain, sleep_hours, symptoms, moodSaid, painSaid, sleepSaid], i) => {
      const at = new Date();
      at.setDate(at.getDate() - (days.length - 1 - i));
      return { id: `example-${i}`, at: at.getTime(), mood, pain, sleep_hours, symptoms, said: { mood: moodSaid, pain: painSaid, sleep_hours: sleepSaid } };
    });
  }

  // ---- working things out ----

  const day = (at, long) => new Date(at).toLocaleDateString("en-US", { month: "short", day: "numeric", ...(long && { weekday: "short" }) });
  const answers = (list, field) => list.map((one) => one[field]).filter((v) => v !== null);
  const mean = (values) => values.reduce((a, b) => a + b, 0) / values.length;
  const times = (n) => (n === 1 ? "once" : `${n} times`);

  function typical(field, values) {
    if (!values.length) return "No answers";
    if (field !== "mood" && values.length === 1) return plain(field, values[0], field === "sleep_hours");
    if (field === "pain") return `${+mean(values).toFixed(1)} average`;
    if (field === "sleep_hours") return `${plain(field, mean(values), true)} average`;
    const counts = {};                                     // moods are names, so count them. Don't average them
    for (const v of values) counts[v] = (counts[v] || 0) + 1;
    const most = Math.max(...Object.values(counts)), top = Object.keys(counts).filter((v) => counts[v] === most);
    return top.length > 2 ? "Mixed" : `${top.map((v) => MOODS[v]).join(" and ")}, ${times(most)}${top.length > 1 ? " each" : ""}`;
  }
  function range(field, values) {
    if (!values.length) return "";
    const show = (v) => (field === "pain" ? String(v) : plain(field, v, field === "sleep_hours"));
    const low = Math.min(...values), high = Math.max(...values);
    return low === high ? show(low) : `${show(low)} to ${show(high)}`;
  }

  // ---- drawing ----

  function table(heads, rows, cls) {
    const wrap = el("div", "scroll"), t = el("table", cls), head = el("tr");
    head.append(...heads.map((h) => { const th = el("th", "", h); th.scope = "col"; return th; }));
    t.append(head, ...rows.map((cells) => {
      const tr = el("tr");
      tr.append(...cells.map((c, i) => {
        const cell = el(i ? "td" : "th", "", typeof c === "string" ? c : undefined);
        if (!i) cell.scope = "row";
        else cell.dataset.head = heads[i];
        if (typeof c !== "string") cell.append(...c);
        return cell;
      }));
      return tr;
    }));
    wrap.append(t);
    return wrap;
  }

  function svg(tag, attrs, text) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function chart(list, measure, width) {
    const { field, low, high, ticks, tick, mark } = measure;
    const left = 88, right = 14, top = 14, height = mark === "dots" ? 170 : 150, foot = 30;
    const band = (width - left - right) / list.length;
    const x = (i) => left + band * (i + .5);
    const y = (v) => top + (height - top) * (1 - (v - low) / (high - low));
    const values = answers(list, field), picture = svg("svg", { width, height: height + foot, role: "img" });
    picture.setAttribute("aria-label", `${NAMES[field]} for ${list.length} check-ins. ${typical(field, values)}. The table below lists every value.`);

    for (const v of ticks) {
      picture.append(svg("line", { x1: left, x2: width - right, y1: y(v), y2: y(v), stroke: GRID }));
      picture.append(svg("text", { x: left - 10, y: y(v) + 5, "text-anchor": "end", class: "tick" }, tick(v)));
    }
    picture.append(svg("line", { x1: x(chosen), x2: x(chosen), y1: top - 8, y2: height, stroke: SOFT }));

    if (mark === "bars") {
      const w = Math.min(24, band - 4), base = y(0);
      list.forEach((one, i) => {
        const v = one[field];
        if (v === null) return;
        const t = y(Math.min(v, high)), r = Math.min(4, base - t), l = x(i) - w / 2;
        picture.append(svg("path", {
          d: v === 0 ? `M${l} ${base - 1}h${w}` : `M${l} ${base}V${t + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${base}Z`,
          fill: i === chosen ? INK : BLUE, ...(v === 0 && { stroke: i === chosen ? INK : BLUE, "stroke-width": 2 }),
        }));
      });
    }
    if (mark !== "dots" && values.length > 1) {
      const m = y(mean(values));
      picture.append(svg("line", { x1: left, x2: width - right, y1: m, y2: m, stroke: SOFT, "stroke-width": 1.5, "stroke-dasharray": "6 4" }));
    }
    if (mark === "line") {                                 // a skipped answer leaves a gap
      let d = "", pen = false;
      list.forEach((one, i) => {
        if (one[field] === null) { pen = false; return; }
        d += `${pen ? "L" : "M"}${x(i)} ${y(one[field])}`;
        pen = true;
      });
      picture.append(svg("path", { d, fill: "none", stroke: BLUE, "stroke-width": 2, "stroke-linejoin": "round" }));
    }
    if (mark !== "bars") list.forEach((one, i) => {
      if (one[field] === null) return;
      picture.append(svg("circle", { cx: x(i), cy: y(one[field]), r: i === chosen ? 7 : 5, fill: i === chosen ? INK : BLUE, stroke: "#fff", "stroke-width": 2 }));
    });

    const last = list.length - 1;
    for (const i of new Set([0, last])) {
      picture.append(svg("text", { x: last === 0 ? x(0) : i ? width - right : left, y: height + 22, "text-anchor": last === 0 ? "middle" : i ? "end" : "start", class: "tick" }, day(list[i].at)));
    }
    // The whole chart is the target: the nearest check-in is chosen.
    const pick = (event) => {
      const i = Math.floor((event.clientX - picture.getBoundingClientRect().left - left) / band);
      choose(Math.max(0, Math.min(last, i)));
    };
    picture.addEventListener("pointermove", (event) => event.pointerType === "mouse" && pick(event));
    picture.addEventListener("click", pick);
    return picture;
  }

  function choose(i) {
    if (i === chosen) return;
    chosen = i;
    drawCharts();
  }

  const current = () => (example ? exampleCheckins() : kept);

  function drawCharts() {
    const all = current(), list = all.slice(-SHOWN), one = list[chosen];
    $("dataDay").textContent = `${day(one.at, true)} (${chosen + 1} of ${list.length})`;
    $("earlier").disabled = chosen === 0;
    $("later").disabled = chosen === list.length - 1;
    for (const measure of MEASURES) {
      const box = $(`chart-${measure.field}`), values = answers(list, measure.field);
      box.querySelector("b").textContent = plain(measure.field, one[measure.field]);
      box.querySelector(".plot").replaceChildren(chart(list, measure, box.querySelector(".plot").clientWidth));
      box.querySelector(".key").hidden = measure.mark === "dots" || values.length < 2;
      box.querySelector(".key span").textContent = `Average of these check-ins: ${measure.field === "pain" ? +mean(values).toFixed(1) : plain(measure.field, mean(values))}`;
    }
  }

  function draw() {
    const all = current(), body = $("dataBody"), n = all.length;
    chosen = Math.min(n, SHOWN) - 1;
    $("exampleNote").hidden = !example;
    $("example").textContent = example ? "Hide the example" : "Show an example";
    $("clear").hidden = example || !n;
    $("clear").textContent = "Delete these check-ins";
    body.replaceChildren();
    if (!n) {
      body.append(el("p", "", "Nothing here yet. Finish and confirm a check-in and it will show up here."));
      return;
    }
    const first = day(all[0].at), final = day(all[n - 1].at);
    body.append(el("p", "", `${n} confirmed ${n === 1 ? "check-in" : "check-ins"}, ${first === final ? first : `${first} to ${final}`}.`));

    const summary = el("div", "sheet"), reported = all.filter((one) => one.symptoms !== null);
    summary.append(el("h2", "", "Summary"), table(["", "Typical", "Range", "Answered"], MEASURES.map(({ field }) => {
      const values = answers(all, field);
      return [NAMES[field], typical(field, values), range(field, values), `${values.length} of ${n}`];
    }), "summary"));
    body.append(summary);

    const charts = el("div", "sheet"), step = el("div", "step");
    charts.append(el("h2", "", "Over time"));
    if (n > SHOWN) charts.append(el("p", "small", `The latest ${SHOWN} check-ins.`));
    const mover = (id, text, by) => {
      const button = el("button", "change", text);
      button.type = "button";
      button.id = id;
      button.onclick = () => choose(chosen + by);
      return button;
    };
    const which = el("p");
    which.id = "dataDay";
    which.setAttribute("aria-live", "polite");
    step.append(mover("earlier", "Earlier", -1), which, mover("later", "Later", 1));
    charts.append(step);
    for (const { field } of MEASURES) {
      const box = el("div", "chart"), head = el("h3", "", NAMES[field]), key = el("p", "key");
      box.id = `chart-${field}`;
      head.append(el("b"));
      key.append(el("i"), el("span"));
      box.append(head, el("div", "plot"), key);
      charts.append(box);
    }
    body.append(charts);

    const symptoms = el("div", "sheet");
    symptoms.append(el("h2", "", "Symptoms"), el("p", "", `Reported in ${reported.length} of ${n} ${n === 1 ? "check-in" : "check-ins"}.`));
    if (reported.length) symptoms.append(table(["Date", "In the patient’s words"], [...reported].reverse().map((one) => [day(one.at), one.symptoms])));
    body.append(symptoms);

    const every = el("details", "sheet");
    every.append(el("summary", "", "Every check-in"), table(["Date", "Mood", "Pain", "Sleep", "Symptoms"], [...all].reverse().map((one) =>
      [day(one.at), ...Object.keys(NAMES).map((field) => {
        const value = one[field], words = one.said?.[field];
        const cell = [el("div", "", value === null ? (field === "symptoms" ? "None recorded" : "Not answered") : plain(field, value))];
        if (words && words !== value) cell.push(el("div", "said", `“${words}”`));
        return cell;
      })]), "every"));
    body.append(every);
    drawCharts();
  }

  // ---- opening and closing ----

  function open() {
    if (tooSoon()) return;
    holdTaps();
    openedFrom = $("welcome").hidden ? "checkin" : "welcome";
    kept = read().length ? read() : kept;
    for (const id of ["welcome", "checkin", "seeData", "again"]) $(id).hidden = true;
    $("data").hidden = false;
    draw();
    window.scrollTo(0, 0);
    $("dataTitle").focus({ preventScroll: true });
  }

  function close() {
    if (tooSoon()) return;
    holdTaps();
    example = false;
    $("data").hidden = true;
    $("seeData").hidden = false;
    $(openedFrom).hidden = false;
    $("again").hidden = openedFrom !== "checkin";
    window.scrollTo(0, openedFrom === "checkin" ? document.body.scrollHeight : 0);
  }

  $("seeData").onclick = open;
  $("closeData").onclick = close;
  $("example").onclick = () => { example = !example; draw(); };
  $("clear").onclick = () => {
    if (tooSoon()) return;
    holdTaps();
    if ($("clear").textContent === "Delete these check-ins") {
      $("clear").textContent = "Tap again to delete them all";
      return;
    }
    kept = [];
    write();
    draw();
  };
  let width = innerWidth;
  addEventListener("resize", () => {
    if (innerWidth === width) return;
    width = innerWidth;
    if (!$("data").hidden && current().length) drawCharts();
  });
  return { add };
})();
