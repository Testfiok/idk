/* MiniCode asztali app – felület (helyi szerver, valódi fájlok). Külső függőség nélkül. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const token = new URLSearchParams(location.search).get("t") || "";

  const el = {
    warning: $("#token-warning"), version: $("#version"), rootPath: $("#root-path"),
    pickFolder: $("#pick-folder"), filesPick: $("#files-pick"), rootInput: $("#root-input"), rootApply: $("#root-apply"),
    modeSeg: $("#mode-seg"), newChat: $("#new-chat"),
    provider: $("#provider"), providerCount: $("#provider-count"), model: $("#model"),
    modelCount: $("#model-count"), providerInfo: $("#provider-info"), keyState: $("#key-state"),
    apiKey: $("#api-key"), saveKey: $("#save-key"), clearKey: $("#clear-key"), useProvider: $("#use-provider"),
    toolsList: $("#tools-list"),
    chatLog: $("#chat-log"), chatForm: $("#chat-form"), chatInput: $("#chat-input"), sendBtn: $("#send-btn"),
    filesPath: $("#files-path"), filesList: $("#files-list"), filesRefresh: $("#files-refresh"),
    fileView: $("#file-view"), fileViewName: $("#file-view-name"), fileViewContent: $("#file-view-content"), fileViewClose: $("#file-view-close"),
    toast: $("#toast"),
  };

  const state = { snap: null, busy: false, picking: false, mode: "ask", dir: ".", root: "", chatStarted: false };

  /* ---------- segédek ---------- */
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? String(u) : "");
  let toastTimer = null;
  function toast(msg, isErr) {
    el.toast.textContent = msg;
    el.toast.className = "toast" + (isErr ? " err" : "");
    el.toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.toast.hidden = true; }, 3200);
  }

  async function api(path, opts = {}) {
    const headers = { "X-MC-Token": token };
    if (opts.body) headers["Content-Type"] = "application/json";
    const res = await fetch(path, { ...opts, headers: { ...headers, ...(opts.headers || {}) } });
    let data = null;
    try { data = await res.json(); } catch (_) { /* nem JSON */ }
    if (!res.ok) throw new Error((data && data.error) || ("HTTP " + res.status));
    return data;
  }

  /* ---------- markdown (biztonságos, saját) ---------- */
  function renderMarkdown(raw) {
    let text = String(raw || "").replace(/\r\n/g, "\n");
    const fenceCount = (text.match(/```/g) || []).length;
    if (fenceCount % 2 === 1) text += "\n```";
    const codeBlocks = [];
    text = text.replace(/```([^\n`]*)\n?([\s\S]*?)```/g, (_m, lang, code) => {
      const language = String(lang || "").trim().slice(0, 20);
      codeBlocks.push(
        (language ? `<div class="md-code-head"><span>${esc(language)}</span></div>` : "") +
        `<pre><code>${esc(code.replace(/\n$/, ""))}</code></pre>`
      );
      return `\n\u0000CODE${codeBlocks.length - 1}\u0000\n`;
    });
    const safe = esc(text);
    const inline = (s) =>
      s
        .replace(/`([^`]+)`/g, (_m, c) => `<code>${c}</code>`)
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, "$1<em>$2</em>")
        .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
    const lines = safe.split("\n");
    let html = "", para = [], list = null;
    const flushPara = () => { if (para.length) { html += "<p>" + para.map(inline).join("<br>") + "</p>"; para = []; } };
    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
    for (const rawLine of lines) {
      const line = rawLine.replace(/\s+$/, "");
      const ph = line.trim().match(/^\u0000CODE(\d+)\u0000$/);
      if (ph) { flushPara(); closeList(); html += codeBlocks[Number(ph[1])] || ""; continue; }
      if (!line.trim()) { flushPara(); closeList(); continue; }
      const h = line.match(/^(#{1,4})\s+(.*)$/);
      if (h) { flushPara(); closeList(); html += "<h3>" + inline(h[2]) + "</h3>"; continue; }
      const ul = line.match(/^\s*[-*]\s+(.*)$/);
      if (ul) { flushPara(); if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; } html += "<li>" + inline(ul[1]) + "</li>"; continue; }
      const ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
      if (ol) { flushPara(); if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; } html += "<li>" + inline(ol[1]) + "</li>"; continue; }
      closeList();
      para.push(line);
    }
    flushPara();
    closeList();
    return html;
  }

  /* ---------- beállítások / szolgáltatók ---------- */
  const providerById = (id) => (state.snap && state.snap.providers || []).find((p) => p.id === id) || null;

  function buildProviderSelect() {
    el.provider.replaceChildren();
    for (const p of state.snap.providers) el.provider.add(new Option(p.label, p.id));
    if (!el.provider.length) el.provider.add(new Option("Nincs aktív helyi szerver", ""));
    el.providerCount.textContent = "(" + state.snap.providers.length + ")";
    el.provider.disabled = el.model.disabled = el.useProvider.disabled = !state.snap.providers.length;
  }

  function updateKeyState() {
    const p = providerById(el.provider.value);
    if (!p) return;
    const cls = ["key-state"];
    let msg;
    if (p.key_source === "config") { cls.push("ok"); msg = "Kulcs beállítva (ezen a gépen, a configban mentve)."; }
    else if (p.key_source === "env") { cls.push("ok"); msg = `Kulcs a környezeti változóból: <code>${esc(p.env)}</code>.`; }
    else if (p.key_source === "keyless") { cls.push("free"); msg = "Kulcs nélkül használható – nincs szükség regisztrációra."; }
    else {
      cls.push("warn");
      const url = safeUrl(p.key_url);
      msg = "Nincs kulcs beállítva." + (url
        ? ` Ingyenes kulcs: <a href="${esc(url)}" target="_blank" rel="noopener">${esc(url.replace(/^https?:\/\//, ""))}</a>`
        : "");
    }
    el.keyState.className = cls.join(" ");
    el.keyState.innerHTML = msg;
  }

  // A szolgáltató nem chat jellegű modelljei (kép, videó, hang, …) – tájékoztatásul, mert ezekhez
  // külön végpont tartozik; a chat-agent az OpenAI-kompatibilis modellekkel dolgozik.
  const OTHER_MODEL_LABELS = {
    image: "Kép", video: "Videó", speech: "Beszéd (TTS)", transcription: "Átírás", embedding: "Embedding",
    ocr: "OCR", moderation: "Moderáció", rerank: "Rerank",
  };
  function renderOtherModels(list) {
    if (!Array.isArray(list) || !list.length) return "";
    const byType = new Map();
    for (const m of list) {
      const t = (m && m.type) || "other";
      if (!byType.has(t)) byType.set(t, []);
      byType.get(t).push(`${esc(m.name || m.id)} <code>${esc(m.id)}</code>`);
    }
    const parts = [...byType.entries()].map(([t, names]) => `<strong>${esc(OTHER_MODEL_LABELS[t] || t)}:</strong> ${names.join(", ")}`);
    return `<span class="other-title">Egyéb modellek (külön végponton, nem chat):</span> ${parts.join(" · ")}`;
  }

  function syncProviderUI(resetModel) {
    const p = providerById(el.provider.value);
    if (!p) return;
    const names = [...new Set([p.default_model, ...p.models].filter(Boolean))];
    el.model.replaceChildren(...names.map(name => new Option(name, name)));
    el.modelCount.textContent = "(" + names.length + " modell)";
    el.apiKey.parentElement.style.display = p.keyless ? "none" : "";
    el.clearKey.hidden = p.keyless;
    const url = safeUrl(p.key_url);
    const bits = [];
    bits.push('<span class="tier">Helyi kiszolgáló</span>');
    if (p.note) bits.push(`<p>${esc(p.note)}</p>`);
    if (url) bits.push(`<p><a href="${esc(url)}" target="_blank" rel="noopener">${esc(url.replace(/^https?:\/\//, ""))}</a></p>`);
    const other = renderOtherModels(p.other_models);
    if (other) bits.push(`<p class="other-models">${other}</p>`);
    el.providerInfo.innerHTML = bits.join("");
    updateKeyState();
  }

  function renderMode() {
    chooseProject();
    el.modeSeg.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b.dataset.mode === state.mode));
  }

  function applySnapshot(snap) {
    state.snap = snap;
    state.mode = snap.mode;
    const rootChanged = !!state.root && state.root !== snap.root;
    state.root = snap.root;
    el.rootPath.textContent = snap.root;
    el.rootPath.title = snap.root;
    el.version.textContent = "v" + snap.version;
    renderMode();
    if (!el.provider.options.length || !snap.providers.length) {
      buildProviderSelect();
      const sel = snap.selected || {};
      const prov = providerById(sel.provider);
      if (prov) {
        el.provider.value = prov.id;
        el.model.value = sel.model || prov.default_model || "";
      }
      if (prov) syncProviderUI(false);
      else {
        el.model.replaceChildren();
        el.providerInfo.textContent = "Indíts egy helyi modellt, majd keress újra. A projektindító AI nélkül is használható.";
        el.keyState.textContent = "";
        el.apiKey.parentElement.style.display = "none";
        el.clearKey.hidden = true;
      }
      updateBusyUI();
    }
    if (rootChanged) {
      closePreview();
      selected = "";
      showRunner(false);
      pollRun();
      // új munkakönyvtár: a fájlpanel és a fájlnézet az új mappára áll át
      state.dir = ".";
      el.fileView.hidden = true;
      el.fileViewName.textContent = "";
      el.fileViewContent.textContent = "";
      loadDir(".");
      noteInChat("📁 Munkakönyvtár: " + snap.root);
    }
  }

  function noteInChat(text) {
    const d = document.createElement("div");
    d.className = "ev ev-say";
    d.textContent = text;
    el.chatLog.append(d);
    scrollBottom();
  }

  /* ---------- munkakönyvtár választása ---------- */
  async function pickFolder() {
    if (state.busy || state.picking) return;
    state.picking = true;
    updateBusyUI();
    try {
      const res = await api("/api/pick-folder", { method: "POST", body: "{}" });
      if (res && res.ok) {
        applySnapshot(res); // a root változásakor ez frissíti a fájlpanelt és beírja a chatbe
        toast("Munkakönyvtár: " + res.root);
      } else if (res && res.cancelled) {
        toast("Nem változott a munkakönyvtár.");
      } else {
        toast((res && res.error) || "Nem sikerült a mappaválasztás.", true);
      }
    } catch (e) {
      toast(e.message, true);
    } finally {
      state.picking = false;
      updateBusyUI();
    }
  }

  async function applyRootFromInput() {
    const path = el.rootInput.value.trim();
    if (!path) { toast("Írd be a mappa útvonalát.", true); return; }
    if (state.busy) { toast("Előbb várd meg az aktuális választ.", true); return; }
    try {
      const res = await api("/api/root", { method: "POST", body: JSON.stringify({ path }) });
      applySnapshot(res);
      el.rootInput.value = "";
      toast("Munkakönyvtár: " + res.root);
    } catch (e) { toast(e.message, true); }
  }

  async function selectCurrent() {
    const snap = await api("/api/select", {
      method: "POST",
      body: JSON.stringify({ provider: el.provider.value, model: el.model.value.trim(), mode: state.mode }),
    });
    state.snap = snap;
    return snap;
  }

  async function saveKey(clear) {
    const p = providerById(el.provider.value);
    if (!p) return;
    const key = clear ? "" : el.apiKey.value.trim();
    if (!clear && !key) { toast("Írd be a kulcsot, vagy használd a „Kulcs törlése” gombot.", true); return; }
    try {
      const snap = await api("/api/key", { method: "POST", body: JSON.stringify({ provider: p.id, key }) });
      applySnapshot(snap);
      updateKeyState();
      el.apiKey.value = "";
      await selectCurrent();
      toast(clear ? "Kulcs törölve." : "Kulcs elmentve.");
    } catch (e) { toast(e.message, true); }
  }

  function renderToolsAndCatalog() {
    el.toolsList.innerHTML = state.snap.tools.map((t) =>
      `<li><code>${esc(t.name)}</code> ${t.mutating ? '<span class="muted">(engedélyköteles)</span>' : '<span class="muted">(szabad)</span>'} – ${esc(String(t.description).split(".")[0])}</li>`
    ).join("");
  }

  /* ---------- beszélgetés ---------- */
  function scrollBottom() { el.chatLog.scrollTop = el.chatLog.scrollHeight; }

  function updateBusyUI() {
    el.sendBtn.disabled = state.busy || !state.snap?.providers.length;
    el.sendBtn.textContent = state.busy ? "Dolgozik…" : "Küldés";
    const picking = state.busy || state.picking;
    el.pickFolder.disabled = picking;
    el.filesPick.disabled = picking;
    el.pickFolder.textContent = state.picking ? "Választás…" : "📁 Mappa választása…";
  }

  function addWelcome() {
    const div = document.createElement("div");
    div.className = "welcome";
    div.id = "welcome";
    div.innerHTML = `<h1>Szia! Ez a MiniCode asztali app.</h1>
      <p>Az agent a jobb oldalon látható munkakönyvtárban dolgozik, valódi fájlokkal. Kérhetsz tőle kódot, szerkesztést, keresést, parancsfuttatást.</p>
      <ul>
        <li><strong>Munkakönyvtár:</strong> a felső sávban a <em>📁 Mappa választása…</em> gombbal (vagy a jobb oldali panelen, illetve útvonal beírásával) bármikor másik mappára válthatsz – az agent onnantól ott dolgozik, és a következő indításkor is azt nyitja meg.</li>
        <li>A Fájlok panelen nyisd meg a projekt mappáját, majd a Futtatás fülön ellenőrizd a javasolt indítást. A chathez válassz egy helyi modellt.</li>
        <li><strong>Kérdés</strong> módban minden írás és parancs előtt engedélyt kér – ez az alapértelmezett.</li>
        <li>Példa: „Nézd meg a fájlokat, és írj egy README-t a projekthez.”</li>
      </ul>`;
    el.chatLog.append(div);
  }

  function addUserMessage(text) {
    const wrap = document.createElement("div");
    wrap.className = "msg msg-user";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;
    wrap.append(bubble);
    el.chatLog.append(wrap);
    scrollBottom();
  }

  function addEvent(container, cls, text) {
    const d = document.createElement("div");
    d.className = "ev " + cls;
    d.textContent = text;
    container.append(d);
    return d;
  }

  function createAssistantTurn() {
    const wrap = document.createElement("div");
    wrap.className = "msg msg-assistant";
    const bubble = document.createElement("div");
    bubble.className = "bubble md";
    bubble.hidden = true;
    const events = document.createElement("div");
    events.className = "events";
    const status = document.createElement("div");
    status.className = "turn-status";
    status.textContent = "gondolkodik…";
    wrap.append(bubble, events, status);
    el.chatLog.append(wrap);
    scrollBottom();
    let acc = "";
    return {
      wrap, bubble, events, status,
      delta(text) {
        acc += text;
        bubble.hidden = false;
        bubble.innerHTML = renderMarkdown(acc);
        status.textContent = "";
        scrollBottom();
      },
      info(text) { addEvent(events, "ev-tool", "• " + text); scrollBottom(); },
      say(text) { addEvent(events, "ev-say", text); scrollBottom(); },
      warn(text) { addEvent(events, "ev-warn", text); scrollBottom(); },
      ok(text) { addEvent(events, "ev-say", text); scrollBottom(); },
      error(text) { addEvent(events, "ev-error", text); status.textContent = ""; scrollBottom(); },
      setStatus(text) { status.textContent = text || ""; scrollBottom(); },
      approval(evt) {
        const card = document.createElement("div");
        card.className = "approval";
        card.innerHTML = `<div class="approval-title">Engedélyt kér az agent</div><div class="approval-prompt"></div><div class="approval-actions"><button type="button" class="btn primary small" data-c="y">Engedélyez</button><button type="button" class="btn ghost small" data-c="a">Mindig ezt a fajtát</button><button type="button" class="btn ghost small" data-c="n">Elutasít</button></div>`;
        card.querySelector(".approval-prompt").textContent = evt.prompt;
        card.querySelectorAll("button").forEach((btn) => btn.addEventListener("click", async () => {
          const choice = btn.dataset.c;
          card.querySelectorAll("button").forEach((b) => (b.disabled = true));
          const actions = card.querySelector(".approval-actions");
          const label = choice === "y" ? "Engedélyezve ✓" : choice === "a" ? "Mindig engedélyezve ✓" : "Elutasítva ✕";
          actions.innerHTML = `<span class="muted">${label}</span>`;
          card.style.opacity = "0.75";
          try { await api("/api/approve", { method: "POST", body: JSON.stringify({ id: evt.id, choice }) }); }
          catch (e) { toast(e.message, true); }
        }));
        events.append(card);
        status.textContent = "engedélyre vár…";
        scrollBottom();
      },
      finish() {
        if (!status.textContent || /gondolkodik|engedélyre vár/.test(status.textContent)) status.remove();
        if (bubble.hidden && !events.children.length) addEvent(events, "ev-say", "(nincs válasz)");
      },
    };
  }

  function handleEvent(turn, evt) {
    switch (evt.type) {
      case "delta": turn.delta(evt.text); break;
      case "status": turn.setStatus(evt.text); break;
      case "info": turn.info(evt.text); refreshFilesSoon(); break;
      case "say": turn.say(evt.text); break;
      case "warn": turn.warn(evt.text); break;
      case "ok": turn.ok(evt.text); break;
      case "error": turn.error(evt.text); break;
      case "approval_request": turn.approval(evt); break;
      case "done": if (evt.final) turn.bubble.title = `${evt.provider || ""} · ${evt.model || ""}`; break;
      default: break;
    }
  }

  let refreshTimer = null;
  function refreshFilesSoon() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => { loadDir(state.dir); }, 350);
  }

  async function send(ev) {
    if (ev) ev.preventDefault();
    if (state.busy) return;
    if (!state.snap.providers.length) { toast("A chathez indíts helyi AI-modellt."); return; }
    const text = el.chatInput.value.trim();
    if (!text) return;
    state.busy = true;
    updateBusyUI();
    el.chatInput.value = "";
    addUserMessage(text);
    try {
      await selectCurrent();
    } catch (e) {
      createAssistantTurn().error(e.message);
      state.busy = false;
      updateBusyUI();
      return;
    }
    const turn = createAssistantTurn();
    let res;
    try {
      res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-MC-Token": token },
        body: JSON.stringify({ message: text }),
      });
    } catch (e) {
      turn.error("Kapcsolódási hiba a helyi szerverhez: " + e.message);
      state.busy = false; updateBusyUI(); turn.finish();
      return;
    }
    if (!res.ok || !res.body) {
      let msg = "HTTP " + res.status;
      try { msg = (await res.json()).error || msg; } catch (_) { /* ignore */ }
      turn.error(msg);
      state.busy = false; updateBusyUI(); turn.finish();
      return;
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const raw = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          for (const line of raw.split("\n")) {
            if (!line.startsWith("data:")) continue;
            let evt;
            try { evt = JSON.parse(line.slice(5).trim()); } catch (_) { continue; }
            handleEvent(turn, evt);
          }
        }
      }
    } catch (e) {
      turn.error("A kapcsolat megszakadt: " + e.message);
    }
    state.busy = false;
    updateBusyUI();
    turn.finish();
    refreshFilesSoon();
  }

  async function newChat() {
    if (state.busy) { toast("Előbb várd meg az aktuális választ.", true); return; }
    try {
      const r = await api("/api/reset", { method: "POST", body: "{}" });
      if (!r.ok) { toast(r.error || "Nem sikerült", true); return; }
      el.chatLog.innerHTML = "";
      addWelcome();
      pollRun();
    } catch (e) { toast(e.message, true); }
  }

  /* ---------- fájlpanel ---------- */
  function fmtSize(n) { return n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB"; }

  function renderCrumbs(path) {
    const parts = path === "." ? [] : path.split("/");
    const bits = [`<button type="button" data-path=".">munkakönyvtár</button>`];
    let acc = "";
    for (const part of parts) {
      acc = acc ? acc + "/" + part : part;
      bits.push(` / <button type="button" data-path="${esc(acc)}">${esc(part)}</button>`);
    }
    el.filesPath.innerHTML = bits.join("");
    el.filesPath.querySelectorAll("button").forEach((b) => b.addEventListener("click", () => loadDir(b.dataset.path)));
  }

  const targets = $("#targets"), startButton = $("#run-start");
  let projects = [], scanId = 0, running = false, pollTimer, runVisible = false;

  function chooseProject() {
    const item = projects[Number(targets.value)];
    startButton.disabled = !item || (item.argv.length && (running || state.mode === "readonly"));
    $("#run-command").textContent = item ? (item.argv.length
      ? item.cwd + " › " + item.argv.map(a => JSON.stringify(a)).join(" ")
      : "HTML • élő előnézet") : "";
    $("#run-warning").hidden = !item?.argv.length;
    if (item?.argv.length && state.mode === "readonly") {
      $("#run-command").textContent += " • Csak olvasás módban tiltva.";
    }
  }

  async function scanProjects(preferred = "") {
    const id = ++scanId;
    const dir = state.dir;
    projects = [];
    targets.replaceChildren();
    chooseProject();
    $("#scan-note").textContent = "Indítófájl keresése…";
    try {
      const result = await api("/api/projects?path=" + encodeURIComponent(dir));
      if (id !== scanId || dir !== state.dir) return;
      projects = result.items;
      projects.forEach((p, i) => targets.add(new Option((i ? "" : "★ ") + p.path + " · " + p.label, i)));
      const pick = projects.findIndex(p => p.path === preferred);
      if (pick >= 0) targets.selectedIndex = pick;
      $("#scan-note").textContent = [projects.length
        ? "★ Javasolt indítás • " + projects.length + " találat"
        : "Nincs indítófájl. Nyiss projektmappát vagy adj meg minicode.run.json fájlt.",
        ...result.warnings].join(" ");
      chooseProject();
    } catch (e) { if (id === scanId) $("#scan-note").textContent = e.message; }
  }

  function showRunner(show) {
    if (!show && !$("#native-stage").hidden) runAction({action:"detach"}).then(displayRun).catch(e => toast(e.message,true));
    runVisible = show;
    layout.classList.toggle("running-view", show);
    $("#console").hidden = !show;
    $("#run-tab").setAttribute("aria-pressed", String(show));
    if (show) {
      closePreview();
      $("#browse").setAttribute("aria-pressed", "false");
      pollRun();
    }
  }

  function displayRun(info) {
    running = info.running;
    $("#run-tab").textContent = running ? "● Futás" : "Futtatás";
    $("#dock").disabled = !running;
    $("#dock").textContent = info.docked ? "Külön ablak" : "Ablak beágyazása";
    $("#native-stage").hidden = !info.docked;
    $("#run-stop").disabled = !running;
    $("#run-input").hidden = !running;
    $("#run-status").textContent = info.entry ? info.entry + (running ? " • Fut" : " • Kilépési kód: " + info.code) : "Nincs futó program";
    const log = $("#run-log");
    if (log.textContent !== info.output) {
      const follow = log.scrollTop + log.clientHeight >= log.scrollHeight - 30;
      log.textContent = info.output;
      if (follow) log.scrollTop = log.scrollHeight;
    }
    chooseProject();
  }

  async function pollRun() {
    clearTimeout(pollTimer);
    try { displayRun(await api("/api/run")); }
    catch (e) { $("#run-status").textContent = e.message; }
    clearTimeout(pollTimer);
    if (running) pollTimer = setTimeout(pollRun, 650);
  }

  const runAction = data => api("/api/run", {method:"POST", body:JSON.stringify(data)});
  $("#run-tab").onclick = () => { showRunner(true); scanProjects(); };
  $("#rescan").onclick = () => scanProjects();
  targets.onchange = chooseProject;
  startButton.onclick = async () => {
    const item = projects[Number(targets.value)];
    if (!item) return;
    if (!item.argv.length) { showPreview(item.path); return; }
    startButton.disabled = true;
    try {
      displayRun(await runAction({action:"start", item, root:state.root, dir:state.dir}));
      showRunner(true);
    } catch (e) { $("#run-status").textContent = e.message; chooseProject(); }
  };
  const nativeStage = $("#native-stage");
  function bounds() {
    const r = nativeStage.getBoundingClientRect();
    return [r.left / innerWidth, r.top / innerHeight, r.width / innerWidth, r.height / innerHeight];
  }
  $("#dock").onclick = async () => {
    const attach = nativeStage.hidden;
    nativeStage.hidden = false;
    try {
      displayRun(await runAction({action:attach ? "dock" : "detach", bounds:bounds()}));
    } catch (e) { nativeStage.hidden = true; toast(e.message, true); }
  };
  function fitWindow() {
    if (!nativeStage.hidden && runVisible) runAction({action:"resize", bounds:bounds()}).catch(() => {});
  }
  new ResizeObserver(fitWindow).observe(nativeStage);
  window.addEventListener("scroll", fitWindow, true);
  window.addEventListener("resize", fitWindow);
  $("#run-stop").onclick = async () => {
    try { displayRun(await runAction({action:"stop"})); }
    catch (e) { toast(e.message, true); }
  };
  $("#run-input").onsubmit = async ev => {
    ev.preventDefault();
    try { await runAction({action:"input", line:$("#stdin").value}); $("#stdin").value = ""; }
    catch (e) { toast(e.message, true); }
  };

  async function loadDir(path) {
    try {
      const data = await api("/api/files?path=" + encodeURIComponent(path || "."));
      if (data.error) { el.filesList.innerHTML = `<div class="empty">${esc(data.error)}</div>`; return; }
      state.dir = data.path || ".";
      if (runVisible) scanProjects();
      renderCrumbs(state.dir);
      const items = [];
      if (state.dir !== ".") {
        const parent = state.dir.split("/").slice(0, -1).join("/") || ".";
        items.push(`<button type="button" class="file-item dir" data-dir="${esc(parent)}"><span>.. (vissza)</span></button>`);
      }
      for (const e of data.entries) {
        if (e.dir) items.push(`<button type="button" class="file-item dir" data-dir="${esc(e.path)}"><span>▸ ${esc(e.name)}/</span></button>`);
        else items.push(`<button type="button" class="file-item" data-file="${esc(e.path)}"><span>${esc(e.name)}</span><span class="size">${fmtSize(e.size)}</span></button>`);
      }
      el.filesList.innerHTML = items.length ? items.join("") : '<div class="empty">Ez a mappa üres.</div>';
      el.filesList.querySelectorAll("[data-file]").forEach((file) => {
        const path = file.dataset.file;
        const html = /\.html?$/i.test(path);
        if (!html && !/\.(py|csproj|fsproj|vbproj|js|mjs|cjs|ts|java|jar|go|cs|php|rb|lua|dart|fsx|jl|r|pl|swift)$|(?:^|\/)(package\.json|cargo\.toml|pyproject\.toml|minicode\.run\.json)$/i.test(path)) return;
        const row = document.createElement("div");
        row.className = "game-row";
        const play = document.createElement("button");
        play.className = "btn small play";
        play.textContent = html ? "▷ Indítás" : "▷ Futtatás";
        play.title = file.dataset.file;
        play.onclick = () => {
          if (html) showPreview(path);
          else { showRunner(true); scanProjects(path); }
        };
        file.replaceWith(row);
        row.append(file, play);
      });
      el.filesList.querySelectorAll("[data-dir]").forEach((b) => b.addEventListener("click", () => { loadDir(b.dataset.dir); }));
      el.filesList.querySelectorAll("[data-file]").forEach((b) => b.addEventListener("click", () => openFile(b.dataset.file)));
    } catch (e) {
      el.filesList.innerHTML = `<div class="empty">${esc(e.message)}</div>`;
    }
  }

  const layout = $(".layout"), stage = $("#stage"), frame = $("#stage iframe");
  let selected = "", generation = 0, timer;
  function closePreview() {
    generation++;
    clearTimeout(timer);
    frame.removeAttribute("src");
    stage.hidden = true;
    layout.classList.remove("previewing", "expanded");
    $("#expand").textContent = "Nagyítás";
    $("#browse").setAttribute("aria-pressed", "true");
    $("#preview").setAttribute("aria-pressed", "false");
  }

  async function showPreview(path) {
    showRunner(false);
    const id = ++generation;
    clearTimeout(timer);
    selected = path;
    stage.hidden = false;
    layout.classList.add("previewing");
    $("#browse").setAttribute("aria-pressed", "false");
    $("#preview").setAttribute("aria-pressed", "true");
    $("#entry").textContent = path;
    const status = $("#preview-status");
    async function check(force) {
      if (id !== generation) return;
      if (force || ($("#live").checked && !document.hidden)) {
        try {
          const info = await api("/api/preview?path=" + encodeURIComponent(path));
          if (id !== generation) return;
          if (info.error) throw new Error(info.error);
          if (force || info.changed || !status.hidden || frame.getAttribute("src") !== info.url) {
            frame.src = info.url;
          }
          status.hidden = true;
        } catch (err) {
          if (id !== generation) return;
          status.textContent = err.message;
          status.hidden = false;
        }
      }
      timer = setTimeout(() => check(false), 1200);
    }
    await check(true);
    if (id === generation && matchMedia("(max-width:740px)").matches) stage.scrollIntoView();
  }
  $("#browse").onclick = () => { showRunner(false); closePreview(); };
  $("#preview").onclick = () => {
    if (!stage.hidden) return;
    const files = [...el.filesList.querySelectorAll("[data-file]")].map(b => b.dataset.file)
      .filter(path => /\.html?$/i.test(path));
    const path = files.includes(selected) ? selected : files.find(p => /(^|\/)index\.html?$/i.test(p))
      || (files.length === 1 && files[0]);
    if (path) showPreview(path);
    else toast("Nyisd meg a játék mappáját, majd a HTML-fájl mellett kattints az Indítás gombra.");
  };
  $("#restart").onclick = () => showPreview(selected);
  $("#expand").onclick = () => {
    $("#expand").textContent = layout.classList.toggle("expanded") ? "Kicsinyítés" : "Nagyítás";
  };

  async function openFile(path) {
    if (/\.html?$/i.test(path)) selected = path;
    try {
      const data = await api("/api/file?path=" + encodeURIComponent(path));
      if (data.error) { toast(data.error, true); return; }
      el.fileViewName.textContent = data.path + (data.truncated ? " (részlet)" : "");
      el.fileViewContent.textContent = data.content;
      el.fileView.hidden = false;
    } catch (e) { toast(e.message, true); }
  }

  function refreshFiles() {
    loadDir(state.dir);
    if (!el.fileView.hidden && el.fileViewName.textContent) {
      const p = el.fileViewName.textContent.replace(/ \(részlet\)$/, "");
      api("/api/file?path=" + encodeURIComponent(p)).then((d) => {
        if (!d.error) el.fileViewContent.textContent = d.content;
      }).catch(() => {});
    }
  }

  /* ---------- események ---------- */
  async function saveInstructions() {
    try {
      const text = document.getElementById("instructions").value;
      applySnapshot(await api("/api/instructions", { method: "POST", body: JSON.stringify({ text }) }));
      toast("Utasítások elmentve.");
    } catch (e) { toast(e.message, true); }
  }

  function bind() {
    $("#refresh-local").onclick = async () => {
      try {
        $("#refresh-local").disabled = true;
        const snap = await api("/api/local", {method:"POST", body:"{}"});
        el.provider.replaceChildren();
        applySnapshot(snap);
        toast("Helyi kiszolgálók: " + snap.providers.length);
      } catch (e) { toast(e.message, true); }
      finally { $("#refresh-local").disabled = false; }
    };
    document.getElementById("save-instructions").addEventListener("click", saveInstructions);
    el.provider.addEventListener("change", () => { syncProviderUI(true); });
    el.model.addEventListener("change", () => { selectCurrent().catch(() => {}); });
    el.saveKey.addEventListener("click", () => saveKey(false));
    el.clearKey.addEventListener("click", () => saveKey(true));
    el.useProvider.addEventListener("click", async () => {
      try { await selectCurrent(); toast("Kiválasztva: " + (providerById(el.provider.value) || {}).label); }
      catch (e) { toast(e.message, true); }
    });
    el.apiKey.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); saveKey(false); } });

    el.modeSeg.addEventListener("click", async (e) => {
      const btn = e.target.closest("button[data-mode]");
      if (!btn) return;
      state.mode = btn.dataset.mode;
      renderMode();
      try { await selectCurrent(); } catch (err) { toast(err.message, true); }
    });
    el.newChat.addEventListener("click", newChat);

    el.chatForm.addEventListener("submit", send);
    el.chatInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
    });
    el.filesRefresh.addEventListener("click", refreshFiles);
    el.fileViewClose.addEventListener("click", () => { el.fileView.hidden = true; });
    el.pickFolder.addEventListener("click", pickFolder);
    el.filesPick.addEventListener("click", pickFolder);
    el.rootApply.addEventListener("click", applyRootFromInput);
    el.rootInput.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); applyRootFromInput(); } });
  }

  async function init() {
    if (!token) {
      el.warning.hidden = false;
      return;
    }
    bind();
    try {
      const snap = await api("/api/state");
      document.getElementById("instructions").value = snap.instructions || "";
      applySnapshot(snap);
      renderToolsAndCatalog();
      addWelcome();
      pollRun();
      loadDir(".");
    } catch (e) {
      el.chatLog.innerHTML = `<div class="ev ev-error">Nem tudom betölteni az állapotot: ${esc(e.message)}</div>`;
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
