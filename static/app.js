"use strict";

const DAYS = [["sun", "א׳"], ["mon", "ב׳"], ["tue", "ג׳"], ["wed", "ד׳"], ["thu", "ה׳"], ["fri", "ו׳"], ["sat", "ש׳"]];
const DAY_NAMES = { sun: "ראשון", mon: "שני", tue: "שלישי", wed: "רביעי", thu: "חמישי", fri: "שישי", sat: "שבת" };
const KIND_HE = { round_trip: "הלוך-חזור", open_jaw: "Open-Jaw (כרטיס אחד)", one_way_mix: "שילוב 2 כרטיסים", one_way: "כיוון אחד" };
const BAG_HE = { personal_only: "פריט אישי", cabin: "טרולי", checked: "טרולי + מזוודה" };
const QUICK_DESTS = ["ROM", "MIL", "VCE", "NAP", "IT_NORTH", "IT_SOUTH", "ATH", "LON", "PAR", "NYC", "BKK"];

const state = { status: null, searches: [], results: {}, editingId: null, airports: null };

// ---------- utils ----------
const $ = (sel, root = document) => root.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (v, cur) => v == null ? "—" : `${({ USD: "$", ILS: "₪", EUR: "€", GBP: "£" }[cur] || cur + " ")}${Math.round(v).toLocaleString("he-IL")}`;
const fmtDate = (s) => { if (!s) return ""; const [y, m, d] = s.slice(0, 10).split("-"); return `${d}/${m}/${y}`; };
const fmtTime = (s) => s ? s.slice(11, 16) : "";
const fmtDur = (m) => m ? `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} ש׳` : "";
const fmtDT = (s) => s ? new Date(s).toLocaleString("he-IL", { dateStyle: "short", timeStyle: "short" }) : "—";
const weekday = (s) => DAY_NAMES[["sun", "mon", "tue", "wed", "thu", "fri", "sat"][new Date(s + "T12:00:00").getDay()]];

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!res.ok) {
    let msg = `שגיאה ${res.status}`;
    try {
      const j = await res.json();
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail)) msg = j.detail.map((d) => d.msg.replace(/^Value error, /, "")).join(" · ");
    } catch { /* ignore */ }
    throw new Error(msg);
  }
  return res.status === 204 ? null : res.json();
}

function toast(msg, isErr = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast show" + (isErr ? " err" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.className = "toast"), 4200);
}

async function withBusy(btn, label, fn) {
  const orig = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span> ${esc(label)}`;
  try { return await fn(); } finally { btn.disabled = false; btn.innerHTML = orig; }
}

// ---------- system status ----------
function renderStatus() {
  const s = state.status;
  if (!s) return;
  const sched = s.scheduler;
  $("#statusLine").textContent = sched.enabled
    ? `ריצה מתוזמנת: ${sched.times.join(" ו-")} (${sched.timezone}) · הבאה: ${fmtDT(sched.next_run)} · היום: ${DAY_NAMES[s.today]}`
    : `חיפושים ידניים בלבד · היום: ${DAY_NAMES[s.today]}`;
  const provs = s.providers.map((p) => `<span class="pill ${p.configured ? "ok" : "off"}">${esc(p.label)}</span>`).join("");
  const mail = s.email.configured
    ? `<span class="pill ok">מייל: <b>${esc(s.email.provider)}</b> → ${esc(s.email.to)}</span>`
    : `<span class="pill off">${s.email.enabled ? "מייל לא מוגדר" : "שליחת מיילים כבויה"}</span>`;
  const demoOnly = s.active_providers?.length === 1 && s.active_providers[0] === "mock";
  const demo = demoOnly ? `<span class="pill"><b>מצב דמו: אין מחירים חיים</b></span>` : "";
  const days = s.default_good_days.map((d) => DAY_NAMES[d]).join(", ");
  $("#btnTestEmail").hidden = !s.email.configured;
  $("#systemPanel").innerHTML = `${demo}${provs}${mail}
    <span class="pill">ימים טובים (ברירת מחדל): <b>${esc(days)}</b></span>
    <span class="pill">סף דיל: <b>${s.deal_threshold_pct}%</b> מתחת לממוצע · מטבע <b>${esc(s.currency)}</b></span>
    ${sched.enabled ? "" : `<span class="pill off">בדיקות מתוזמנות כבויות</span>`}`;
  $("#defaultDaysHint").textContent = `(${days})`;
}

// ---------- searches ----------
function searchCard(s) {
  const last = s.last_summary;
  const days = s.effective_good_days.map((d) => DAY_NAMES[d]).join(", ");
  const budget = s.budget_amount
    ? `תקציב ${money(s.budget_amount, state.status?.currency)} ${s.budget_unit === "per_person" ? "לנוסע" : "לכל הנוסעים"}`
    : "ללא תקציב → ממוצע עונתי";
  const features = [
    s.use_nearby_airports && "שדות סמוכים", s.use_open_jaw && "Open-Jaw", s.use_one_way_mix && "One-Way Mix",
  ].filter(Boolean).map((f) => `<span class="badge tag">${f}</span>`).join(" ");
  return `
  <article class="card ${s.active ? "" : "paused"}" id="search-${s.id}">
    <div class="card-head">
      <div>
        <h2>${esc(s.name)}
          <span class="badge ${s.active ? "active" : "paused"}">${s.active ? "פעיל" : "מושהה"}</span>
          ${s.last_status === "error" ? `<span class="badge error" title="${esc(s.last_error)}">שגיאה בריצה האחרונה</span>` : ""}
          ${last && last.deals ? `<span class="badge deal">${last.deals} דילים</span>` : ""}
        </h2>
        <div class="meta">
          <span><b dir="ltr">${esc(s.origin)} → ${esc(s.destinations.join(", "))}</b></span>
          <span>${fmtDate(s.depart_date)}${s.return_date ? " – " + fmtDate(s.return_date) : " (כיוון אחד)"}${s.flex_days ? ` · ±${s.flex_days}` : ""}</span>
          <span>${s.passengers} נוסעים · ${BAG_HE[s.baggage]}</span>
          <span>${s.connections_allowed ? "קונקשן מותר" : "ישיר בלבד"}</span>
          <span>${esc(budget)}</span>
        </div>
        <div class="meta" style="margin-top:4px">
          ${features}
          <span>ימים טובים: ${esc(days)} ${s.good_day_today ? "· <b>היום יום חיפוש</b>" : ""}</span>
          <span>ריצה אחרונה: ${fmtDT(s.last_run_at)}</span>
        </div>
        ${s.notes ? `<div class="meta" style="margin-top:4px">📝 ${esc(s.notes)}</div>` : ""}
      </div>
      <div class="actions">
        <button class="btn primary small" data-act="run" data-id="${s.id}">חפש אפשרויות עכשיו</button>
        ${state.status?.email.configured ? `<button class="btn small" data-act="email" data-id="${s.id}">שלח תוצאות למייל</button>` : ""}
        <button class="btn small" data-act="toggle" data-id="${s.id}">${s.active ? "השהה" : "הפעל"}</button>
        <button class="btn small" data-act="edit" data-id="${s.id}">ערוך</button>
        <button class="btn small danger" data-act="delete" data-id="${s.id}">מחק</button>
      </div>
    </div>
    <div class="card-body" id="results-${s.id}"><div class="empty">טוען תוצאות…</div></div>
  </article>`;
}

function legHtml(leg) {
  let stops;
  if (!leg.details_known) stops = `<span class="stops">פרטי חזור — באתר ההזמנה</span>`;
  else if (leg.stops === 0) stops = `<span class="stops direct">ישירה</span>`;
  else stops = `<span class="stops conn">${leg.layovers.map((l) => `עצירה ב-${esc(l.airport)} (${fmtDur(l.minutes)})`).join(" + ") || leg.stops + " עצירות"}</span>`;
  const t = leg.depart_at ? `${fmtTime(leg.depart_at)}${leg.arrive_at ? "–" + fmtTime(leg.arrive_at) : ""}` : "";
  return `<div class="leg">
    <span class="route">${esc(leg.origin)} → ${esc(leg.destination)}</span>
    <span class="when">${weekday(leg.date)} ${fmtDate(leg.date)} <span class="ltr">${t}</span></span>
    <span>${esc(leg.airlines.join(", "))}</span>
    ${stops}
    ${leg.duration_minutes ? `<span class="when">${fmtDur(leg.duration_minutes)}</span>` : ""}
  </div>`;
}

function offerHtml(o) {
  const good = o.diff_pct != null && o.diff_pct <= 0;
  const tags = o.tags.map((t) => `<span class="badge tag">${esc(t)}</span>`).join(" ");
  const links = Object.entries(o.links).map(([n, u]) => `<a href="${esc(u)}" target="_blank" rel="noopener">${esc(n)}</a>`).join("");
  return `<div class="offer ${o.is_deal ? "deal" : ""}">
    <div class="legs">
      <div>${o.is_deal ? `<span class="badge deal">דיל</span> ` : ""}<b>${KIND_HE[o.kind] || o.kind}</b> ${tags}
        ${o.tickets > 1 ? `<span class="badge" title="אין הגנת חיבור בין כרטיסים נפרדים">${o.tickets} כרטיסים</span>` : ""}
        ${o.layover_ok ? "" : `<span class="badge" title="משך העצירה מחוץ לטווח המועדף">עצירה לא מועדפת</span>`}</div>
      ${o.legs.map(legHtml).join("")}
    </div>
    <div class="price">
      <div class="total">${money(o.price_total, o.currency)}</div>
      <div class="pp">${money(o.price_total / o.passengers, o.currency)} לנוסע · ${o.passengers} נוסעים</div>
      <div class="cmp ${good ? "good" : "badc"}">${esc(o.compare_label)}</div>
    </div>
    <div class="extra">
      <span>🧳 ${esc(o.baggage.note || "תנאי כבודה — בדקו באתר")}</span>
      ${o.bag_fee_estimate ? `<span>כולל ~${money(o.bag_fee_estimate, o.currency)} הערכת כבודה</span>` : ""}
      <span>מקור: ${o.provider.split("+").includes("mock") ? "דמו · מחיר להמחשה" : esc(o.provider)}</span>
    </div>
    <div class="links">${links}</div>
  </div>`;
}

function matrixHtml(m, cur) {
  if (!m || !m.departs || m.departs.length < 2 && m.returns.length < 2) return "";
  const vals = Object.values(m.cells);
  const min = Math.min(...vals);
  let h = `<table class="matrix"><tr><th>יציאה \\ חזרה</th>${m.returns.map((r) => `<th>${weekday(r)}<br>${fmtDate(r).slice(0, 5)}</th>`).join("")}</tr>`;
  for (const d of m.departs) {
    h += `<tr><th>${weekday(d)} ${fmtDate(d).slice(0, 5)}</th>`;
    for (const r of m.returns) {
      const v = m.cells[`${d}|${r}`];
      h += `<td class="${v === min ? "best" : ""}">${v == null ? "" : money(v, cur)}</td>`;
    }
    h += "</tr>";
  }
  return `<details class="more" open><summary>מטריצת תאריכים גמישים (מחיר לנוסע, הכי זול בכל צירוף)</summary><div class="table-wrap">${h}</table></div></details>`;
}

function resultsHtml(r, s) {
  if (!r) return `<div class="empty">עדיין לא בוצע חיפוש. לחצו "חפש אפשרויות עכשיו".</div>`;
  if (r.status === "error") return `<div class="empty" style="color:var(--bad)">הריצה האחרונה נכשלה: ${esc(r.error)}</div>`;
  if (r.status === "skipped") return `<div class="empty">${esc(r.skipped_reason)}</div>`;
  const cur = state.status?.currency || "USD";
  const ref = r.reference;
  const basis = r.budget_label
    ? `<div><b>בסיס השוואה:</b> ${esc(r.budget_label)}</div>`
    : `<div><b>בסיס השוואה:</b> ממוצע עונתי ${ref ? money(ref.amount_per_person, ref.currency) : "—"} לנוסע (דיל = ${state.status?.deal_threshold_pct ?? 15}%+ מתחת)</div>`;
  const refInfo = ref ? `<div><b>ממוצע עונתי:</b> ${money(ref.amount_per_person, ref.currency)} לנוסע
      <div class="src">${esc(ref.sources.join(" · "))} · ודאות: ${{ low: "נמוכה", medium: "בינונית", high: "גבוהה" }[ref.confidence]}</div></div>` : "";
  const deals = r.offers.filter((o) => o.is_deal).length;
  const hasDemo = r.offers.some((o) => o.provider.split("+").includes("mock"));
  const top = r.offers.slice(0, 8);
  const rest = r.offers.slice(8);
  return `
    <div class="compare-box">
      ${basis}${r.budget_label ? refInfo : `<div class="src">${esc(ref?.sources.join(" · ") || "")}</div>`}
      <div><b>${r.offers.length}</b> אפשרויות · <b>${deals}</b> דילים · ${r.trigger === "manual" ? "הפעלה ידנית" : "ריצה מתוזמנת"} · ${fmtDT(r.finished_at)} ${r.emailed ? "· נשלח מייל ✉" : ""}</div>
    </div>
    ${hasDemo ? `<p class="pill"><b>התוצאות כוללות נתוני דמו. המחירים להמחשה בלבד.</b></p>` : ""}
    ${r.provider_notes.length ? `<ul class="notes">${r.provider_notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}
    <div class="offers">${top.map(offerHtml).join("") || `<div class="empty">לא נמצאו טיסות שעומדות בתנאים.</div>`}</div>
    ${rest.length ? `<details class="more"><summary>עוד ${rest.length} אפשרויות</summary><div class="offers" style="margin-top:8px">${rest.map(offerHtml).join("")}</div></details>` : ""}
    ${matrixHtml(r.date_matrix, cur)}
    <details class="more" data-runs="${s.id}"><summary>היסטוריית ריצות</summary><div class="runs-wrap">טוען…</div></details>
    <div style="margin-top:8px"><a href="/api/searches/${s.id}/email-preview" target="_blank" class="hint">תצוגה מקדימה של מייל ההתראה ↗</a></div>`;
}

async function loadResults(id) {
  const el = $(`#results-${id}`);
  if (!el) return;
  try {
    const r = await api(`/api/searches/${id}/results`);
    state.results[id] = r;
    el.innerHTML = resultsHtml(r, state.searches.find((x) => x.id === id));
    const det = el.querySelector("[data-runs]");
    det?.addEventListener("toggle", () => det.open && loadRuns(id, det), { once: true });
  } catch (e) {
    el.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
  }
}

async function loadRuns(id, det) {
  const rows = await api(`/api/searches/${id}/runs`);
  const cur = state.status?.currency;
  det.querySelector(".runs-wrap").innerHTML = `<table class="runs"><tr><th>מתי</th><th>סוג</th><th>סטטוס</th><th>הכי זול</th><th>דילים</th><th>מייל</th></tr>
    ${rows.map((r) => `<tr><td>${fmtDT(r.started_at)}</td><td>${r.trigger === "manual" ? "ידני" : "מתוזמן"}</td>
      <td>${esc(r.status)}${r.error ? " — " + esc(r.error) : ""}</td><td>${money(r.best_price, cur)}</td><td>${r.deals_count ?? "—"}</td><td>${r.emailed ? "✉" : ""}</td></tr>`).join("")}</table>`;
}

async function loadSearches() {
  state.searches = await api("/api/searches");
  const root = $("#searches");
  if (!state.searches.length) {
    root.innerHTML = `<div class="card"><div class="card-body empty">אין חיפושים עדיין. לחצו "+ חיפוש חדש".</div></div>`;
    return;
  }
  root.innerHTML = state.searches.map(searchCard).join("");
  // כל חיפוש נטען בנפרד — כשל באחד לא משפיע על האחרים
  state.searches.forEach((s) => loadResults(s.id));
}

async function refreshOne(id) {
  const s = await api(`/api/searches/${id}`);
  const last = (await api("/api/searches")).find((x) => x.id === id);
  const idx = state.searches.findIndex((x) => x.id === id);
  state.searches[idx] = last || s;
  const card = $(`#search-${id}`);
  card.outerHTML = searchCard(state.searches[idx]);
  await loadResults(id);
}

// ---------- actions ----------
$("#searches").addEventListener("click", async (ev) => {
  const btn = ev.target.closest("button[data-act]");
  if (!btn) return;
  const id = Number(btn.dataset.id);
  const s = state.searches.find((x) => x.id === id);
  try {
    switch (btn.dataset.act) {
      case "run":
        await withBusy(btn, "מחפש…", async () => {
          const r = await api(`/api/searches/${id}/run`, { method: "POST" });
          if (r.status === "error") toast(`החיפוש נכשל: ${r.error}`, true);
          else toast(`נמצאו ${r.offers.length} אפשרויות, ${r.deals_count} דילים`);
          await refreshOne(id);
        });
        break;
      case "email":
        await withBusy(btn, "שולח…", async () => {
          const r = await api(`/api/searches/${id}/email`, { method: "POST" });
          toast(`נשלח מייל עם ${r.sent} אפשרויות`);
        });
        break;
      case "toggle":
        await api(`/api/searches/${id}/toggle`, { method: "POST" });
        await refreshOne(id);
        break;
      case "edit":
        openForm(s);
        break;
      case "delete":
        if (!confirm(`למחוק את "${s.name}"? כל התוצאות וההיסטוריה שלו יימחקו.`)) return;
        await api(`/api/searches/${id}`, { method: "DELETE" });
        toast("החיפוש נמחק");
        await loadSearches();
        break;
    }
  } catch (e) { toast(e.message, true); }
});

$("#btnRunAll").addEventListener("click", (ev) => withBusy(ev.currentTarget, "מחפש בכל החיפושים…", async () => {
  try {
    const res = await api("/api/run-all", { method: "POST" });
    const deals = res.reduce((a, r) => a + (r.deals || 0), 0);
    const errs = res.filter((r) => r.status === "error").length;
    toast(`${res.length} חיפושים הורצו · ${deals} דילים${errs ? ` · ${errs} נכשלו` : ""}`, errs > 0);
    await loadSearches();
  } catch (e) { toast(e.message, true); }
}));

$("#btnTestEmail").addEventListener("click", (ev) => withBusy(ev.currentTarget, "שולח…", async () => {
  try {
    const r = await api("/api/test-email", { method: "POST", body: "{}" });
    toast(`מייל בדיקה נשלח אל ${r.to}`);
  } catch (e) { toast(e.message, true); }
}));

// ---------- form ----------
const form = $("#searchForm");
const dlg = $("#dlg");

function buildDays() {
  $("#daysPicker").innerHTML = DAYS.map(([k, n]) => `<label><input type="checkbox" name="day_${k}" value="${k}"> ${n} ${DAY_NAMES[k]}</label>`).join("");
  $("#destChips").innerHTML = QUICK_DESTS.map((c) => `<button type="button" class="chip" data-code="${c}">+ ${c}</button>`).join("");
}

function syncFormState() {
  const rt = form.trip_type.value === "round_trip";
  form.querySelectorAll(".rt-only").forEach((el) => (el.style.display = rt ? "" : "none"));
  const useDef = form.use_default_days.checked;
  $("#daysPicker").classList.toggle("disabled", useDef);
}

let previewTimer;
function schedulePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(async () => {
    const dests = form.destinations.value.split(",").map((x) => x.trim()).filter(Boolean);
    if (!dests.length) { $("#airportPreview").innerHTML = ""; return; }
    try {
      const p = await api("/api/preview-airports", { method: "POST", body: JSON.stringify({
        origin: form.origin.value || "TLV", destinations: dests,
        use_nearby_airports: form.use_nearby_airports.checked, stops_policy: form.stops_policy.value }) });
      $("#airportPreview").innerHTML = `שדות שייבדקו: ${p.airports.map((a) => `<code>${esc(a)}</code>`).join(" ")}
        · ${p.connections_allowed ? "קונקשן מותר" : "ישיר בלבד"}`;
    } catch { /* ignore */ }
  }, 300);
}

function openForm(s = null) {
  state.editingId = s ? s.id : null;
  $("#dlgTitle").textContent = s ? `עריכת "${s.name}"` : "חיפוש חדש";
  $("#formError").textContent = "";
  form.reset();
  const d = s || {
    origin: "TLV", trip_type: "round_trip", flex_days: 1, adults: 1, children: 0, baggage: "cabin",
    stops_policy: "auto", min_layover_hours: 1.5, max_layover_hours: 4, budget_unit: "per_person",
    use_nearby_airports: true, use_open_jaw: false, use_one_way_mix: false, good_days: null, active: true,
  };
  for (const k of ["name", "origin", "trip_type", "depart_date", "return_date", "flex_days", "adults", "children",
    "baggage", "stops_policy", "min_layover_hours", "max_layover_hours", "budget_amount", "budget_unit", "notify_email", "notes"]) {
    if (form[k]) form[k].value = d[k] ?? "";
  }
  form.destinations.value = (d.destinations || []).join(", ");
  for (const k of ["use_nearby_airports", "use_open_jaw", "use_one_way_mix", "active"]) form[k].checked = !!d[k];
  form.use_default_days.checked = d.good_days == null;
  const days = d.good_days ?? state.status?.default_good_days ?? [];
  DAYS.forEach(([k]) => (form[`day_${k}`].checked = days.includes(k)));
  syncFormState();
  schedulePreview();
  dlg.showModal();
}

form.addEventListener("change", (e) => {
  syncFormState();
  if (["destinations", "use_nearby_airports", "stops_policy", "origin"].includes(e.target.name)) schedulePreview();
});
form.destinations.addEventListener("input", schedulePreview);
$("#destChips").addEventListener("click", (e) => {
  const c = e.target.closest(".chip");
  if (!c) return;
  const cur = form.destinations.value.split(",").map((x) => x.trim()).filter(Boolean);
  if (!cur.includes(c.dataset.code)) cur.push(c.dataset.code);
  form.destinations.value = cur.join(", ");
  schedulePreview();
});
dlg.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => dlg.close()));

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const num = (v) => (v === "" || v == null ? null : Number(v));
  const body = {
    name: form.name.value.trim(),
    origin: form.origin.value.trim() || "TLV",
    destinations: form.destinations.value.split(",").map((x) => x.trim()).filter(Boolean),
    trip_type: form.trip_type.value,
    depart_date: form.depart_date.value,
    return_date: form.trip_type.value === "round_trip" ? form.return_date.value || null : null,
    flex_days: Number(form.flex_days.value),
    adults: Number(form.adults.value), children: Number(form.children.value),
    baggage: form.baggage.value, stops_policy: form.stops_policy.value,
    min_layover_hours: Number(form.min_layover_hours.value), max_layover_hours: Number(form.max_layover_hours.value),
    budget_amount: num(form.budget_amount.value), budget_unit: form.budget_unit.value,
    use_nearby_airports: form.use_nearby_airports.checked, use_open_jaw: form.use_open_jaw.checked,
    use_one_way_mix: form.use_one_way_mix.checked,
    good_days: form.use_default_days.checked ? null : DAYS.map(([k]) => k).filter((k) => form[`day_${k}`].checked),
    notify_email: form.notify_email.value.trim() || null,
    notes: form.notes.value.trim() || null,
    active: form.active.checked,
  };
  if (!body.name || !body.destinations.length || !body.depart_date) {
    $("#formError").textContent = "יש למלא שם, יעד ותאריך יציאה";
    return;
  }
  try {
    await withBusy($("#btnSave"), "שומר…", async () => {
      if (state.editingId) await api(`/api/searches/${state.editingId}`, { method: "PUT", body: JSON.stringify(body) });
      else await api("/api/searches", { method: "POST", body: JSON.stringify(body) });
    });
    dlg.close();
    toast("נשמר");
    await loadSearches();
  } catch (e) { $("#formError").textContent = e.message; }
});

$("#btnNew").addEventListener("click", () => openForm());

// ---------- init ----------
(async function init() {
  buildDays();
  try {
    state.status = await api("/api/status");
    renderStatus();
    const ap = await api("/api/airports");
    $("#destList").innerHTML = [...ap.groups.map((g) => `<option value="${g.code}">${esc(g.label)}</option>`),
      ...ap.airports.map((a) => `<option value="${a.code}">${esc(a.label)}</option>`)].join("");
    await loadSearches();
  } catch (e) { toast(e.message, true); }
  setInterval(async () => { try { state.status = await api("/api/status"); renderStatus(); } catch { /* */ } }, 60000);
})();
