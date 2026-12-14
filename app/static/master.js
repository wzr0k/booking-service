"use strict";

const API = "/api/v1";
const WD_S = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"];
const WD_L = [
  "понедельник", "вторник", "среда", "четверг",
  "пятница", "суббота", "воскресенье",
];
const MONTHS = [
  "января", "февраля", "марта", "апреля", "мая", "июня",
  "июля", "августа", "сентября", "октября", "ноября", "декабря",
];
const DAY_MS = 86400000;

const S = {
  masters: [],
  masterId: null,
  master: null,
  mode: "day",       // "day" | "week"
  anchor: null,      // YYYY-MM-DD, a day inside the shown range
  bookings: [],
  editing: null,     // booking id being rescheduled
  freeForEdit: [],   // free slots of the edit day
  editDay: null,
};

const $ = (id) => document.getElementById(id);
const E = {
  masterSelect: $("master-select"),
  masterHint: $("master-hint"),
  modeDay: $("mode-day"),
  modeWeek: $("mode-week"),
  rangeTitle: $("range-title"),
  rangeSub: $("range-sub"),
  prev: $("prev"),
  next: $("next"),
  today: $("today"),
  schedule: $("schedule"),
  empty: $("empty"),
  hoursList: $("hours-list"),
  hoursEmpty: $("hours-empty"),
  hoursMeta: $("hours-meta"),
  hoursForm: $("hours-form"),
  hWeekday: $("h-weekday"),
  hStart: $("h-start"),
  hEnd: $("h-end"),
  hDuration: $("h-duration"),
  hAdd: $("h-add"),
  toast: $("toast"),
};

let toastTimer = null;

/* --------------------------- UTC date utilities -------------------------- */

const p2 = (n) => String(n).padStart(2, "0");

function isoOf(d) {
  return `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}`;
}

function dateOf(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

function addDays(iso, n) {
  return isoOf(new Date(dateOf(iso).getTime() + n * DAY_MS));
}

function mondayOf(iso) {
  const d = dateOf(iso);
  return addDays(iso, -((d.getUTCDay() + 6) % 7));
}

function today() {
  return isoOf(new Date());
}

function hhmm(iso) {
  const d = new Date(iso);
  return `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`;
}

function prettyDay(iso) {
  const d = dateOf(iso);
  return `${WD_L[(d.getUTCDay() + 6) % 7]}, ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

function shortDay(iso) {
  const d = dateOf(iso);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()].slice(0, 3)}`;
}

/* --------------------------------- api ----------------------------------- */

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body
        ? typeof body.detail === "string"
          ? body.detail
          : JSON.stringify(body.detail)
        : `Ошибка ${res.status}`;
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  if (res.status === 204) return null;
  return body;
}

function toast(text, kind = "") {
  E.toast.textContent = text;
  E.toast.className = "toast" + (kind ? ` ${kind}` : "");
  E.toast.hidden = false;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (E.toast.hidden = true), 3000);
}

/* --------------------------------- masters ------------------------------- */

async function loadMasters() {
  let list;
  try {
    list = await api(`${API}/masters`);
  } catch (err) {
    toast(err.message, "err");
    return;
  }
  S.masters = list;

  E.masterSelect.innerHTML = "";
  if (!list.length) {
    const o = document.createElement("option");
    o.textContent = "нет мастеров";
    E.masterSelect.append(o);
    E.masterSelect.disabled = true;
    return;
  }
  for (const m of list) {
    const o = document.createElement("option");
    o.value = String(m.id);
    o.textContent = m.name;
    E.masterSelect.append(o);
  }

  const ids = new Set(list.map((m) => m.id));
  if (!ids.has(S.masterId)) S.masterId = list[0].id;
  E.masterSelect.value = String(S.masterId);
  await selectMaster(S.masterId);
}

async function selectMaster(id) {
  S.masterId = id;
  S.editing = null;
  try {
    S.master = await api(`${API}/masters/${id}`);
  } catch (err) {
    toast(err.message, "err");
    return;
  }
  renderMasterHint();
  renderHours();
  await loadSchedule();
}

function renderMasterHint() {
  const m = S.master;
  if (!m) return;
  const hours = m.working_hours || [];
  E.masterHint.textContent = hours.length
    ? `${hours.length} дн. в неделе · UTC`
    : "часы не заданы";
}

/* -------------------------------- schedule ------------------------------ */

function range() {
  if (S.mode === "day") {
    return { from: S.anchor, to: addDays(S.anchor, 1), days: [S.anchor] };
  }
  const from = mondayOf(S.anchor);
  const days = Array.from({ length: 7 }, (_, i) => addDays(from, i));
  return { from, to: addDays(from, 7), days };
}

async function loadSchedule() {
  if (!S.masterId || !S.anchor) return;
  const r = range();
  E.rangeTitle.textContent =
    S.mode === "day" ? prettyDay(S.anchor) : `Неделя ${shortDay(r.days[0])} – ${shortDay(r.days[6])}`;

  const sub = [];
  if (S.mode === "day") {
    const has = (S.master?.working_hours || []).some(
      (h) => h.weekday === (dateOf(S.anchor).getUTCDay() + 6) % 7
    );
    sub.push(has ? "рабочий день" : "мастер не работает");
    if (S.anchor === today()) sub.push("сегодня");
  }
  E.rangeSub.textContent = sub.join(" · ");

  try {
    S.bookings = await api(
      `${API}/bookings/masters/${S.masterId}/bookings/range?date_from=${r.from}&date_to=${r.to}`
    );
  } catch (err) {
    toast(err.message, "err");
    S.bookings = [];
  }
  renderSchedule(r.days);
}

function renderSchedule(days) {
  E.schedule.innerHTML = "";
  const byDay = new Map(days.map((d) => [d, []]));
  for (const b of S.bookings) {
    const d = b.start_at.slice(0, 10);
    if (byDay.has(d)) byDay.get(d).push(b);
  }

  let total = 0;
  for (const d of days) {
    const list = byDay.get(d);
    if (!list.length) continue;
    total += list.length;

    const block = document.createElement("div");
    block.className = "dayblock";

    const h = document.createElement("h3");
    h.textContent = prettyDay(d);
    if (d === today()) {
      const p = document.createElement("span");
      p.className = "pill";
      p.textContent = "сегодня";
      h.append(p);
    }
    block.append(h);

    const ul = document.createElement("ul");
    ul.className = "list";
    for (const b of list) ul.append(bookingRow(b));
    block.append(ul);
    E.schedule.append(block);
  }

  E.empty.hidden = total > 0;
  if (!total) E.empty.textContent = "На этот период записей нет.";
}

function bookingRow(b) {
  const li = document.createElement("li");
  li.className = "item";
  const editing = S.editing === b.id;

  const info = document.createElement("div");
  const who = document.createElement("div");
  who.className = "who";
  who.textContent = hhmm(b.start_at);
  const sub = document.createElement("span");
  sub.className = "when-sub";
  const end = new Date(new Date(b.start_at).getTime() + b.duration_minutes * 60000);
  sub.textContent = ` – ${hhmm(end.toISOString().slice(0, 19) + "Z")} · ${b.duration_minutes} мин`;
  who.append(sub);

  const meta = document.createElement("div");
  meta.className = "meta";
  meta.textContent = `${b.client_name} · ${b.client_contact}`;
  info.append(who, meta);

  const side = document.createElement("div");
  side.className = "side";

  if (!editing) {
    const moveBtn = document.createElement("button");
    moveBtn.type = "button";
    moveBtn.className = "btn";
    moveBtn.textContent = "Перенести";
    moveBtn.addEventListener("click", () => startEdit(b.id));

    const cancelBtn = document.createElement("button");
    cancelBtn.type = "button";
    cancelBtn.className = "btn btn-danger";
    cancelBtn.textContent = "Отменить";
    cancelBtn.addEventListener("click", () => cancelBooking(b.id));

    side.append(moveBtn, cancelBtn);
  } else {
    li.classList.add("edit");

    const daySel = document.createElement("select");
    daySel.className = "time-input";
    daySel.style.width = "130px";
    for (let i = 0; i < 7; i++) {
      const d = addDays(S.editDay, i);
      const o = document.createElement("option");
      o.value = d;
      o.textContent = shortDay(d);
      if (d === S.editDay) o.selected = true;
      daySel.append(o);
    }
    daySel.addEventListener("change", async () => {
      S.editDay = daySel.value;
      await loadEditSlots();
      renderSchedule(range().days);
    });

    const slotSel = document.createElement("select");
    slotSel.className = "time-input";
    slotSel.style.width = "120px";
    addOptions(slotSel, S.editDay, S.freeForEdit, b.start_at);

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "btn btn-accent";
    saveBtn.textContent = "Сохранить";
    saveBtn.addEventListener("click", () => saveEdit(b.id, slotSel.value));

    const abortBtn = document.createElement("button");
    abortBtn.type = "button";
    abortBtn.className = "btn";
    abortBtn.textContent = "Отмена";
    abortBtn.addEventListener("click", () => {
      S.editing = null;
      renderSchedule(range().days);
    });

    side.append(daySel, slotSel, saveBtn, abortBtn);
  }

  li.append(info, side);
  return li;
}

async function saveEdit(id, startAt) {
  if (!startAt) {
    toast("Выберите новый слот", "err");
    return;
  }
  try {
    const moved = await api(`${API}/bookings/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ start_at: startAt }),
    });
    toast(`Перенесено на ${hhmm(moved.start_at)} UTC`, "ok");
    S.editing = null;
    await loadSchedule();
  } catch (err) {
    if (err.status === 409) {
      toast("Этот слот уже занят — выберите другой", "err");
      await loadEditSlots();
    } else {
      toast(err.message, "err");
    }
  }
}

async function cancelBooking(id) {
  try {
    await api(`${API}/bookings/${id}`, { method: "DELETE" });
    toast("Запись отменена", "ok");
    await loadSchedule();
  } catch (err) {
    toast(err.message, "err");
  }
}

/* ---------------------------------- edit --------------------------------- */

async function startEdit(id) {
  S.editing = id;
  const b = S.bookings.find((x) => x.id === id);
  if (!b) return;
  S.editDay = b.start_at.slice(0, 10);
  await loadEditSlots();
  renderSchedule(range().days);
}

async function loadEditSlots() {
  const day = S.editDay;
  try {
    const list = await api(
      `${API}/masters/${S.masterId}/slots?date=${encodeURIComponent(day)}`
    );
    S.freeForEdit = list.map((s) => s.start_at);
  } catch {
    S.freeForEdit = [];
  }
  renderEditRow();
}

function addOptions(sel, origin, free, current) {
  const opt = document.createElement("option");
  opt.value = "";
  opt.textContent = free.length ? `выберите слот (${shortDay(origin)})` : "свободных слотов нет";
  sel.append(opt);
  for (const s of free) {
    if (s === current) continue; // booking's own current start is not free for itself
    const o = document.createElement("option");
    o.value = s;
    o.textContent = hhmm(s);
    sel.append(o);
  }
}

/* ------------------------------- hours UI -------------------------------- */

function renderHours() {
  const hours = (S.master?.working_hours || [])
    .slice()
    .sort((a, b) => a.weekday - b.weekday || a.start_time.localeCompare(b.start_time));

  E.hoursList.innerHTML = "";
  E.hoursEmpty.hidden = hours.length > 0;
  E.hoursMeta.textContent = hours.length ? `${hours.length} записей` : "";

  for (const h of hours) {
    const li = document.createElement("li");
    li.className = "item hour";

    const who = document.createElement("div");
    who.className = "who";
    who.textContent = `${WD_S[h.weekday]} · ${h.start_time.slice(0, 5)}–${h.end_time.slice(0, 5)}`;
    const sub = document.createElement("span");
    sub.className = "when-sub";
    sub.textContent = ` · слот ${h.slot_duration_minutes} мин`;
    who.append(sub);

    const side = document.createElement("div");
    side.className = "side";
    const del = document.createElement("button");
    del.type = "button";
    del.className = "btn btn-danger";
    del.textContent = "Удалить";
    del.addEventListener("click", () => deleteHours(h.id));
    side.append(del);

    li.append(who, side);
    E.hoursList.append(li);
  }
}

async function deleteHours(id) {
  try {
    await api(`${API}/masters/${S.masterId}/hours/${id}`, { method: "DELETE" });
    toast("Часы удалены", "ok");
    S.master = await api(`${API}/masters/${S.masterId}`);
    renderHours();
    renderMasterHint();
    await loadSchedule();
  } catch (err) {
    toast(err.message, "err");
  }
}

async function addHours(ev) {
  ev.preventDefault();
  const weekday = Number(E.hWeekday.value);
  const start = E.hStart.value;
  const end = E.hEnd.value;
  const duration = Number(E.hDuration.value);

  if (!start || !end) {
    toast("Укажите начало и конец", "err");
    return;
  }
  if (start >= end) {
    toast("Начало должно быть раньше конца", "err");
    return;
  }
  if (!Number.isFinite(duration) || duration < 5) {
    toast("Некорректная длительность слота", "err");
    return;
  }

  try {
    await api(`${API}/masters/${S.masterId}/hours`, {
      method: "POST",
      body: JSON.stringify([
        {
          weekday,
          start_time: start + ":00",
          end_time: end + ":00",
          slot_duration_minutes: duration,
        },
      ]),
    });
    toast("Часы добавлены", "ok");
    S.master = await api(`${API}/masters/${S.masterId}`);
    renderHours();
    renderMasterHint();
    await loadSchedule();
  } catch (err) {
    toast(err.message, "err");
  }
}

/* --------------------------------- events -------------------------------- */

E.masterSelect.addEventListener("change", async () => {
  const id = Number(E.masterSelect.value);
  if (id && id !== S.masterId) await selectMaster(id);
});

function setMode(mode) {
  S.mode = mode;
  E.modeDay.classList.toggle("on", mode === "day");
  E.modeWeek.classList.toggle("on", mode === "week");
  E.anchor = today();
  S.editing = null;
  loadSchedule();
}

E.modeDay.addEventListener("click", () => setMode("day"));
E.modeWeek.addEventListener("click", () => setMode("week"));

E.prev.addEventListener("click", () => {
  S.anchor = addDays(S.anchor, S.mode === "day" ? -1 : -7);
  S.editing = null;
  loadSchedule();
});

E.next.addEventListener("click", () => {
  S.anchor = addDays(S.anchor, S.mode === "day" ? 1 : 7);
  S.editing = null;
  loadSchedule();
});

E.today.addEventListener("click", () => {
  S.anchor = today();
  S.editing = null;
  loadSchedule();
});

E.hoursForm.addEventListener("submit", addHours);

/* ---------------------------------- init --------------------------------- */

function initWeekdays() {
  E.hWeekday.innerHTML = "";
  for (let i = 0; i < 7; i++) {
    const o = document.createElement("option");
    o.value = String(i);
    o.textContent = WD_S[i];
    E.hWeekday.append(o);
  }
}

async function init() {
  S.anchor = today();
  initWeekdays();
  await loadMasters();
}

init().catch((err) => toast(err.message || "Не удалось загрузить данные", "err"));
