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

/* Everything below works in UTC — the backend stores and returns UTC. */
const DAY_MS = 86400000;

const S = {
  masters: [],
  masterId: null,
  master: null,
  date: null,      // YYYY-MM-DD (UTC)
  weekStart: null, // Monday, YYYY-MM-DD (UTC)
  free: [],        // ISO start_at strings from the API
  all: [],         // {start, free, past} for every working-hour slot
  week: {},        // date -> {total, free, hasHours}
  selected: null,  // ISO start_at
  bookings: [],
};

const $ = (id) => document.getElementById(id);
const E = {
  masterSelect: $("master-select"),
  masterHint: $("master-hint"),
  reload: $("reload"),
  dayTitle: $("day-title"),
  daySub: $("day-sub"),
  prevWeek: $("prev-week"),
  nextWeek: $("next-week"),
  strip: $("strip"),
  grid: $("grid"),
  empty: $("empty"),
  form: $("form"),
  name: $("name"),
  contact: $("contact"),
  picked: $("picked"),
  submit: $("submit"),
  hint: $("hint"),
  bookings: $("bookings"),
  bookingsMeta: $("bookings-meta"),
  bookingsEmpty: $("bookings-empty"),
  toast: $("toast"),
};

let toastTimer = null;
let slotSeq = 0;

/* --------------------------- UTC date utilities -------------------------- */

const p2 = (n) => String(n).padStart(2, "0");

/** YYYY-MM-DD for a UTC date. */
function isoOf(d) {
  return `${d.getUTCFullYear()}-${p2(d.getUTCMonth() + 1)}-${p2(d.getUTCDate())}`;
}

/** Parse YYYY-MM-DD as 00:00 UTC. */
function dateOf(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

function addDays(iso, n) {
  return isoOf(new Date(dateOf(iso).getTime() + n * DAY_MS));
}

/** Monday of the ISO week containing `iso`. */
function mondayOf(iso) {
  const d = dateOf(iso);
  const shift = (d.getUTCDay() + 6) % 7;
  return addDays(iso, -shift);
}

/** Today in UTC — matches the backend's "now". */
function today() {
  return isoOf(new Date());
}

/** Extract YYYY-MM-DD from an ISO datetime as UTC. */
function datePart(isoDateTime) {
  return isoDateTime.slice(0, 10);
}

/** HH:MM in UTC from an ISO datetime string. */
function hhmm(isoDateTime) {
  const d = new Date(isoDateTime);
  return `${p2(d.getUTCHours())}:${p2(d.getUTCMinutes())}`;
}

function prettyDay(iso) {
  const d = dateOf(iso);
  return `${WD_L[(d.getUTCDay() + 6) % 7]}, ${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

/* --------------------------------- fetch --------------------------------- */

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
  return body;
}

function toast(text, kind = "") {
  E.toast.textContent = text;
  E.toast.className = "toast" + (kind ? ` ${kind}` : "");
  E.toast.hidden = false;
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (E.toast.hidden = true), 3000);
}

/* -------------------------------- masters -------------------------------- */

async function loadMasters() {
  const found = [];
  for (let id = 1; id <= 50; id++) {
    try {
      found.push(await api(`${API}/masters/${id}`));
    } catch (err) {
      if (err.status !== 404) throw err;
    }
  }
  S.masters = found;

  E.masterSelect.innerHTML = "";
  if (!found.length) {
    const o = document.createElement("option");
    o.textContent = "нет мастеров";
    o.value = "";
    E.masterSelect.append(o);
    E.masterSelect.disabled = true;
    E.masterHint.textContent = "";
    E.submit.disabled = true;
    return;
  }

  E.masterSelect.disabled = false;
  for (const m of found) {
    const o = document.createElement("option");
    o.value = String(m.id);
    o.textContent = m.name;
    E.masterSelect.append(o);
  }
  if (!found.some((m) => m.id === S.masterId)) S.masterId = found[0].id;
  E.masterSelect.value = String(S.masterId);

  await selectMaster(S.masterId);
}

async function selectMaster(id) {
  S.masterId = id;
  try {
    S.master = await api(`${API}/masters/${id}`);
  } catch (err) {
    toast(err.message, "err");
    return;
  }
  S.selected = null;
  renderMasterHint();
  await reloadAll();
  await loadWeek();
}

function renderMasterHint() {
  const m = S.master;
  if (!m) return;
  const hours = m.working_hours || [];
  if (!hours.length) {
    E.masterHint.textContent = "рабочие часы не заданы";
    return;
  }
  const days = [...new Set(hours.map((h) => WD_S[h.weekday]))].join(", ");
  const step = hours[0].slot_duration_minutes;
  E.masterHint.textContent = `${days} · слот ${step} мин · UTC`;
}

/* --------------------------- slot computation --------------------------- */

/** Every slot the master could offer on `iso`, ignoring bookings. */
function possibleSlots(iso) {
  const master = S.master;
  if (!master) return [];
  const weekday = (dateOf(iso).getUTCDay() + 6) % 7;
  const hours = (master.working_hours || []).filter((w) => w.weekday === weekday);
  if (!hours.length) return [];

  const out = [];
  for (const wh of hours) {
    const [sh, sm] = wh.start_time.split(":").map(Number);
    const [eh, em] = wh.end_time.split(":").map(Number);
    const step = wh.slot_duration_minutes;
    const dayMs = dateOf(iso).getTime();

    let minutes = sh * 60 + sm;
    const endMinutes = eh * 60 + em;
    while (minutes + step <= endMinutes) {
      const s = new Date(dayMs + minutes * 60000);
      out.push(s.toISOString().replace(".000Z", "Z"));
      minutes += step;
    }
  }
  out.sort();
  return out;
}

async function fetchFree(iso) {
  try {
    const list = await api(
      `${API}/masters/${S.masterId}/slots?date=${encodeURIComponent(iso)}`
    );
    return list.map((s) => s.start_at);
  } catch (err) {
    if (err.status === 404) return [];
    throw err;
  }
}

/** Availability summary for each day of the visible week. */
async function loadWeek() {
  const dates = Array.from({ length: 7 }, (_, i) => addDays(S.weekStart, i));
  const results = await Promise.all(
    dates.map((iso) => fetchFree(iso).catch(() => null))
  );
  const now = Date.now();
  dates.forEach((iso, i) => {
    const possible = possibleSlots(iso);
    const free = results[i] ? results[i].length : 0;
    S.week[iso] = {
      hasHours: possible.length > 0,
      total: possible.length,
      free,
      past: iso < today(),
      allPast: possible.every((s) => new Date(s).getTime() < now),
    };
  });
  renderStrip();
}

async function reloadAll() {
  if (!S.masterId || !S.date) return;
  const seq = ++slotSeq;
  const iso = S.date;

  let free;
  try {
    free = await fetchFree(iso);
  } catch (err) {
    toast(err.message, "err");
    free = [];
  }
  if (seq !== slotSeq) return; // superseded by a newer request

  S.free = free;
  const freeSet = new Set(free);
  const now = Date.now();
  S.all = possibleSlots(iso).map((start) => ({
    start,
    free: freeSet.has(start),
    past: new Date(start).getTime() < now,
  }));

  if (S.selected && !freeSet.has(S.selected)) S.selected = null;

  S.week[iso] = {
    hasHours: S.all.length > 0,
    total: S.all.length,
    free: free.length,
    past: iso < today(),
    allPast: S.all.every((s) => s.past),
  };

  renderDay();
  renderStrip();
  renderGrid();
  renderForm();
  await loadBookings();
}

/* ------------------------------- rendering ------------------------------- */

function renderDay() {
  const iso = S.date;
  const info = S.week[iso] || { total: 0, free: 0, hasHours: false };
  E.dayTitle.textContent = prettyDay(iso);

  const parts = [];
  if (info.hasHours) parts.push(`свободно ${info.free} из ${info.total}`);
  else parts.push("в этот день мастер не работает");
  if (iso === today()) parts.push("сегодня");
  else if (iso === addDays(today(), 1)) parts.push("завтра");
  E.daySub.textContent = parts.join(" · ");
}

function renderStrip() {
  E.strip.innerHTML = "";
  for (let i = 0; i < 7; i++) {
    const iso = addDays(S.weekStart, i);
    const d = dateOf(iso);
    const info = S.week[iso] || { total: 0, free: 0, hasHours: false };

    const b = document.createElement("button");
    b.type = "button";
    b.className = "day";
    if (iso === S.date) b.classList.add("on");
    if (info.past) {
      b.classList.add("past");
      b.disabled = true;
    }
    if (!info.hasHours || info.allPast) b.classList.add("off");

    const wd = document.createElement("span");
    wd.className = "wd";
    wd.textContent = WD_S[(d.getUTCDay() + 6) % 7];

    const dn = document.createElement("span");
    dn.className = "dn";
    dn.textContent = String(d.getUTCDate());

    const cnt = document.createElement("span");
    cnt.className = "cnt";
    cnt.textContent = info.hasHours ? (info.free ? String(info.free) : "—") : "";

    b.append(wd, dn, cnt);
    b.addEventListener("click", () => selectDay(iso));
    E.strip.append(b);
  }
}

function renderGrid() {
  E.grid.innerHTML = "";

  if (S.all.length === 0) {
    E.empty.hidden = false;
    E.empty.innerHTML =
      "В этот день мастер <b>не работает</b>. Выберите другой день недели.";
    return;
  }
  if (S.all.every((s) => !s.free)) {
    E.empty.hidden = false;
    E.empty.innerHTML = "Все слоты на этот день <b>заняты</b>.";
  } else {
    E.empty.hidden = true;
  }

  for (const slot of S.all) {
    const t = document.createElement("div");
    t.className = "gt";
    t.textContent = hhmm(slot.start);

    const b = document.createElement("button");
    b.type = "button";
    b.className = "slot";

    if (!slot.free) {
      b.classList.add("busy");
      b.disabled = true;
      b.textContent = "занято";
    } else if (slot.past) {
      b.classList.add("past");
      b.disabled = true;
      b.textContent = "прошло";
    } else {
      b.textContent = "свободно";
      if (slot.start === S.selected) b.classList.add("on");
      b.addEventListener("click", () => pickSlot(slot.start));
    }

    E.grid.append(t, b);
  }
}

function pickSlot(iso) {
  S.selected = iso;
  renderGrid();
  renderForm();
}

/* ------------------------------- bookings -------------------------------- */

async function loadBookings() {
  if (!S.masterId || !S.date) return;
  const iso = S.date;
  try {
    const list = await api(
      `${API}/bookings/masters/${S.masterId}/bookings?date=${encodeURIComponent(iso)}`
    );
    if (iso !== S.date) return;
    S.bookings = list;
    renderBookings();
  } catch (err) {
    if (err.status !== 404) toast(err.message, "err");
  }
}

function renderBookings() {
  E.bookings.innerHTML = "";
  const active = S.bookings.filter((b) => b.status === "active");
  E.bookingsMeta.textContent = active.length ? `активных: ${active.length}` : "";

  if (!S.bookings.length) {
    E.bookingsEmpty.hidden = false;
    return;
  }
  E.bookingsEmpty.hidden = true;

  const sorted = [...S.bookings].sort(
    (a, b) => new Date(a.start_at) - new Date(b.start_at)
  );

  for (const bk of sorted) {
    const li = document.createElement("li");
    li.className = "item" + (bk.status === "active" ? "" : " done");

    const info = document.createElement("div");
    const who = document.createElement("div");
    who.className = "who";
    who.textContent = bk.client_name;
    const meta = document.createElement("div");
    meta.className = "meta";
    const end = new Date(new Date(bk.start_at).getTime() + bk.duration_minutes * 60000);
    meta.textContent = `${hhmm(bk.start_at)}–${hhmm(end.toISOString().slice(0, 19) + "Z")} · ${bk.client_contact}`;
    info.append(who, meta);

    const side = document.createElement("div");
    side.className = "side";
    if (bk.status === "active") {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-danger";
      btn.textContent = "Отменить";
      btn.addEventListener("click", () => cancelBooking(bk.id));
      side.append(btn);
    } else {
      const tag = document.createElement("span");
      tag.className = "tag off";
      tag.textContent = "отменена";
      side.append(tag);
    }

    li.append(info, side);
    E.bookings.append(li);
  }
}

async function cancelBooking(id) {
  try {
    await api(`${API}/bookings/${id}`, { method: "DELETE" });
    toast("Запись отменена", "ok");
    await reloadAll();
    await loadWeek();
  } catch (err) {
    toast(err.message, "err");
  }
}

/* --------------------------------- form ---------------------------------- */

function renderForm() {
  const ready =
    Boolean(S.selected) &&
    E.name.value.trim().length > 0 &&
    E.contact.value.trim().length > 0;

  E.submit.disabled = !ready;

  if (!S.selected) {
    E.picked.textContent = "не выбрано";
    E.picked.classList.add("none");
    E.hint.textContent = "Выберите слот выше";
    return;
  }

  E.picked.classList.remove("none");
  E.picked.textContent = `${prettyDay(datePart(S.selected))}, ${hhmm(S.selected)} UTC`;
  E.hint.textContent = ready ? "Готово к отправке" : "Заполните имя и контакт";
}

async function submitBooking(ev) {
  ev.preventDefault();
  if (E.submit.disabled) return;

  const payload = {
    master_id: S.masterId,
    client_name: E.name.value.trim(),
    client_contact: E.contact.value.trim(),
    start_at: S.selected,
  };

  E.submit.disabled = true;
  try {
    const bk = await api(`${API}/bookings`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    toast(`Вы записаны на ${hhmm(bk.start_at)} UTC`, "ok");
    E.form.reset();
    S.selected = null;
    await reloadAll();
    await loadWeek();
  } catch (err) {
    if (err.status === 409) {
      toast("Этот слот уже занят — выберите другой", "err");
      S.selected = null;
      await reloadAll();
    } else {
      toast(err.message, "err");
    }
  } finally {
    renderForm();
  }
}

/* -------------------------------- events --------------------------------- */

async function selectDay(iso) {
  S.date = iso;
  S.weekStart = mondayOf(iso);
  S.selected = null;
  await reloadAll();
  await loadWeek();
}

E.masterSelect.addEventListener("change", async () => {
  const id = Number(E.masterSelect.value);
  if (id && id !== S.masterId) await selectMaster(id);
});

E.reload.addEventListener("click", async () => {
  try {
    await loadMasters();
  } catch (err) {
    toast(err.message, "err");
  }
});

E.prevWeek.addEventListener("click", async () => {
  S.weekStart = addDays(S.weekStart, -7);
  if (S.date < S.weekStart || S.date > addDays(S.weekStart, 6)) S.date = S.weekStart;
  await reloadAll();
  await loadWeek();
});

E.nextWeek.addEventListener("click", async () => {
  S.weekStart = addDays(S.weekStart, 7);
  if (S.date < S.weekStart || S.date > addDays(S.weekStart, 6)) S.date = S.weekStart;
  await reloadAll();
  await loadWeek();
});

E.name.addEventListener("input", renderForm);
E.contact.addEventListener("input", renderForm);
E.form.addEventListener("submit", submitBooking);

/* --------------------------------- init ---------------------------------- */

async function init() {
  // Default to tomorrow so the first screen has bookable slots.
  S.date = addDays(today(), 1);
  S.weekStart = mondayOf(S.date);
  await loadMasters();
  await reloadAll();
  await loadWeek();

  setInterval(() => {
    if (!S.selected) reloadAll();
    else loadBookings();
  }, 20000);
}

init().catch((err) => toast(err.message || "Не удалось загрузить данные", "err"));
