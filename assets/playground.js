/* MiniCode böngészős demó: virtuális munkakönyvtár + agent-ciklus OpenAI-kompatibilis API-val.
   Minden a látogató böngészőjében fut; a kulcs csak a választott szolgáltatóhoz megy. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const SETTINGS_KEY = "minicode.web.settings.v1";
  const KEY_LOCAL = "minicode.web.key.v1";
  const KEY_SESSION = "minicode.web.key.session.v1";
  const FILES_KEY = "minicode.web.files.v1";
  const MAX_STEPS = 8;
  const CONTEXT_CHAR_BUDGET = 90_000;

  /* A szolgáltatók a közös katalógusból jönnek (assets/catalog.js → window.MINICODE_CATALOG),
     amelyet a build/gen_catalog.py generál a forrásrepó data/*.json fájljaiból.
     Mind a 82 használható (OpenAI-kompatibilis) szolgáltató választható, plusz az „Egyéni”. */
  const TIERS = [
    ["permanent", "Állandóan ingyenes"],
    ["renewable", "Megújuló kreditek"],
    ["trial", "Egyszeri próba (trial)"],
  ];

  function buildProviders() {
    const catalog = (window.MINICODE_CATALOG && Array.isArray(window.MINICODE_CATALOG.providers)) ? window.MINICODE_CATALOG.providers : [];
    const list = catalog
      .filter((e) => e && e.usable && e.base_url)
      .map((e) => ({
        id: e.id,
        label: e.label || e.id,
        base: e.base_url,
        model: e.default_model || (Array.isArray(e.models) && e.models[0]) || "",
        models: Array.isArray(e.models) ? e.models.slice() : [],
        keyUrl: e.key_url || "",
        env: e.env || "",
        keyless: Boolean(e.keyless),
        tier: e.tier || "trial",
      }));
    if (!list.length) {
      // ha a katalógus valamiért nem töltődött be, a demó akkor is működjön a legnépszerűbbel
      list.push({
        id: "groq", label: "Groq", base: "https://api.groq.com/openai/v1",
        model: "openai/gpt-oss-120b", models: ["openai/gpt-oss-120b"],
        keyUrl: "https://console.groq.com/keys", env: "GROQ_API_KEY", keyless: false, tier: "permanent",
      });
    }
    list.push({ id: "custom", label: "Egyéni (OpenAI-kompatibilis)", base: "", model: "", models: [], keyUrl: "", env: "MINICODE_API_KEY", keyless: false, tier: "custom" });
    return list;
  }
  const PROVIDERS = buildProviders();
  // régi (hardcode-olt) szolgáltató-azonosítók átképezése az új katalógus-azonosítókra
  const LEGACY_IDS = { google: "google-ai-studio", zai: "z-ai", nvidia: "nvidia-nim", ovh: "ovh-ai-endpoints" };

  const DEFAULT_FILES = {
    "README.md":
      "# MiniCode virtuális műhely\n\n" +
      "Ez egy minta munkakönyvtár a MiniCode böngészős demójához.\n" +
      "A fájlok a böngésződ tárhelyén élnek, a gépeden semmi nem változik.\n\n" +
      "## Ötletek, mit kérj\n" +
      "- Írj egy Python snake játékot!\n" +
      "- Készíts egy kávézó landing page-et (index.html, style.css)\n" +
      "- Keress rá, hol szerepel az 'alma' szó a fájlokban\n",
    "src/greeter.py":
      '"""Kis példamodul a virtuális munkakönyvtárból."""\n\n\n' +
      'def greet(name: str) -> str:\n' +
      '    return f"Szia, {name}! Üdv a MiniCode műhelyében."\n\n\n' +
      'if __name__ == "__main__":\n' +
      '    for nev in ("Anna", "Béla", "Csilla"):\n' +
      '        print(greet(nev))\n',
    "notes.txt": "Bevásárlólista:\n- alma\n- kenyér\n- tej\n\nEmlékeztető: a demo fájljai virtuálisak.\n",
  };

  const TOOLS = [
    {
      type: "function",
      function: {
        name: "list_files",
        description: "Kilistázza a virtuális munkakönyvtár fájljait és mappáit.",
        parameters: { type: "object", properties: { path: { type: "string", description: "Könyvtár (alap: '.')" }, max_depth: { type: "integer", description: "Mélység (alap: 2, max: 5)" } } },
      },
    },
    {
      type: "function",
      function: {
        name: "read_file",
        description: "Beolvassa egy fájl tartalmát sorszámozva.",
        parameters: { type: "object", properties: { path: { type: "string" }, start_line: { type: "integer" }, end_line: { type: "integer" } }, required: ["path"] },
      },
    },
    {
      type: "function",
      function: {
        name: "write_file",
        description: "Létrehoz vagy felülír egy fájlt a teljes tartalommal.",
        parameters: { type: "object", properties: { path: { type: "string" }, content: { type: "string" } }, required: ["path", "content"] },
      },
    },
    {
      type: "function",
      function: {
        name: "edit_file",
        description: "Kicserél egy pontos szövegrészt a fájlban. Az old_text-nek pontosan egyszer kell szerepelnie (különben hiba).",
        parameters: { type: "object", properties: { path: { type: "string" }, old_text: { type: "string" }, new_text: { type: "string" }, replace_all: { type: "boolean" } }, required: ["path", "old_text", "new_text"] },
      },
    },
    {
      type: "function",
      function: {
        name: "search_files",
        description: "Reguláris kifejezéssel keres szöveget a fájlokban.",
        parameters: { type: "object", properties: { pattern: { type: "string" }, path: { type: "string" }, glob: { type: "string", description: "Fájlnév szűrő, pl. '*.py'" } }, required: ["pattern"] },
      },
    },
  ];

  const SYSTEM_PROMPT =
    "You are MiniCode, a pragmatic coding agent running in a browser demo with a VIRTUAL workspace.\n\n" +
    "How to work:\n" +
    "- Files live only in a virtual in-browser workspace; there is no shell, so never claim to run commands or tests. You may say that running something is only possible in the real terminal version.\n" +
    "- Inspect with list_files / read_file / search_files before changing files.\n" +
    "- Use write_file for new files and edit_file for targeted changes to existing files. Keep code complete and runnable; avoid placeholders.\n" +
    "- Paths are relative to the workspace root (e.g. 'index.html', 'src/app.py'). Stay inside the workspace.\n" +
    "- After changing files, you may re-read them to check the result, then give a short, concrete summary in Hungarian: what you wrote, where, and how to try it.\n" +
    "- Reply in Hungarian unless the user writes in another language. Keep answers concise; use fenced code blocks for code.\n" +
    "- Never ask for or print API keys.\n";

  const state = {
    files: {},
    history: [],
    busy: false,
    abort: null,
    ui: {},
  };

  const el = {};
  let streamQueue = Promise.resolve();

  /* ---------- segédfüggvények ---------- */
  function esc(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function byteSize(text) {
    try { return new TextEncoder().encode(text).length; } catch (_) { return text.length; }
  }
  function clip(text, limit = 8000) {
    text = String(text);
    if (text.length <= limit) return text;
    return text.slice(0, limit) + `\n… [lerövidítve: ${text.length - limit} karakter maradt ki]`;
  }
  function short(text, limit = 220) {
    text = String(text || "").trim();
    return text.length > limit ? text.slice(0, limit) + "…" : text;
  }
  function readStore(storage, key) {
    try { const raw = storage.getItem(key); return raw ? JSON.parse(raw) : null; } catch (_) { return null; }
  }
  function writeStore(storage, key, value) {
    try {
      if (value === null || value === undefined) storage.removeItem(key);
      else storage.setItem(key, JSON.stringify(value));
      return true;
    } catch (_) { return false; }
  }
  function safeStore(storage, key, value) {
    try {
      if (value === null) storage.removeItem(key);
      else storage.setItem(key, value);
    } catch (_) { /* privát mód / betelt tárhely */ }
  }

  /* ---------- virtuális fájlrendszer ---------- */
  function loadFiles() {
    const saved = readStore(localStorage, FILES_KEY);
    if (saved && typeof saved === "object" && !Array.isArray(saved)) {
      const clean = {};
      for (const [k, v] of Object.entries(saved)) {
        if (typeof v === "string") clean[k] = v;
      }
      if (Object.keys(clean).length) return clean;
    }
    return { ...DEFAULT_FILES };
  }
  function saveFiles() {
    if (!writeStore(localStorage, FILES_KEY, state.files)) {
      // ha nem fér el, csak a memóriában marad
    }
  }

  function isIgnored(p) {
    return p.split("/").some((seg) => seg.startsWith("."));
  }

  class ToolError extends Error {}
  function fail(message) { throw new ToolError(message); }

  function normPath(input, forWrite = false) {
    if (typeof input !== "string" || !input.trim()) fail("üres útvonal");
    let p = input.replace(/\\/g, "/").trim();
    p = p.replace(/^(\.\/)+/, "").replace(/^\/+/, "");
    const parts = [];
    for (const seg of p.split("/")) {
      if (!seg || seg === ".") continue;
      if (seg === "..") {
        if (!parts.length) fail(`az útvonal a munkakönyvtáron kívülre mutat: ${input}`);
        parts.pop();
        continue;
      }
      if (seg.includes("\0")) fail("érvénytelen útvonal");
      parts.push(seg);
    }
    if (forWrite && parts[0] === ".git") fail("a .git mappában nem módosítok fájlt");
    return parts.join("/");
  }

  function dirOf(path) { const i = path.lastIndexOf("/"); return i < 0 ? "" : path.slice(0, i); }

  function vfsList(base, maxDepth) {
    const depth = Math.max(1, Math.min(parseInt(maxDepth, 10) || 2, 5));
    const dirs = new Set();
    const files = [];
    for (const f of Object.keys(state.files)) {
      if (base && !f.startsWith(base + "/")) continue;
      const rel = base ? f.slice(base.length + 1) : f;
      const segs = rel.split("/");
      const dirDepth = segs.length - 1;
      for (let i = 1; i <= Math.min(dirDepth, depth); i++) {
        dirs.add((base ? base + "/" : "") + segs.slice(0, i).join("/") + "/");
      }
      if (dirDepth <= depth) files.push(f);
    }
    const entries = [...dirs, ...files].sort((a, b) => a.localeCompare(b, "hu"));
    return entries;
  }

  function toolsForVfs() {
    return {
      list_files(args) {
        let base = normPath(args.path == null ? "." : String(args.path));
        if (base && !Object.keys(state.files).some((f) => f.startsWith(base + "/"))) {
          fail(`nincs ilyen könyvtár: ${args.path}`);
        }
        const entries = vfsList(base, args.max_depth);
        if (!entries.length) return { ok: true, out: "(üres)" };
        return { ok: true, out: entries.slice(0, 200).join("\n") + (entries.length > 200 ? "\n… (több elem)" : "") };
      },
      read_file(args) {
        const path = normPath(String(args.path || ""));
        if (!(path in state.files)) fail(`nincs ilyen fájl: ${args.path}`);
        const lines = state.files[path].split("\n");
        const total = lines.length;
        let start = Math.max(1, parseInt(args.start_line, 10) || 1);
        if (start > total) return { ok: true, out: `(a fájlnak csak ${total} sora van)` };
        let end = Math.min(total, parseInt(args.end_line, 10) || total);
        if (end < start) end = start;
        const shown = lines.slice(start - 1, Math.min(end, start - 1 + 300));
        const last = start + shown.length - 1;
        let out = `[${path} – ${start}-${last}. sor a ${total}-ból]\n`;
        out += shown.map((l, i) => String(start + i).padStart(5) + "| " + l).join("\n");
        if (last < end) out += `\n… [folytatás a ${last + 1}. sortól: read_file(start_line=${last + 1})]`;
        return { ok: true, out };
      },
      write_file(args) {
        const path = normPath(String(args.path || ""), true);
        if (!path) fail("üres útvonal");
        if (typeof args.content !== "string") fail("a 'content' kötelező és szöveg kell legyen");
        if (Object.keys(state.files).some((f) => f.startsWith(path + "/"))) fail(`ez egy könyvtár: ${args.path}`);
        const existed = path in state.files;
        state.files[path] = args.content;
        saveFiles();
        refreshFiles();
        const lines = args.content === "" ? 0 : args.content.split("\n").length;
        return { ok: true, out: `${existed ? "Felülírva" : "Létrehozva"}: ${path} (${lines} sor, ${args.content.length} karakter)` };
      },
      edit_file(args) {
        const path = normPath(String(args.path || ""), true);
        if (!(path in state.files)) fail(`nincs ilyen fájl: ${args.path}`);
        const oldText = args.old_text, newText = args.new_text;
        if (typeof oldText !== "string" || !oldText) fail("az 'old_text' kötelező és nem üres szöveg kell legyen");
        if (typeof newText !== "string") fail("a 'new_text' kötelező és szöveg kell legyen");
        const text = state.files[path];
        const count = text.split(oldText).length - 1;
        if (count === 0) fail("az old_text nem található a fájlban (pontos egyezés kell, beleértve az indentálást)");
        if (count > 1 && !args.replace_all) {
          fail(`az old_text ${count} helyen szerepel; add meg pontosabban (több környező sor), vagy állítsd a replace_all-t true-ra`);
        }
        state.files[path] = args.replace_all ? text.split(oldText).join(newText) : text.replace(oldText, newText);
        saveFiles();
        refreshFiles();
        return { ok: true, out: `Szerkesztve: ${path} (${args.replace_all ? count : 1} csere)` };
      },
      search_files(args) {
        const pattern = String(args.pattern || "");
        let regex;
        try { regex = new RegExp(pattern); } catch (e) { fail(`hibás regex: ${e.message}`); }
        const base = normPath(args.path == null ? "." : String(args.path));
        const glob = String(args.glob || "*");
        const globRe = new RegExp("^" + glob.replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".") + "$");
        const matches = [];
        let scanned = 0;
        for (const [path, text] of Object.entries(state.files)) {
          if (base && path !== base && !path.startsWith(base + "/")) continue;
          const name = path.split("/").pop();
          if (!globRe.test(name)) continue;
          scanned++;
          const lines = text.split("\n");
          for (let i = 0; i < lines.length; i++) {
            if (regex.test(lines[i])) {
              matches.push(`${path}:${i + 1}: ${short(lines[i].trim(), 200)}`);
              if (matches.length >= 40) break;
            }
          }
          if (matches.length >= 40) break;
        }
        if (!matches.length) return { ok: true, out: `Nincs találat (${scanned} fájl átnézve).` };
        return { ok: true, out: matches.join("\n") + (matches.length >= 40 ? "\n… [csak az első 40 találat]" : "") };
      },
    };
  }

  function runTool(name, args) {
    const table = toolsForVfs();
    if (!(name in table)) return { ok: false, out: `Hiba: ismeretlen eszköz ebben a demóban: ${name} (a run_command csak a terminálos változatban érhető el)` };
    if (args === null || typeof args !== "object" || Array.isArray(args)) {
      return { ok: false, out: "Hiba: az argumentumok nem JSON objektumok." };
    }
    try {
      return table[name](args);
    } catch (e) {
      if (e instanceof ToolError) return { ok: false, out: "Hiba: " + e.message };
      return { ok: false, out: `Hiba: ${e && e.message ? e.message : e}` };
    }
  }

  /* ---------- markdown (biztonságos, saját) ---------- */
  function renderMarkdown(raw) {
    let text = String(raw || "").replace(/\r\n/g, "\n");
    // lezáratlan kódblokk a streamelés közben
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
    let html = "";
    let para = [];
    let list = null;
    const flushPara = () => {
      if (para.length) { html += "<p>" + para.map(inline).join("<br>") + "</p>"; para = []; }
    };
    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };
    for (const rawLine of lines) {
      const line = rawLine.replace(/\s+$/, "");
      const ph = line.trim().match(/^\u0000CODE(\d+)\u0000$/);
      if (ph) { flushPara(); closeList(); html += codeBlocks[Number(ph[1])] || ""; continue; }
      if (!line.trim()) { flushPara(); closeList(); continue; }
      const h = line.match(/^(#{1,4})\s+(.*)$/);
      if (h) { flushPara(); closeList(); html += "<h3>" + inline(h[2]) + "</h3>"; continue; }
      const ul = line.match(/^\s*[-*]\s+(.*)$/);
      if (ul) {
        flushPara();
        if (list !== "ul") { closeList(); html += "<ul>"; list = "ul"; }
        html += "<li>" + inline(ul[1]) + "</li>";
        continue;
      }
      const ol = line.match(/^\s*\d+[.)]\s+(.*)$/);
      if (ol) {
        flushPara();
        if (list !== "ol") { closeList(); html += "<ol>"; list = "ol"; }
        html += "<li>" + inline(ol[1]) + "</li>";
        continue;
      }
      closeList();
      para.push(line);
    }
    flushPara();
    closeList();
    return html;
  }

  /* ---------- beállítások ---------- */
  function providerById(id) { return PROVIDERS.find((p) => p.id === id) || PROVIDERS[0]; }

  function buildProviderOptions() {
    const groups = new Map(TIERS.map(([key]) => [key, []]));
    for (const p of PROVIDERS) if (groups.has(p.tier)) groups.get(p.tier).push(p);
    let html = "";
    for (const [tier, label] of TIERS) {
      const items = groups.get(tier);
      if (!items.length) continue;
      html += `<optgroup label="${esc(label)} (${items.length})">` +
        items.map((p) => `<option value="${esc(p.id)}">${esc(p.label)}${p.keyless ? " · kulcs nélkül" : ""}</option>`).join("") +
        "</optgroup>";
    }
    const custom = PROVIDERS.find((p) => p.id === "custom");
    if (custom) html += `<optgroup label="Saját szolgáltató"><option value="custom">${esc(custom.label)}</option></optgroup>`;
    return html;
  }

  function loadSettings() {
    const s = readStore(localStorage, SETTINGS_KEY) || {};
    const savedId = LEGACY_IDS[s.provider] || s.provider;
    const provider = providerById(savedId);
    el.provider.value = provider.id;
    // ha a mentett modell a régi (átnevezett) szolgáltatóhoz tartozott, inkább az új alapértelmezett modellt használjuk
    const keepModel = s.provider === provider.id;
    el.model.value = (keepModel && s.model) || provider.model;
    el.baseUrl.value = s.base || "";
    el.remember.checked = Boolean(s.remember);
    el.instructions.value = s.instructions || "";
    const key = s.remember ? (localStorage.getItem(KEY_LOCAL) || "") : (sessionStorage.getItem(KEY_SESSION) || "");
    el.apiKey.value = key;
    syncProviderUI(false);
    updateKeyState();
  }

  function syncProviderUI(resetModel) {
    const p = providerById(el.provider.value);
    const custom = p.id === "custom";
    el.baseRow.hidden = !custom;
    el.modelList.innerHTML = p.models.map((m) => `<option value="${esc(m)}"></option>`).join("");
    if (resetModel) el.model.value = p.model;
    el.model.placeholder = custom ? "pl. llama-3.3-70b" : (p.model || "model-id (a listában nincs megadva)");
    el.baseUrl.placeholder = "https://pelda.hu/v1";
    el.keyHelp.hidden = false;
    const keyLink = p.keyUrl ? `<a href="${esc(p.keyUrl)}" target="_blank" rel="noopener">${esc(p.keyUrl.replace(/^https?:\/\//, ""))}</a>` : "";
    if (custom) {
      el.keyHelp.textContent = "Add meg a saját OpenAI-kompatibilis szolgáltatód base URL-jét és kulcsát.";
    } else if (p.keyless) {
      el.keyHelp.innerHTML = `Ez a szolgáltató <strong>kulcs nélkül is használható</strong> (regisztráció nélkül) – hagyd üresen a kulcsmezőt, és már küldhetsz is feladatot. ${keyLink}${keyLink ? " · " : ""}a terminálban a környezeti változó neve: <code>${esc(p.env)}</code>`;
    } else {
      el.keyHelp.innerHTML = `Ingyenes kulcs: ${keyLink} · a terminálban a környezeti változó neve: <code>${esc(p.env)}</code>`;
    }
  }

  function currentKey() { return el.apiKey.value.trim(); }

  function updateKeyState() {
    const p = providerById(el.provider.value);
    const key = currentKey();
    let cls = "key-state", msg;
    if (!key && p.keyless) {
      cls += " ok";
      msg = "Ez a szolgáltató kulcs nélkül is használható – így is küldhetsz feladatot. Ha van ingyenes kulcsod, beírhatod (gyorsabb lehet).";
    } else if (!key) {
      cls += " warn";
      msg = "Nincs API-kulcs megadva. Szerezz egyet ingyen" + (p.keyUrl
        ? `: <a href="${esc(p.keyUrl)}" target="_blank" rel="noopener">${esc(p.keyUrl.replace(/^https?:\/\//, ""))}</a>`
        : ".") + " – utána írd be ide, és már küldhetsz is feladatot.";
    } else if (el.remember.checked && localStorage.getItem(KEY_LOCAL) === key) {
      cls += " ok";
      msg = "A kulcs el van mentve ebben a böngészőben (localStorage). Csak a szolgáltatónak küldjük el.";
    } else if (!el.remember.checked && sessionStorage.getItem(KEY_SESSION) === key) {
      cls += " ok";
      msg = "A kulcs csak erre a lapra érvényes (a lap bezárásáig).";
    } else {
      cls += " ok";
      msg = "A kulcs be van írva, de még nincs elmentve – a Küldéssel így is használható.";
    }
    el.keyState.className = cls;
    el.keyState.innerHTML = msg;
  }

  function saveSettings() {
    const p = providerById(el.provider.value);
    const remember = el.remember.checked;
    const key = currentKey();
    const ok = writeStore(localStorage, SETTINGS_KEY, {
      provider: p.id,
      model: el.model.value.trim() || p.model,
      base: el.baseUrl.value.trim(),
      remember,
      instructions: el.instructions.value.trim(),
    });
    if (remember && key) {
      safeStore(localStorage, KEY_LOCAL, key);
      safeStore(sessionStorage, KEY_SESSION, null);
    } else if (key) {
      safeStore(sessionStorage, KEY_SESSION, key);
      safeStore(localStorage, KEY_LOCAL, null);
    } else {
      safeStore(localStorage, KEY_LOCAL, null);
      safeStore(sessionStorage, KEY_SESSION, null);
    }
    if (!ok) { addError("A böngésző tárhelye nem írható (privát mód?). A beállítások csak addig élnek, amíg nyitva van a lap."); }
    updateKeyState();
  }

  function collectConnection() {
    const p = providerById(el.provider.value);
    const model = el.model.value.trim();
    const base = (p.id === "custom" ? el.baseUrl.value.trim() : p.base).replace(/\/+$/, "");
    const key = currentKey();
    const remember = el.remember.checked;
    // a beállításokat mindig elmentjük küldéskor (a kulcs a "Megjegyzem" szerint)
    if (base && model) saveSettings();
    return { provider: p, model, base, key, remember };
  }

  /* ---------- LLM hívás ---------- */
  class ApiError extends Error {
    constructor(message, status) { super(message); this.status = status || 0; this.name = "ApiError"; }
  }

  function errorFromBody(raw) {
    try {
      const obj = JSON.parse(raw);
      const err = obj && obj.error ? obj.error : obj;
      if (err && typeof err === "object") return short(err.message || err.detail || JSON.stringify(err), 300);
      return short(String(err), 300);
    } catch (_) {
      return short(raw || "ismeretlen hiba", 300);
    }
  }

  async function requestChat(conn, messages, onDelta, onAttempt) {
    const controller = new AbortController();
    state.abort = controller;
    const timer = setTimeout(() => controller.abort("timeout"), 150_000);
    const headers = { "Content-Type": "application/json" };
    if (conn.key) headers["Authorization"] = "Bearer " + conn.key;
    if (conn.provider.id === "openrouter") headers["X-Title"] = "MiniCode web demo";
    const body = { model: conn.model, messages, tools: TOOLS, tool_choice: "auto", stream: true };
    try {
      let res;
      try {
        res = await fetch(conn.base + "/chat/completions", { method: "POST", headers, body: JSON.stringify(body), signal: controller.signal });
      } catch (e) {
        if (e && e.name === "AbortError") throw new ApiError("a kérés megszakadt vagy túl sokáig tartott", 0);
        throw new ApiError("CORS", 0);
      }
      if (!res.ok) {
        let raw = "";
        try { raw = await res.text(); } catch (_) { /* nincs törzs */ }
        throw new ApiError(errorFromBody(raw) || res.statusText, res.status);
      }
      if (onAttempt) onAttempt();
      const ctype = (res.headers.get("content-type") || "").toLowerCase();

      if (ctype.includes("application/json") && !ctype.includes("event-stream")) {
        const obj = await res.json();
        if (obj && obj.error) throw new ApiError(errorFromBody(JSON.stringify(obj)), 0);
        const choice = (obj.choices || [])[0] || {};
        const msg = choice.message || {};
        const content = msg.content || "";
        if (content && onDelta) onDelta(content);
        const toolCalls = [];
        for (const tc of msg.tool_calls || []) {
          const fn = tc.function || {};
          if (fn.name) toolCalls.push({ id: tc.id || `call_${toolCalls.length}`, name: fn.name, args: fn.arguments || "{}" });
        }
        return { content, toolCalls, finish: choice.finish_reason || "" };
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";
      let content = "";
      let finish = "";
      const acc = new Map();
      let sawAny = false;

      const handleLine = (line) => {
        line = line.trim();
        if (!line.startsWith("data:")) return;
        const data = line.slice(5).trim();
        if (!data || data === "[DONE]") return;
        let obj;
        try { obj = JSON.parse(data); } catch (_) { return; }
        if (obj && obj.error && !obj.choices) throw new ApiError(errorFromBody(data), 0);
        const choice = (obj && obj.choices && obj.choices[0]) || null;
        if (!choice) return;
        sawAny = true;
        if (choice.finish_reason) finish = choice.finish_reason;
        const delta = choice.delta || {};
        if (delta.content) {
          content += delta.content;
          if (onDelta) onDelta(delta.content);
        }
        for (const tc of delta.tool_calls || []) {
          const idx = Number.isInteger(tc.index) ? tc.index : 0;
          let item = acc.get(idx);
          if (!item) { item = { id: "", name: "", args: "" }; acc.set(idx, item); }
          if (tc.id) item.id = tc.id;
          const fn = tc.function || {};
          if (fn.name && !item.name) item.name = fn.name;
          if (fn.arguments) item.args += fn.arguments;
        }
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let nl;
        while ((nl = buffer.indexOf("\n")) >= 0) {
          handleLine(buffer.slice(0, nl));
          buffer = buffer.slice(nl + 1);
        }
      }
      if (buffer.trim()) handleLine(buffer);
      if (!sawAny && !finish) throw new ApiError("a szolgáltató üres választ adott (talán nem támogatja a streamelt tool-call-t – próbálj másik modellt)", 0);

      const toolCalls = [...acc.entries()].sort((a, b) => a[0] - b[0])
        .map(([idx, item]) => ({ id: item.id || `call_${idx}`, name: item.name, args: item.args || "{}" }))
        .filter((c) => c.name);
      return { content, toolCalls, finish };
    } catch (e) {
      if (e instanceof ApiError) throw e;
      if (e && e.name === "AbortError") throw new ApiError("a kérés megszakadt vagy túl sokáig tartott", 0);
      throw new ApiError(e && e.message ? e.message : String(e), 0);
    } finally {
      clearTimeout(timer);
      state.abort = null;
    }
  }

  function apiErrorText(err, conn) {
    const p = conn.provider;
    const status = err.status;
    if (status === 401 || status === 403) {
      return `<strong>Hibás vagy hiányzó API-kulcs</strong> (HTTP ${status}). Ellenőrizd, hogy a(z) ${esc(p.label)} kulcsát adtad-e meg.` + (p.keyUrl ? ` Kulcs: <a href="${esc(p.keyUrl)}" target="_blank" rel="noopener">${esc(p.keyUrl.replace(/^https?:\/\//, ""))}</a>` : "") + `<br><span style="opacity:.8">Részlet: ${esc(err.message)}</span>`;
    }
    if (status === 429) {
      return `<strong>Elérted a szolgáltató limitjét</strong> (HTTP 429). Várj egy kicsit, vagy válts másik szolgáltatóra/modellre a Beállításokban.<br><span style="opacity:.8">Részlet: ${esc(err.message)}</span>`;
    }
    if (status === 404 || status === 400) {
      return `<strong>A szolgáltató elutasította a kérést</strong> (HTTP ${status}) – gyakran rossz modellnév vagy a modell nem támogatja a tool-call-t. Próbálj másik modellt, pl. a listából.<br><span style="opacity:.8">Részlet: ${esc(err.message)}</span>`;
    }
    if (status >= 500) {
      return `<strong>A szolgáltató szerverhibát adott</strong> (HTTP ${status}). Próbáld újra kicsit később, vagy válts szolgáltatót.<br><span style="opacity:.8">Részlet: ${esc(err.message)}</span>`;
    }
    if (err.message === "CORS") {
      return `<strong>Nem sikerült elérni a(z) ${esc(p.label)} szolgáltatót a böngészőből.</strong> Ennek két fő oka lehet: a szolgáltató nem engedi a böngészőből indított hívásokat (CORS), vagy nincs internetkapcsolat. Próbáld az <strong>OpenRoutert</strong>, a <strong>Groqot</strong> vagy a <strong>Google AI Studio-t</strong>, illetve az „Egyéni” opcióval egy saját/proxy végpontot. A terminálos MiniCode-nál nincs ilyen korlát.`;
    }
    return `<strong>Hiba történt:</strong> ${esc(err.message || String(err))}`;
  }

  /* ---------- chat UI ---------- */
  function scrollChat() { el.chatLog.scrollTop = el.chatLog.scrollHeight; }

  function addUserMessage(text) {
    const wrap = document.createElement("div");
    wrap.className = "msg msg-user";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = text;
    wrap.appendChild(bubble);
    el.chatLog.appendChild(wrap);
    scrollChat();
  }

  function newAssistantShell() {
    const wrap = document.createElement("div");
    wrap.className = "msg msg-assistant";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.hidden = true;
    wrap.appendChild(bubble);
    el.chatLog.appendChild(wrap);
    scrollChat();
    return { wrap, bubble };
  }

  function addToolLine(wrap, name, summary, ok, out) {
    const line = document.createElement("div");
    line.className = "tool-line" + (ok ? "" : " bad");
    const n = document.createElement("span");
    n.className = "t-name";
    n.textContent = name;
    const s = document.createElement("span");
    s.textContent = summary || "";
    const sep = document.createElement("span");
    sep.textContent = "→";
    sep.style.opacity = ".6";
    const r = document.createElement("span");
    r.className = "t-res";
    r.textContent = short(ok ? out : out, 200).replace(/\n/g, " ⏎ ");
    line.append(n, s, sep, r);
    wrap.appendChild(line);
    scrollChat();
  }

  function addError(html) {
    const wrap = document.createElement("div");
    wrap.className = "msg msg-assistant msg-error";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = html;
    wrap.appendChild(bubble);
    el.chatLog.appendChild(wrap);
    scrollChat();
  }

  function addThinking(wrap, text) {
    const t = document.createElement("div");
    t.className = "thinking";
    t.textContent = text;
    wrap.appendChild(t);
    scrollChat();
    return t;
  }

  function setBusy(busy) {
    state.busy = busy;
    el.sendBtn.disabled = busy;
    el.sendBtn.textContent = busy ? "Dolgozik…" : "Küldés";
    el.newChat.disabled = false;
    el.input.disabled = busy;
  }

  function toolSummary(name, args) {
    if (!args || typeof args !== "object") return "";
    if (name === "run_command") return short(String(args.command || ""), 120);
    if (["read_file", "write_file", "edit_file"].includes(name)) return String(args.path || "");
    if (name === "list_files") return String(args.path || ".");
    if (name === "search_files") return `/${args.pattern || ""}/ itt: ${args.path || "."}`;
    return "";
  }

  function trimHistory(history) {
    const msgs = history.slice();
    const size = () => JSON.stringify(msgs).length;
    while (size() > CONTEXT_CHAR_BUDGET && msgs.length > 2) {
      // a legrégebbi egységet dobjuk: user üzenet + az arra adott assistant/tool válaszok
      let end = 1;
      while (end < msgs.length && msgs[end].role !== "user") end++;
      if (end >= msgs.length) end = msgs.length - 1;
      msgs.splice(0, end);
    }
    return msgs;
  }

  async function runAgent(userText) {
    const conn = collectConnection();
    updateKeyState();
    if (!conn.base) { addError("<strong>Hiányzik a Base URL.</strong> Az „Egyéni” szolgáltatónál add meg az OpenAI-kompatibilis végpontot."); el.baseUrl.focus(); return; }
    if (!conn.model) { addError("<strong>Hiányzik a modell neve.</strong> Írd be a Beállításokban."); el.model.focus(); return; }
    if (!conn.provider.keyless && !conn.key) {
      const p = conn.provider;
      addError(`<strong>Előbb adj meg egy API-kulcsot.</strong> Válassz szolgáltatót és szerezz egy ingyenes kulcsot` + (p.keyUrl ? `: <a href="${esc(p.keyUrl)}" target="_blank" rel="noopener">${esc(p.keyUrl.replace(/^https?:\/\//, ""))}</a>` : "") + `, majd írd be a Beállításokban.`);
      el.apiKey.focus();
      return;
    }

    addUserMessage(userText);
    state.history.push({ role: "user", content: userText });
    setBusy(true);

    try {
      for (let step = 0; step < MAX_STEPS; step++) {
        const shell = newAssistantShell();
        const thinking = addThinking(shell.wrap, `gondolkodik… (${conn.provider.label} · ${conn.model})`);
        let text = "";
        let renderPending = false;
        const scheduleRender = () => {
          if (renderPending) return;
          renderPending = true;
          requestAnimationFrame(() => {
            renderPending = false;
            if (!text.trim()) return;
            thinking.remove();
            shell.bubble.hidden = false;
            shell.bubble.innerHTML = renderMarkdown(text);
            scrollChat();
          });
        };

        const custom = el.instructions.value.trim();
        const system = SYSTEM_PROMPT + (custom ? `\nUser's custom instructions:\n${custom}\n` : "");
        const payload = [{ role: "system", content: system }, ...trimHistory(state.history)];
        let result;
        try {
          result = await requestChat(conn, payload, (delta) => {
            text += delta;
            scheduleRender();
          }, () => {
            if (thinking.isConnected) thinking.textContent = `válaszol… (${conn.provider.label} · ${conn.model})`;
          });
        } finally {
          thinking.remove();
        }

        if (text.trim()) {
          shell.bubble.hidden = false;
          shell.bubble.innerHTML = renderMarkdown(text);
          scrollChat();
        }

        const assistantMsg = { role: "assistant", content: result.content || "" };
        if (result.toolCalls.length) {
          assistantMsg.tool_calls = result.toolCalls.map((tc) => ({
            id: tc.id, type: "function", function: { name: tc.name, arguments: tc.args },
          }));
        }
        state.history.push(assistantMsg);

        if (!result.toolCalls.length) {
          if (!text.trim()) {
            addError("A modell üres választ adott. Próbáld újra, vagy válts modellt/szolgáltatót.");
          }
          return;
        }

        for (const call of result.toolCalls) {
          let args = null;
          let res;
          try {
            args = JSON.parse(call.args || "{}");
            res = runTool(call.name, args);
          } catch (e) {
            res = { ok: false, out: `Hiba: a(z) ${call.name} argumentumai nem érvényes JSON (${e.message}).` };
          }
          addToolLine(shell.wrap, call.name, toolSummary(call.name, args), res.ok, res.out);
          state.history.push({ role: "tool", tool_call_id: call.id, content: clip(res.out, 12000) });
        }
      }
      addError("Megálltam: elértem a demó maximális lépésszámát (8). Írd be, hogy „folytasd”, vagy bontsd kisebb feladatokra.");
    } catch (e) {
      if (e instanceof ApiError) addError(apiErrorText(e, conn));
      else addError(`<strong>Váratlan hiba:</strong> ${esc(e && e.message ? e.message : String(e))}`);
    } finally {
      setBusy(false);
      el.input.focus();
    }
  }

  function submitPrompt(text) {
    text = String(text || "").trim();
    if (!text || state.busy) return;
    el.input.value = "";
    autosize();
    streamQueue = streamQueue.then(() => runAgent(text)).catch(() => {});
  }

  function newChat() {
    if (state.abort) { try { state.abort.abort(); } catch (_) { /* ignore */ } }
    state.history = [];
    el.chatLog.innerHTML = "";
    const wrap = document.createElement("div");
    wrap.className = "msg msg-assistant";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = "<p>Új beszélgetés. Írd be a feladatot, vagy válassz egy javaslatot lent – a virtuális munkakönyvtár fájljai megmaradnak.</p>";
    wrap.appendChild(bubble);
    el.chatLog.appendChild(wrap);
    scrollChat();
  }

  /* ---------- fájllista / néző ---------- */
  function refreshFiles() {
    const names = Object.keys(state.files).sort((a, b) => a.localeCompare(b, "hu"));
    el.wsFiles.innerHTML = "";
    for (const name of names) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.path = name;
      const icon = document.createElement("span");
      icon.textContent = "📄";
      icon.setAttribute("aria-hidden", "true");
      const label = document.createElement("span");
      label.className = "f-path";
      label.textContent = name;
      const size = document.createElement("span");
      size.className = "f-size";
      size.textContent = byteSize(state.files[name]) + " B";
      btn.append(icon, label, size);
      btn.addEventListener("click", () => showFile(name));
      li.appendChild(btn);
      el.wsFiles.appendChild(li);
    }
    if (state.selectedFile && state.selectedFile in state.files) showFile(state.selectedFile, true);
    else { state.selectedFile = null; el.fileView.hidden = true; el.fileViewHead.hidden = true; }
  }

  function showFile(name, silent) {
    if (!(name in state.files)) return;
    state.selectedFile = name;
    el.fileViewHead.hidden = false;
    el.fileViewHead.textContent = `${name} · ${byteSize(state.files[name])} bájt`;
    el.fileView.hidden = false;
    el.fileView.textContent = state.files[name];
    for (const b of el.wsFiles.querySelectorAll("button")) b.classList.toggle("active", b.dataset.path === name);
    if (!silent) el.fileView.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function resetFiles() {
    if (!window.confirm("Visszaállítsam a virtuális munkakönyvtárat az alapértelmezett mintafájlokra? A demóban létrehozott fájlok elvesznek.")) return;
    state.files = { ...DEFAULT_FILES };
    state.selectedFile = null;
    saveFiles();
    refreshFiles();
  }

  /* ---------- események ---------- */
  function autosize() {
    el.input.style.height = "auto";
    el.input.style.height = Math.min(el.input.scrollHeight + 2, 160) + "px";
  }

  function init() {
    Object.assign(el, {
      provider: $("#provider"), model: $("#model"), modelList: $("#model-list"), baseUrl: $("#base-url"),
      baseRow: $("#base-row"), apiKey: $("#api-key"), toggleKey: $("#toggle-key"), remember: $("#remember-key"),
      saveSettings: $("#save-settings"), instructions: $("#custom-instructions"), clearKey: $("#clear-key"), keyState: $("#key-state"), keyHelp: $("#key-help"),
      chatLog: $("#chat-log"), chatForm: $("#chat-form"), input: $("#chat-input"), sendBtn: $("#send-btn"),
      newChat: $("#new-chat"), suggestions: $("#suggestions"),
      wsFiles: $("#ws-files"), fileView: $("#file-view"), fileViewHead: $("#file-view-head"), resetFiles: $("#reset-files"),
    });
    if (!el.chatLog) return; // nem a playground oldalon vagyunk

    el.provider.innerHTML = buildProviderOptions();
    state.files = loadFiles();
    state.selectedFile = null;

    loadSettings();
    refreshFiles();

    el.provider.addEventListener("change", () => { syncProviderUI(true); updateKeyState(); });
    el.apiKey.addEventListener("input", updateKeyState);
    el.remember.addEventListener("change", updateKeyState);
    el.toggleKey.addEventListener("click", () => {
      const show = el.apiKey.type === "password";
      el.apiKey.type = show ? "text" : "password";
      el.toggleKey.setAttribute("aria-label", show ? "Kulcs elrejtése" : "Kulcs megjelenítése");
      el.toggleKey.textContent = show ? "🙈" : "👁";
    });
    el.saveSettings.addEventListener("click", saveSettings);
    el.clearKey.addEventListener("click", () => {
      el.apiKey.value = "";
      safeStore(localStorage, KEY_LOCAL, null);
      safeStore(sessionStorage, KEY_SESSION, null);
      updateKeyState();
    });
    el.resetFiles.addEventListener("click", resetFiles);

    el.input.addEventListener("input", autosize);
    el.input.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        submitPrompt(el.input.value);
      }
    });
    el.chatForm.addEventListener("submit", (e) => { e.preventDefault(); submitPrompt(el.input.value); });
    el.newChat.addEventListener("click", newChat);
    el.suggestions.addEventListener("click", (e) => {
      const chip = e.target.closest("button[data-prompt]");
      if (chip) submitPrompt(chip.dataset.prompt);
    });

    // állapotfrissítés, ha egy másik lapon változtak a beállítások
    window.addEventListener("storage", (e) => { if (e.key === SETTINGS_KEY || e.key === FILES_KEY) { /* marad a saját állapot */ } });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();

  // teszteléshez / hibakereséshez (nem kötelező)
  window.MiniCodeDemo = { renderMarkdown, vfsList, normPath, providers: PROVIDERS };
})();
