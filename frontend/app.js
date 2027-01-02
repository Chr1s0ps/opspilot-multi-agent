"use strict";

/* ==========================================================================
   OpsPilot frontend — decoupled static UI. Restyle freely; the only backend
   coupling is the contract in CONTRACT.md (GET /health, POST /chat).

   Local Docker uses http://localhost:8000. The deployed Vercel frontend
   uses the Render backend below.
   ========================================================================== */
const API_BASE_URL =
  window.location.hostname === "localhost" ||
  window.location.hostname === "127.0.0.1"
    ? "http://localhost:8000"
    : "https://opspilot-backend-7sc2.onrender.com";

const SAMPLES = {
  sql: "Which tier-1 services currently have unresolved SEV-1 or SEV-2 incidents, and what were their most recent deployment statuses?",
  rag: "What are the escalation timelines and automatic rollback thresholds when a Tier-1 service experiences a SEV-1 incident?",
  both: "For any service currently in degraded status, list its active incident summary, SLA resolution target, and the mandatory rollback policy steps that apply to its recent deployment.",
};

const sessionId =
  "web-" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
const chatEl = document.getElementById("chat");
const formEl = document.getElementById("composer");
const inputEl = document.getElementById("queryInput");
const sendBtn = document.getElementById("sendBtn");
const healthPill = document.getElementById("healthPill");

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/* ---------- Number roll ------------------------------------------------- */
function rollNumber(el, target, duration = 1100) {
  if (reducedMotion || target === 0) {
    el.textContent = String(target);
    return;
  }
  const start = performance.now();
  const tick = (now) => {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = String(Math.round(target * eased));
    if (t < 1) requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

const rollObserver = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        rollNumber(entry.target, Number(entry.target.dataset.roll || 0));
        rollObserver.unobserve(entry.target);
      }
    }
  },
  { threshold: 0.5 }
);
document.querySelectorAll("[data-roll]").forEach((el) => rollObserver.observe(el));

/* ---------- Tab pill Glide + section magnify ----------------------------- */
/* Sections stay together on one page, like the first version. Clicking a
   tab scrolls to that section and magnifies it; the other sections recede
   and only peek a little at the edge of the view. */
const tabs = [...document.querySelectorAll("#navTabs .tab")];
const tabPill = document.getElementById("tabPill");
const sections = [...document.querySelectorAll("[data-section]")];
const sectionHashes = {
  home: "#top",
  agents: "#philosophy",
  results: "#growth",
  console: "#console",
};
const hashSections = Object.fromEntries(
  Object.entries(sectionHashes).map(([name, hash]) => [hash, name])
);

function glidePillTo(tab) {
  if (!tab || !tabPill) return;
  tabPill.style.width = tab.offsetWidth + "px";
  tabPill.style.transform = `translateX(${tab.offsetLeft}px)`;
  tabs.forEach((t) => {
    const active = t === tab;
    t.classList.toggle("is-active", active);
    if (active) t.setAttribute("aria-current", "true");
    else t.removeAttribute("aria-current");
  });
}

function magnifySection(name, { updateHash = true, scroll = true } = {}) {
  const sectionName = sectionHashes[name] ? name : "home";
  sections.forEach((section) => {
    const active = section.dataset.section === sectionName;
    section.classList.toggle("is-magnified", active);
    section.classList.toggle("is-peeking", !active);
  });
  glidePillTo(tabs.find((tab) => tab.dataset.sectionTarget === sectionName));
  if (updateHash) history.replaceState(null, "", sectionHashes[sectionName]);
  if (scroll) {
    const target =
      sectionName === "home"
        ? document.querySelector(".hero")
        : document.getElementById(sectionHashes[sectionName].slice(1));
    target?.scrollIntoView({
      behavior: reducedMotion ? "auto" : "smooth",
      block: "start",
    });
  }
}

tabs.forEach((tab) => {
  tab.addEventListener("click", (event) => {
    event.preventDefault();
    magnifySection(tab.dataset.sectionTarget);
  });
});
document.querySelectorAll("[data-scroll-section]").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    magnifySection(link.dataset.scrollSection);
  });
});
window.addEventListener("hashchange", () =>
  magnifySection(hashSections[location.hash] || "home", {
    updateHash: false,
    scroll: false,
  })
);
window.addEventListener("resize", () =>
  glidePillTo(document.querySelector("#navTabs .tab.is-active"))
);

/* While scrolling the together page, whichever section crosses the middle
   of the screen becomes the magnified one. */
const magnifyObserver = new IntersectionObserver(
  (entries) => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        magnifySection(entry.target.dataset.section, {
          updateHash: false,
          scroll: false,
        });
      }
    }
  },
  { rootMargin: "-45% 0px -45% 0px", threshold: 0 }
);
sections.forEach((section) => magnifyObserver.observe(section));

requestAnimationFrame(() =>
  magnifySection(hashSections[location.hash] || "home", {
    updateHash: false,
    scroll: false,
  })
);

/* ---------- Health ------------------------------------------------------- */
async function checkHealth() {
  const deadline = Date.now() + 90000;
  const wakingTimer = setTimeout(() => {
    healthPill.className = "live-pill";
    healthPill.innerHTML = "<i></i>waking…";
  }, 4000);
  try {
    while (Date.now() < deadline) {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 15000);
      try {
        const res = await fetch(`${API_BASE_URL}/health`, {
          signal: controller.signal,
        });
        const data = await res.json();
        if (res.ok && data.status === "ok") {
          healthPill.className = "live-pill is-live";
          healthPill.innerHTML = "<i></i>live";
          return;
        }
      } catch {
        /* Backend may still be waking; retry until the deadline. */
      } finally {
        clearTimeout(timeout);
      }
      await new Promise((resolve) => setTimeout(resolve, 3000));
    }
    healthPill.className = "live-pill is-offline";
    healthPill.innerHTML = "<i></i>offline";
  } finally {
    clearTimeout(wakingTimer);
  }
}
checkHealth();

/* ---------- Chat rendering ---------------------------------------------- */
function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

/* Stack recede: older assistant cards settle back as the stack grows. */
function recedeOlderMessages() {
  const messages = [...chatEl.querySelectorAll(".msg-assistant")];
  messages.forEach((msg, index) => {
    msg.classList.toggle("is-receded", index < messages.length - 1);
  });
}

function addUserMessage(text) {
  const el = document.createElement("article");
  el.className = "msg msg-user";
  el.innerHTML = `<p>${escapeHtml(text)}</p>`;
  chatEl.appendChild(el);
  el.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "nearest" });
  return el;
}

/* Skeleton Hand off: shimmer placeholder that the real answer replaces. */
function addSkeleton() {
  const el = document.createElement("article");
  el.className = "msg msg-assistant";
  el.innerHTML = `
    <div class="msg-head"><span class="avatar">OP</span><b>OpsPilot</b>
      <span class="skeleton-label">routing to agents…</span></div>
    <div class="skeleton" aria-hidden="true"><i></i><i></i><i></i></div>`;
  chatEl.appendChild(el);
  recedeOlderMessages();
  el.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "nearest" });
  return el;
}

function traceHtml(data) {
  const route = ["sql", "rag", "both"].includes(data.route) ? data.route : "sql";
  const citations = Array.isArray(data.citations) ? data.citations : [];
  const citationItems = citations.length
    ? `<ul class="citations">${citations
        .map(
          (c) => `<li><b>${escapeHtml(c.source)}</b> · section ${escapeHtml(c.page)}
                    <p>${escapeHtml(c.snippet)}</p></li>`
        )
        .join("")}</ul>`
    : `<p class="trace-empty">No citations — this route did not use the policy documents.</p>`;
  const sqlBlock = data.sql_used
    ? `<pre>${escapeHtml(data.sql_used)}</pre>`
    : `<p class="trace-empty">No SQL ran for this route.</p>`;

  return `
    <div class="trace">
      <button type="button" class="trace-toggle" aria-expanded="false">
        Agent Trace <span class="route-badge route-${route}">${route}</span>
        <span class="chev" aria-hidden="true">▾</span>
      </button>
      <div class="trace-body"><div class="trace-inner">
        <div class="trace-grid">
          <div class="trace-stat"><small>Route</small><b>${route}</b></div>
          <div class="trace-stat"><small>Latency</small>
            <b><span data-latency="${Number(data.latency_ms) || 0}">0</span> ms</b></div>
          <div class="trace-stat"><small>Citations</small><b>${citations.length}</b></div>
        </div>
        <h4>SQL used</h4>${sqlBlock}
        <h4>Citations</h4>${citationItems}
      </div></div>
    </div>`;
}

function fillAnswer(el, data) {
  const route = ["sql", "rag", "both"].includes(data.route) ? data.route : "sql";
  el.innerHTML = `
    <div class="msg-head"><span class="avatar">OP</span><b>OpsPilot</b>
      <span class="route-badge route-${route}">${route}</span></div>
    <p>${escapeHtml(data.answer)}</p>
    ${traceHtml(data)}`;

  const toggle = el.querySelector(".trace-toggle");
  const body = el.querySelector(".trace-body");
  toggle.addEventListener("click", () => {
    const open = body.classList.toggle("is-open");
    toggle.setAttribute("aria-expanded", String(open));
    if (open) {
      const latencyEl = el.querySelector("[data-latency]");
      rollNumber(latencyEl, Number(latencyEl.dataset.latency), 700);
    }
  });
  recedeOlderMessages();
}

function fillError(el, error) {
  el.classList.add("msg-error");
  el.innerHTML = `
    <div class="msg-head"><span class="avatar">OP</span><b>OpsPilot</b>
      <span class="route-badge route-rag">offline</span></div>
    <p>I could not reach the backend at ${escapeHtml(API_BASE_URL)} (${escapeHtml(error.message)}).
Start the stack with <b>docker compose up --build</b>, check
<b>${escapeHtml(API_BASE_URL)}/health</b>, then ask again. The free Render
backend may need up to a minute to wake after inactivity.</p>`;
  recedeOlderMessages();
}

/* Shared element transition: the clicked sample flies into the chat stack. */
function flySampleToChat(sourceEl, text, targetEl) {
  if (reducedMotion || !sourceEl || !targetEl) return;
  const from = sourceEl.getBoundingClientRect();
  const to = targetEl.getBoundingClientRect();
  const ghost = document.createElement("div");
  ghost.className = "shared-ghost";
  ghost.textContent = text;
  Object.assign(ghost.style, {
    left: from.left + "px",
    top: from.top + "px",
    width: from.width + "px",
    height: from.height + "px",
  });
  document.body.appendChild(ghost);
  targetEl.style.opacity = "0";
  ghost
    .animate(
      [
        { transform: "translate(0,0) scale(1)", opacity: 1 },
        {
          transform: `translate(${to.left - from.left}px, ${to.top - from.top}px) scale(${Math.min(1.15, to.width / from.width)}, 1)`,
          opacity: 0.92,
        },
      ],
      { duration: 520, easing: "cubic-bezier(.22,1,.36,1)" }
    )
    .finished.finally(() => {
      ghost.remove();
      targetEl.style.opacity = "";
    });
}

let inFlight = false;
async function ask(query, sourceEl = null) {
  const text = query.trim();
  if (!text || inFlight) return;
  inFlight = true;
  sendBtn.disabled = true;
  const userEl = addUserMessage(text);
  flySampleToChat(sourceEl, text, userEl);
  const skeletonEl = addSkeleton();

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 45000);
  try {
    const res = await fetch(`${API_BASE_URL}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: text, session_id: sessionId }),
      signal: controller.signal,
    });
    if (!res.ok) throw new Error(`backend returned ${res.status}`);
    fillAnswer(skeletonEl, await res.json());
    checkHealth();
  } catch (error) {
    fillError(
      skeletonEl,
      error.name === "AbortError" ? new Error("request timed out") : error
    );
  } finally {
    clearTimeout(timeout);
    inFlight = false;
    sendBtn.disabled = false;
    inputEl.focus({ preventScroll: true });
  }
}

document.querySelectorAll(".sample").forEach((button) => {
  button.addEventListener("click", () => {
    const query = SAMPLES[button.dataset.route];
    inputEl.value = query;
    ask(query, button);
  });
});

formEl.addEventListener("submit", (event) => {
  event.preventDefault();
  const query = inputEl.value;
  inputEl.value = "";
  ask(query);
});
