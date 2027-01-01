"use strict";

// The whole frontend. One file, no build step, no libraries.
//
// The token is kept in localStorage under TOKEN_KEY and sent as
// "Authorization: Bearer <token>" on every request. That is the convenient
// choice and it has one real cost, written down in the README section
// "Where the token lives": any script that manages to run on this page could
// read it. Nothing here inserts HTML from the server, only text, which is what
// keeps that from being easy.

const TOKEN_KEY = "jobtracker.token";

// The same six statuses as app/schemas.py.
const STATUSES = ["applied", "screening", "interview", "offer", "rejected", "withdrawn"];
// "Move it along": where a live application goes next.
const NEXT_STATUS = { applied: "screening", screening: "interview", interview: "offer" };
// The two ways an application ends without an offer.
const ENDINGS = ["rejected", "withdrawn"];
// Nothing further to move to.
const CLOSED = ["rejected", "withdrawn"];

const state = {
  token: localStorage.getItem(TOKEN_KEY),
  mode: "login", // "login" or "signup"
  email: "",
  applications: [],
  filter: "",
  q: "", // what is in the search box, once the typing has settled
  sort: "date_applied:desc", // "<column>:<asc|desc>", the two halves of the API's sort
  offset: 0, // how many rows to skip: page 1 is offset 0
  limit: 20, // rows per page, matching PAGE_SIZE_DEFAULT on the server
  total: 0, // how many rows match the filter and the search, in total
  history: new Map(), // application id -> array of status events, once opened
};

// ---------- tiny helpers ----------

const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2).toLowerCase(), value);
    else node.setAttribute(key, value);
  }
  node.append(...children.filter(Boolean));
  return node;
}

function button(label, className, onClick) {
  return el("button", { type: "button", class: className, text: label, onClick });
}

function showBanner(message, kind) {
  const banner = $("banner");
  banner.textContent = message;
  banner.className = "banner " + kind;
  banner.hidden = false;
}

function showError(message) {
  showBanner(message, "error");
}

function showNote(message) {
  showBanner(message, "note");
}

function clearBanner() {
  const banner = $("banner");
  banner.hidden = true;
  banner.textContent = "";
}

// A fresh value for one add-form submission. If the same submission is sent
// twice, the server sees the same key and returns the row it already made
// instead of creating a duplicate.
function newKey() {
  if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
  return String(Date.now()) + "-" + Math.random().toString(16).slice(2);
}

function todayISO() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return now.getFullYear() + "-" + pad(now.getMonth() + 1) + "-" + pad(now.getDate());
}

// "2026-12-20" -> "20 Dec 2026". Parsed by hand so a date never shifts a day
// because of a timezone.
function formatDate(iso) {
  if (!iso) return "";
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function isOverdue(iso) {
  return Boolean(iso) && iso < todayISO();
}

// The API stores status timestamps without a timezone. On the server that is
// UTC, so read it as UTC and show it in the reader's own time.
function formatDateTime(value) {
  if (!value) return "";
  const hasZone = /[Zz]$|[+-]\d{2}:?\d{2}$/.test(value);
  const date = new Date(hasZone ? value : value + "Z");
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

// ---------- talking to the API ----------

async function api(path, options = {}) {
  const { method = "GET", body, auth = true, headers: extra } = options;
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (auth && state.token) headers.Authorization = "Bearer " + state.token;
  // Callers can add their own headers; the add form sends Idempotency-Key here.
  Object.assign(headers, extra || {});

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (error) {
    throw new Error("Could not reach the server. Check your connection and try again.");
  }

  if (response.status === 401 && auth) {
    signOut("Your session expired. Please log in again.");
    throw new Error("Your session expired. Please log in again.");
  }
  if (!response.ok) throw new Error(await readError(response));
  if (response.status === 204) return null;
  return response.json();
}

// Turn an error response into one sentence a person can act on.
async function readError(response) {
  let data = null;
  try {
    data = await response.json();
  } catch (error) {
    // Not JSON. Fall through to the status-based message below.
  }
  const detail = data && data.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    // FastAPI validation errors look like [{loc: ["body", "password"], msg: "..."}].
    const first = detail[0];
    const field = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : "input";
    return field + ": " + first.msg;
  }
  if (response.status === 404) return "That application is not here any more.";
  return "Something went wrong (" + response.status + "). Please try again.";
}

// ---------- views ----------

function setMode(mode) {
  state.mode = mode;
  $("tab-login").classList.toggle("is-active", mode === "login");
  $("tab-signup").classList.toggle("is-active", mode === "signup");
  $("auth-submit").textContent = mode === "login" ? "Log in" : "Sign up";
  $("auth-password").autocomplete = mode === "login" ? "current-password" : "new-password";
  clearBanner();
}

function showAuth() {
  $("auth-view").hidden = false;
  $("app-view").hidden = true;
  $("who").hidden = true;
}

async function enterApp(email) {
  state.email = email;
  $("who-email").textContent = email;
  $("who").hidden = false;
  $("auth-view").hidden = true;
  $("app-view").hidden = false;
  await loadApplications();
}

function signOut(message) {
  state.token = null;
  state.email = "";
  state.applications = [];
  state.filter = "";
  state.q = "";
  state.sort = "date_applied:desc";
  state.offset = 0;
  state.total = 0;
  state.history.clear();
  localStorage.removeItem(TOKEN_KEY);
  $("filter").value = "";
  $("search").value = "";
  $("sort").value = state.sort;
  showAuth();
  if (message) showError(message);
  else clearBanner();
}

// ---------- the list ----------

// The query string for one page of the list: the filter, the search, the sort
// and the window. Built in one place so the four cannot drift apart.
function listQuery() {
  const [sortBy, order] = state.sort.split(":");
  const params = new URLSearchParams();
  if (state.filter) params.set("status", state.filter);
  if (state.q) params.set("q", state.q);
  params.set("sort_by", sortBy);
  params.set("order", order);
  params.set("limit", String(state.limit));
  params.set("offset", String(state.offset));
  return params.toString();
}

async function loadApplications() {
  try {
    const page = await api("/applications?" + listQuery());
    state.applications = page.items;
    state.total = page.total;
    // Deleting the last row on the last page leaves the offset past the end.
    // Step back a page instead of showing an empty list with a full count.
    if (page.items.length === 0 && state.offset > 0) {
      state.offset = Math.max(0, state.offset - state.limit);
      return loadApplications();
    }
    renderList();
    renderPager(page);
  } catch (error) {
    showError(error.message);
  }
}

function renderPager(page) {
  const first = page.items.length === 0 ? 0 : page.offset + 1;
  const last = page.offset + page.items.length;
  $("range").textContent = "Showing " + first + "-" + last + " of " + page.total;
  $("prev").disabled = page.offset === 0;
  $("next").disabled = !page.has_more;
  // One page or none: there is nothing to page through, so hide the controls.
  $("pager").hidden = page.total <= page.limit;
}

function renderList() {
  const list = $("list");
  const empty = $("empty");
  list.replaceChildren();

  if (state.applications.length === 0) {
    if (state.q) {
      empty.textContent = "Nothing matches " + state.q + ".";
    } else if (state.filter) {
      empty.textContent = "Nothing with status " + state.filter + " right now.";
    } else {
      empty.textContent =
        "No applications yet. Add the first one above: company, role, the date you applied.";
    }
    empty.hidden = false;
  } else {
    empty.hidden = true;
  }

  for (const application of state.applications) {
    list.append(renderCard(application));
  }
}

function renderCard(application) {
  const card = el("li", { class: "app" });

  card.append(
    el(
      "div",
      { class: "app-head" },
      el(
        "div",
        {},
        el("div", { class: "app-company", text: application.company }),
        el("div", { class: "app-role", text: application.role })
      ),
      el("span", { class: "pill " + application.status, text: application.status })
    )
  );

  const meta = el("div", { class: "app-meta" }, el("span", { text: "Applied " + formatDate(application.date_applied) }));
  if (application.source) meta.append(el("span", { text: "via " + application.source }));
  if (application.deadline) {
    const overdue = isOverdue(application.deadline) && !CLOSED.includes(application.status);
    meta.append(
      el("span", {
        class: overdue ? "overdue" : "",
        text: "Deadline " + formatDate(application.deadline) + (overdue ? " (passed)" : ""),
      })
    );
  }
  card.append(meta);

  if (application.notes) card.append(el("p", { class: "app-notes", text: application.notes }));

  const actions = el("div", { class: "actions" });
  const next = NEXT_STATUS[application.status];
  if (next) actions.append(button("Mark " + next, "primary small", () => moveStatus(application, next)));
  if (!CLOSED.includes(application.status)) {
    for (const ending of ENDINGS) {
      if (ending !== application.status) {
        actions.append(button("Mark " + ending, "ghost small", () => moveStatus(application, ending)));
      }
    }
  }
  const historyOpen = state.history.has(application.id);
  actions.append(button(historyOpen ? "Hide history" : "History", "link small", () => toggleHistory(application)));
  actions.append(button("Delete", "link small danger", () => deleteApplication(application)));
  card.append(actions);

  if (historyOpen) card.append(renderHistory(state.history.get(application.id)));

  return card;
}

function renderHistory(events) {
  const list = el("ol", { class: "history" });
  for (const event of events) {
    const what = event.from_status
      ? event.from_status + " to " + event.to_status
      : "created as " + event.to_status;
    list.append(
      el("li", {}, el("span", { text: what }), el("span", { class: "when", text: formatDateTime(event.changed_at) }))
    );
  }
  return list;
}

async function toggleHistory(application) {
  if (state.history.has(application.id)) {
    state.history.delete(application.id);
    renderList();
    return;
  }
  try {
    state.history.set(application.id, await api("/applications/" + application.id + "/history"));
    renderList();
  } catch (error) {
    showError(error.message);
  }
}

async function moveStatus(application, status) {
  clearBanner();
  try {
    await api("/applications/" + application.id + "/status", { method: "PATCH", body: { status } });
    if (state.history.has(application.id)) {
      state.history.set(application.id, await api("/applications/" + application.id + "/history"));
    }
    await loadApplications();
    showNote(application.company + " is now " + status + ".");
  } catch (error) {
    showError(error.message);
  }
}

async function deleteApplication(application) {
  const sure = window.confirm("Delete " + application.company + " - " + application.role + "?");
  if (!sure) return;
  clearBanner();
  try {
    await api("/applications/" + application.id, { method: "DELETE" });
    state.history.delete(application.id);
    await loadApplications();
    showNote("Deleted.");
  } catch (error) {
    showError(error.message);
  }
}

// ---------- the two forms ----------

async function onAuthSubmit(event) {
  event.preventDefault();
  const email = $("auth-email").value.trim();
  const password = $("auth-password").value;
  const submit = $("auth-submit");

  submit.disabled = true;
  clearBanner();
  try {
    if (state.mode === "signup") {
      await api("/auth/signup", { method: "POST", body: { email, password }, auth: false });
    }
    const token = await api("/auth/login", { method: "POST", body: { email, password }, auth: false });
    state.token = token.access_token;
    localStorage.setItem(TOKEN_KEY, state.token);
    $("auth-password").value = "";
    await enterApp(email);
  } catch (error) {
    showError(error.message);
  } finally {
    submit.disabled = false;
  }
}

async function onAddSubmit(event) {
  event.preventDefault();
  const body = {
    company: $("f-company").value.trim(),
    role: $("f-role").value.trim(),
    date_applied: $("f-date").value,
    source: $("f-source").value.trim() || null,
    deadline: $("f-deadline").value || null,
    notes: $("f-notes").value.trim() || null,
  };
  const submit = $("add-submit");
  // One key per submission. Pressing the button twice, or a retry after a
  // dropped connection, sends the same key, so the server answers with the row
  // it already created instead of adding a duplicate.
  const idempotencyKey = newKey();

  submit.disabled = true;
  clearBanner();
  try {
    const created = await api("/applications", {
      method: "POST",
      body,
      headers: { "Idempotency-Key": idempotencyKey },
    });
    event.target.reset();
    $("f-date").value = todayISO();
    state.filter = "";
    state.q = "";
    state.offset = 0;
    $("filter").value = "";
    $("search").value = "";
    await loadApplications();
    showNote("Added " + created.company + " - " + created.role + ".");
  } catch (error) {
    showError(error.message);
  } finally {
    submit.disabled = false;
  }
}

// ---------- start ----------

async function start() {
  $("f-date").value = todayISO();

  $("tab-login").addEventListener("click", () => setMode("login"));
  $("tab-signup").addEventListener("click", () => setMode("signup"));
  $("auth-form").addEventListener("submit", onAuthSubmit);
  $("add-form").addEventListener("submit", onAddSubmit);
  $("logout").addEventListener("click", () => signOut(null));
  $("filter").addEventListener("change", (event) => {
    state.filter = event.target.value;
    state.offset = 0;
    loadApplications();
  });
  $("sort").addEventListener("change", (event) => {
    state.sort = event.target.value;
    state.offset = 0;
    loadApplications();
  });

  // Typing in the search box waits 250ms for a pause, so a six-letter company
  // name is one request instead of six.
  let searchTimer = null;
  $("search").addEventListener("input", (event) => {
    const value = event.target.value.trim();
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.q = value;
      state.offset = 0;
      loadApplications();
    }, 250);
  });

  $("prev").addEventListener("click", () => {
    state.offset = Math.max(0, state.offset - state.limit);
    loadApplications();
  });
  $("next").addEventListener("click", () => {
    state.offset += state.limit;
    loadApplications();
  });

  if (state.token) {
    try {
      const me = await api("/auth/me");
      await enterApp(me.email);
      return;
    } catch (error) {
      // An expired or invalid token: fall through to the login form.
    }
  }
  signOut(null);
}

start();
