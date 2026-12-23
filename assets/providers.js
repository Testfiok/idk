/* Szolgáltatói könyvtár: mind a 89 szolgáltató a közös katalógusból (assets/catalog.js).
   Csak olvas + szűr + keres; a "Kipróbálom a demóban" gomb a böngészős demó szolgáltatóját állítja be. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? String(u) : "");
  const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");

  const TIER_TEXT = { permanent: "Állandóan ingyenes", renewable: "Megújuló kreditek", trial: "Egyszeri próba" };
  const FILTERS = [
    { key: "all", label: "Mind", test: () => true },
    { key: "usable", label: "Használható", test: (p) => p.usable },
    { key: "keyless", label: "Kulcs nélkül", test: (p) => p.usable && p.keyless },
    { key: "permanent", label: "Állandóan ingyenes", test: (p) => p.usable && p.tier === "permanent" },
    { key: "renewable", label: "Megújuló kreditek", test: (p) => p.usable && p.tier === "renewable" },
    { key: "trial", label: "Egyszeri próba", test: (p) => p.usable && p.tier === "trial" },
    { key: "off", label: "Nem használható", test: (p) => !p.usable },
  ];

  function offReason(p) {
    if (p.usable) return "";
    if (p.needs_placeholder) return "A base URL helyőrzőt tartalmaz (pl. {account_id}), ezért a MiniCode nem tudja közvetlenül hívni.";
    if (!p.openai_compatible) return "Nem OpenAI-kompatibilis API, ezért a MiniCode nem tudja közvetlenül hívni.";
    if (!p.base_url) return "A forrásadatokban nincs megadva base URL, ezért a MiniCode nem tudja közvetlenül hívni.";
    return "A MiniCode nem tudja közvetlenül hívni.";
  }

  function extraNotes(p) {
    const bits = [];
    for (const [kind, count] of Object.entries(p.other_models || {})) {
      bits.push(`${count} ${kind}`);
    }
    return bits.join(", ");
  }

  function itemHtml(p) {
    const badges = [];
    if (p.usable) {
      badges.push(`<span class="dir-badge ${esc(p.tier)}">${esc(TIER_TEXT[p.tier] || p.tier_label || "ingyenes")}</span>`);
      if (p.keyless) badges.push('<span class="dir-badge keyless">kulcs nélkül</span>');
    } else {
      badges.push('<span class="dir-badge off">nem használható a demóban</span>');
    }
    if (p.new) badges.push('<span class="dir-badge new">új</span>');

    const baseUrl = safeUrl(p.base_url);
    const website = safeUrl(p.website || p.key_url);
    const keyUrl = safeUrl(p.key_url);
    const link = keyUrl || website;

    const rows = [];
    if (p.usable) {
      if (p.free_offer) rows.push(`<div class="dir-meta"><strong>Ingyenes:</strong> ${esc(p.free_offer)}</div>`);
      const quota = String(p.quota || "").trim();
      if (quota && !/^(unspecified|unknown|n\/a|none)$/i.test(quota) && quota.toLowerCase() !== String(p.free_offer || "").toLowerCase()) {
        rows.push(`<div class="dir-meta"><strong>Keret:</strong> ${esc(quota)}</div>`);
      }
      if (p.rate_limit) rows.push(`<div class="dir-meta"><strong>Sebesség:</strong> ${esc(p.rate_limit)}</div>`);
    } else {
      rows.push(`<div class="dir-meta"><strong>Miért nem?</strong> ${esc(offReason(p))}</div>`);
    }

    const meta = [];
    const signup = String(p.signup || "");
    if (p.usable && p.env) meta.push(p.keyless ? `opcionális kulcs: <code>${esc(p.env)}</code>` : `környezeti változó: <code>${esc(p.env)}</code>`);
    if (p.usable && signup) meta.push(esc(signup));
    // a signup szöveg gyakran már tartalmazza a kártya/telefon infót – ne ismételjük
    if (p.usable && p.card === false && !/no card|without card|kártya nélkül/i.test(signup)) meta.push("kártya nem kell");
    if (p.usable && p.card === true && !/requires? (a )?card|credit card|kártya kell/i.test(signup)) meta.push("kártya kell");
    if (p.usable && p.phone && !/phone/i.test(signup)) meta.push("telefonos regisztráció");

    const models = Array.isArray(p.models) ? p.models : [];
    let modelLine = "";
    if (p.usable) {
      if (models.length) {
        const extra = models.length > 1 ? ` · további: ${models.slice(1, 4).map(esc).join(", ")}${models.length > 4 ? ` … (+${models.length - 4})` : ""}` : "";
        modelLine = `<div class="dir-models"><strong>${models.length} chat-modell</strong>${p.default_model ? ` · alap: <code>${esc(p.default_model)}</code>` : ""}${extra}</div>`;
      } else {
        modelLine = '<div class="dir-models">A forrásadatokban nincs listázott chat-modell – a modell azonosítóját kézzel kell beírni.</div>';
      }
    }

    const foot = [];
    if (link) foot.push(`<a href="${esc(link)}" target="_blank" rel="noopener">${p.keyless && p.usable ? "Szolgáltató oldala" : "Kulcs / regisztráció"} ↗</a>`);
    if (p.usable) foot.push(`<button type="button" class="btn btn-ghost btn-small dir-try" data-try="${esc(p.id)}">Kipróbálom a demóban ↑</button>`);

    const title = String(p.notes || "").slice(0, 400);
    return `<li class="dir-item" data-id="${esc(p.id)}"${title ? ` title="${esc(title)}"` : ""}>
        <div class="dir-head">
          <h3 class="dir-name">${esc(p.label || p.id)}</h3>
          ${badges.join("")}
        </div>
        ${baseUrl ? `<div><code class="dir-base">${esc(baseUrl)}</code></div>` : ""}
        ${rows.join("\n        ")}
        ${modelLine}
        ${meta.length ? `<div class="dir-models">${meta.join(" · ")}</div>` : ""}
        ${foot.length ? `<div class="dir-foot">${foot.join("")}</div>` : ""}
      </li>`;
  }

  function init() {
    const list = $("#provider-directory");
    if (!list) return; // nem ezen az oldalon vagyunk
    const catalog = (window.MINICODE_CATALOG && Array.isArray(window.MINICODE_CATALOG.providers)) ? window.MINICODE_CATALOG.providers : [];
    const summary = $("#cat-summary");
    const filterBox = $("#provider-filter");
    const searchInput = $("#provider-search");
    const countEl = $("#dir-count");

    if (!catalog.length) {
      if (summary) summary.textContent = "A szolgáltatólista nem érhető el (a katalógus nem töltődött be).";
      list.innerHTML = '<li class="dir-empty">A katalógus nem érhető el. Nézd meg a forrásrepót, vagy töltsd újra az oldalt.</li>';
      return;
    }

    const items = catalog.map((p) => {
      p._search = norm([
        p.label, p.id, p.base_url, p.env, p.key_url, p.website, p.free_offer, p.quota, p.rate_limit,
        p.tier_label, p.signup, p.notes, Array.isArray(p.models) ? p.models.join(" ") : "",
      ].join(" "));
      return p;
    });

    const usable = items.filter((p) => p.usable);
    const keyless = usable.filter((p) => p.keyless);
    const models = usable.reduce((n, p) => n + (Array.isArray(p.models) ? p.models.length : 0), 0);
    if (summary) {
      summary.innerHTML = `A MiniCode katalógusa a forrásrepó adataiból készül: <strong>${items.length} szolgáltató</strong>, ebből ` +
        `<strong>${usable.length} használható közvetlenül</strong> (OpenAI-kompatibilis API, összesen ${models} chat-modell), ` +
        `<strong>${keyless.length} kulcs és regisztráció nélkül</strong> is működik, ${items.length - usable.length} pedig nem hívható közvetlenül. ` +
        "A „Kipróbálom a demóban” gomb a fenti böngészős demóban állítja be a szolgáltatót.";
    }

    let active = FILTERS[0];
    if (filterBox) {
      filterBox.innerHTML = FILTERS.map((f) => {
        const n = items.filter((p) => f.test(p)).length;
        return `<button type="button" data-filter="${esc(f.key)}" aria-pressed="${f.key === "all" ? "true" : "false"}">${esc(f.label)} (${n})</button>`;
      }).join("");
      filterBox.addEventListener("click", (e) => {
        const btn = e.target.closest("button[data-filter]");
        if (!btn) return;
        active = FILTERS.find((f) => f.key === btn.dataset.filter) || FILTERS[0];
        filterBox.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b === btn ? "true" : "false"));
        render();
      });
    }

    function render() {
      const terms = norm(searchInput ? searchInput.value.trim() : "").split(/\s+/).filter(Boolean);
      const shown = items.filter((p) => active.test(p) && terms.every((t) => p._search.includes(t)));
      list.innerHTML = shown.length
        ? shown.map((p) => itemHtml(p)).join("")
        : '<li class="dir-empty">Nincs a keresésnek megfelelő szolgáltató. Próbálj más szót, vagy állítsd vissza a „Mind” szűrőt.</li>';
      if (countEl) {
        countEl.textContent = shown.length === items.length
          ? `Mind a ${items.length} szolgáltató látható.`
          : `${shown.length} szolgáltató látható (összesen ${items.length}).`;
      }
    }

    let timer = null;
    if (searchInput) {
      searchInput.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(render, 100);
      });
    }

    // "Kipróbálom a demóban": beállítja a szolgáltatót a böngészős demóban, és odagördít
    list.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-try]");
      if (!btn) return;
      const id = btn.dataset.try;
      const sel = document.querySelector("#provider");
      const target = document.querySelector("#kiprobalas");
      if (sel) {
        sel.value = id;
        sel.dispatchEvent(new Event("change", { bubbles: true }));
      }
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      const prov = items.find((p) => p.id === id);
      setTimeout(() => {
        const focusEl = document.querySelector(prov && prov.keyless ? "#chat-input" : "#api-key");
        if (focusEl) focusEl.focus({ preventScroll: true });
      }, 450);
    });

    render();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
