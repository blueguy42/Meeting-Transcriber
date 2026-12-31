"use strict";
const $ = (id) => document.getElementById(id);
const FIELDS = ["language", "model", "compress_audio", "default_prompt", "my_label", "others_label", "others_numbering",
                "meetings_dir", "claude_path", "codex_path", "ai_provider"];
const CHECKS = ["auto_summarize", "export_docx", "start_muted_mic", "start_muted_system", "diarize", "name_speakers", "overlay_in_captures", "use_notes", "use_documents", "documents_ocr"];
for (let n = 1; n <= 12; n++) $("diarize_speakers").add(new Option(n === 1 ? "1 other person" : n + " other people", String(n)));
const syncDiarize = () => { for (const id of ["diarize_speakers", "name_speakers", "others_numbering"]) $(id).disabled = !$("diarize").checked; };
$("diarize").addEventListener("change", syncDiarize);
const FIRST_TWO = { numbers: ["1", "2"], letters: ["A", "B"], roman: ["I", "II"] };
function syncLabels() {  // the hint says what the transcript will say, as you type and choose (saved or not)
  const word = $("others_label").value.trim() || "Others", [a, b] = FIRST_TWO[$("others_numbering").value] ?? FIRST_TWO.numbers;
  $("diarizeHint").textContent = `Labels them ${word} ${a}, ${word} ${b}…`;
}
$("others_label").addEventListener("input", syncLabels);
$("others_numbering").addEventListener("change", syncLabels);
const syncOcr = () => { $("documents_ocr").disabled = !$("use_documents").checked; };  // (its tick is kept for when documents are on again)
$("use_documents").addEventListener("change", syncOcr);

let configErrorShown = false;  // is the status line saying config.toml has an error?
let state = null;            // last snapshot from the app
let currentPrompt = null;
const drafts = {};           // unsaved prompt edits, by name

// ---- bridge to the app (no network involved: a WebKit message handler)
let nextId = 1; const pending = {};
window.__reply = (id, ok, payload) => { const p = pending[id]; delete pending[id]; if (p) (ok ? p.res(payload) : p.rej(new Error(payload))); };
function call(op, args = {}) {
  return new Promise((res, rej) => {
    const id = nextId++; pending[id] = { res, rej };
    window.webkit.messageHandlers.bridge.postMessage(JSON.stringify({ id, op, args }));
  });
}

function say(text, kind = "") { const s = $("status"); s.textContent = text; s.className = kind; }
async function run(fn, okText) {
  try { const r = await fn(); if (okText) say(okText, "ok"); return r; }
  catch (e) { say(e.message, "err"); return null; }
}

// ---- dialogs (confirm()/prompt() do nothing in an embedded web view, so we draw our own)
function ask({ title, body = "", ok = "OK", input = null, danger = false }) {
  const d = $("dlg"), inp = $("dlgInput");
  $("dlgTitle").textContent = title; $("dlgBody").textContent = body; $("dlgOk").textContent = ok;
  $("dlgOk").classList.toggle("danger", danger);
  inp.hidden = input === null; inp.value = input ?? "";
  return new Promise((resolve) => {
    d.addEventListener("close", () => resolve(d.returnValue === "ok" ? (input === null ? true : inp.value) : null), { once: true });
    d.returnValue = ""; d.showModal(); if (input !== null) inp.focus();
  });
}

// Return in a dialog's text box means its main button (on its own the form would take the first button, Cancel)
$("dlgInput").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); $("dlg").close("ok"); } });

// ---- tabs
const TABS = ["recording", "transcription", "summaries", "styles", "shortcuts"];
function showTab(name) {
  document.querySelectorAll("nav button").forEach((x) => x.setAttribute("aria-selected", x.dataset.tab === name));
  for (const t of TABS) $("tab-" + t).hidden = t !== name;
  say("");
}
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
$("editStyles").addEventListener("click", () => showTab("styles"));

// ---- hotkey recorder
const SYMBOL = { ctrl: "⌃", alt: "⌥", shift: "⇧", cmd: "⌘" };
function prettyKey(spec) {
  if (!spec) return "";
  return spec.split("+").map((p) => { const m = p.match(/^<(.+)>$/); const n = m ? m[1] : p;
    return SYMBOL[n] || (m ? n.toUpperCase() : n.toUpperCase()); }).join("");
}
function keySpec(e) {
  let key = null;
  if (/^Key[A-Z]$/.test(e.code)) key = e.code.slice(3).toLowerCase();
  else if (/^Digit[0-9]$/.test(e.code)) key = e.code.slice(5);
  else if (/^F([1-9]|1[0-9]|20)$/.test(e.code)) key = "<" + e.code.toLowerCase() + ">";
  if (!key) return null;
  const mods = [e.ctrlKey && "<ctrl>", e.altKey && "<alt>", e.shiftKey && "<shift>", e.metaKey && "<cmd>"].filter(Boolean);
  return mods.length ? [...mods, key].join("+") : null;
}
const HOTKEYS = ["hotkey_record", "hotkey_notes", "hotkey_screenshot", "hotkey_documents", "hotkey_mute_mic", "hotkey_mute_system", "hotkey_notes_time"];
for (const id of HOTKEYS) {
  const el = $(id);
  el.addEventListener("focus", () => { el.classList.add("recording"); el.value = "Press keys…"; });
  el.addEventListener("blur", () => { el.classList.remove("recording"); el.value = prettyKey(el.dataset.spec); });
  el.addEventListener("keydown", (e) => {
    e.preventDefault();
    if (e.key === "Escape") { el.blur(); return; }
    if (["Control", "Alt", "Shift", "Meta"].includes(e.key)) return;
    const spec = keySpec(e);
    if (!spec) { say("Use at least one modifier (Ctrl, Option, Shift, Command) with a letter, digit or F-key.", "err"); return; }
    el.dataset.spec = spec; el.blur(); say("");
  });
}

// ---- names and terms: groups of words you can tick
let groups = [], openGroup = -1;
const parseWords = (text) => text.split(/[\n,]/).map((s) => s.trim()).filter(Boolean);
function addWords(i, text) {
  const words = parseWords(text);
  if (words.length) groups[i].words = [...new Set([...groups[i].words, ...words])];
  return words.length > 0;
}
function el(tag, props = {}, ...kids) { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; }
function renderGroups(focusInput = false) {
  const box = $("groups"); box.innerHTML = "";
  groups.forEach((g, i) => {
    const open = i === openGroup, n = g.words.length;
    const tick = el("input", { type: "checkbox", checked: g.on, ariaLabel: "Use " + g.name });
    tick.addEventListener("change", () => { g.on = tick.checked; renderRoom(); });
    const title = el("button", { type: "button", ariaExpanded: String(open) }, el("b", { textContent: g.name }), el("span", { className: "n", textContent: n + (n === 1 ? " word " : " words ") + (open ? "▾" : "▸") }));
    title.addEventListener("click", () => { openGroup = open ? -1 : i; renderGroups(); });
    const card = el("div", { className: "grp" }, el("div", { className: "gh" }, tick, title));
    if (open) {
      const chips = el("div", { className: "chips" });
      g.words.forEach((w, k) => {
        const x = el("button", { type: "button", textContent: "×", ariaLabel: "Remove " + w });
        x.addEventListener("click", () => { g.words.splice(k, 1); renderGroups(); });
        chips.append(el("span", { className: "ch" }, w, x));
      });
      const input = el("input", { type: "text", id: "addWord", placeholder: "Add a word…", ariaLabel: "Add a word to " + g.name });
      input.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); if (addWords(i, input.value)) renderGroups(true); } });
      input.addEventListener("paste", (e) => { const t = e.clipboardData.getData("text"); if (/[,\n]/.test(t)) { e.preventDefault(); if (addWords(i, input.value + t)) renderGroups(true); } });
      input.addEventListener("change", () => { if (addWords(i, input.value)) renderGroups(); });
      chips.append(input);
      const rename = el("button", { type: "button", className: "btn", textContent: "Rename…" }), remove = el("button", { type: "button", className: "btn danger", textContent: "Delete…" });
      rename.addEventListener("click", async () => {
        const name = ((await ask({ title: `Rename “${g.name}”`, ok: "Rename", input: g.name })) || "").trim();
        if (!name || name === g.name) return;
        if (taken(name, i)) { say(`There is already a group called “${name}”.`, "err"); return; }
        g.name = name; renderGroups();
      });
      remove.addEventListener("click", async () => {
        if (!(await ask({ title: `Delete the group “${g.name}”?`, body: "Its words are removed when you save.", ok: "Delete", danger: true }))) return;
        groups.splice(i, 1); openGroup = -1; renderGroups();
      });
      card.append(el("div", { className: "gb" }, chips, el("div", { className: "actions" }, rename, remove)));
    }
    box.append(card);
  });
  renderRoom();
  if (focusInput) $("addWord")?.focus();
}
const taken = (name, but = -1) => groups.some((g, i) => i !== but && g.name.toLowerCase() === name.toLowerCase());
function renderRoom() {  // the speech model takes only a short hint: say so only when the ticked words do not fit
  const words = [...new Set(groups.filter((g) => g.on).flatMap((g) => g.words))];
  let used = 0, left = 0;
  for (let i = 0; i < words.length; i++) { if (used + words[i].length > (state?.speech_room ?? 600)) { left = words.length - i; break; } used += words[i].length + (i ? 2 : 0); }
  $("tooMany").hidden = !left;
  $("tooMany").textContent = left ? `Too many words ticked: the last ${left} won’t help speech recognition. The summary still gets all of them.` : "";
}
$("newGroup").addEventListener("click", async () => {
  const name = ((await ask({ title: "New group", body: "For example a team, a client or a project.", ok: "Create", input: "" })) || "").trim();
  if (!name) return;
  if (taken(name)) { say(`There is already a group called “${name}”.`, "err"); return; }
  groups.push({ name, on: true, words: [] }); openGroup = groups.length - 1; renderGroups(true);
});

// ---- the AI: which one, which model, and where its program is
const AIS = {
  claude: { name: "Claude", product: "Claude Code", account: "uses your Claude subscription" },
  codex: { name: "Codex", product: "Codex", account: "uses your ChatGPT account" },
};
for (const a of Object.values(AIS)) Object.assign(a, { list: null, listedFor: null, asked: 0 });  // list: {models, default} or {error}; null while asking
const found = (ai) => $(ai + "_path").value || state[ai + "_found"] || "";
const aiInUse = () => $("ai_provider").value || "claude";  // what is chosen on the page, saved or not
function fillModels(ai) {
  const sel = $(ai + "_model"), saved = state.values[ai + "_model"] || "", { list, product } = AIS[ai];
  const value = sel.dataset.saved === saved ? sel.value : saved;  // a choice not yet saved survives a refill
  const models = list?.models ?? [], d = list?.default || state[ai + "_default"] || "";
  sel.innerHTML = "";
  sel.add(new Option(product + " default" + (d ? ` (${d})` : ""), ""));
  for (const m of models) sel.add(new Option(m.name, m.value));
  for (const v of new Set([saved, value])) {
    if (v && !models.some((m) => m.value === v)) sel.add(new Option(v + (list?.models ? ` (not in ${product}’s list)` : ""), v));
  }
  sel.value = value; sel.dataset.saved = saved;
  describeModel(ai);
}
function describeModel(ai) {
  const { list, product } = AIS[ai], m = list?.models?.find((x) => x.value === $(ai + "_model").value);
  $(ai + "ModelHint").textContent = list === null ? `Asking ${product} which models it has…`
    : list.error ? `Couldn’t get the list from ${product}. ` + list.error
    : m ? m.description : `The models your ${product} offers.`;
}
function showModels(list, ai = "claude") { AIS[ai].list = list; fillModels(ai); }
async function loadModels(ai) {
  const mine = ++AIS[ai].asked;
  showModels(null, ai);
  let list;
  try { list = await call("claude_models", { ai }); } catch (e) { list = { error: e.message }; }
  if (mine === AIS[ai].asked) showModels(list, ai);  // an older answer, for another program, is dropped
}
function refreshModels(ai) {  // ask again only when the saved program changed
  const path = state.values[ai + "_path"] || state[ai + "_found"] || "";
  if (path !== AIS[ai].listedFor) { AIS[ai].listedFor = path; loadModels(ai); } else fillModels(ai);
}
function showProgram(ai) {
  const own = $(ai + "_path").value, path = found(ai), ok = !!path, { product, account } = AIS[ai];
  $(ai + "State").textContent = ok ? (own && own !== state.values[ai + "_path"] ? "Chosen · save to use it" : "✓ Found") : "✗ Not found";
  $(ai + "State").className = ok ? "ok" : "err";
  $(ai + "Found").textContent = ok ? `${path} · ${account}.` : `Install ${product}, or choose where it is.`;
  $(ai + "Auto").hidden = !own;
}
function showAI() {  // the rows and the wording follow the choice
  const ai = aiInUse();
  for (const id of Object.keys(AIS)) { showProgram(id); $(id + "Rows").hidden = id !== ai; }
  for (const el of document.querySelectorAll(".ai-name")) el.textContent = AIS[ai].name;
  for (const o of $("ai_provider").options) o.textContent = AIS[o.value].product + (found(o.value) ? "" : " (not found)");
}
function renderAI() {
  for (const ai of Object.keys(AIS)) if (ai === aiInUse()) refreshModels(ai); else fillModels(ai);
  showAI();
}
$("ai_provider").addEventListener("change", () => { showAI(); refreshModels(aiInUse()); });
for (const ai of Object.keys(AIS)) {
  const Name = AIS[ai].name;
  $(ai + "_model").addEventListener("change", () => describeModel(ai));
  $("choose" + Name).addEventListener("click", () => run(async () => { const p = await call("choose_file"); if (p) { $(ai + "_path").value = p; showAI(); } }));
  $(ai + "Auto").addEventListener("click", () => { $(ai + "_path").value = ""; showAI(); say(`Save to let the app find ${AIS[ai].product} itself.`); });
}

// ---- general settings
function fill(values) {
  for (const k of FIELDS) {
    const el = $(k);
    if (el.tagName === "SELECT" && ![...el.options].some((o) => o.value === values[k])) {
      el.add(new Option(values[k] + " (custom)", values[k]));
    }
    el.value = values[k] ?? "";
  }
  for (const k of CHECKS) $(k).checked = !!values[k];
  $("diarize_speakers").value = String(values.diarize_speakers ?? 0);
  syncDiarize();
  syncLabels();
  syncOcr();
  groups = values.word_groups.map((g) => ({ ...g, words: [...g.words] }));
  if (openGroup >= groups.length) openGroup = -1;
  renderGroups();
  const scale = $("screenshot_scale"), px = state.screen_px;
  scale.innerHTML = "";
  for (const p of [...new Set([100, 75, 50, 33, 25, values.screenshot_scale])].sort((a, b) => b - a)) {
    const label = document.createElement("label"), radio = document.createElement("input"), pct = document.createElement("span");
    radio.type = "radio"; radio.name = "screenshot_scale"; radio.value = p; radio.checked = p === values.screenshot_scale;
    pct.className = "pct"; pct.textContent = p + "%";
    if (px) label.append(radio, px.map((n) => Math.round(n * p / 100)).join(" × ") + " px", pct);
    else label.append(radio, p + "% of the screen");  // display size unknown: no pixels to show
    scale.append(label);
  }
  for (const k of HOTKEYS) { $(k).dataset.spec = values[k]; $(k).value = prettyKey(values[k]); }
}
function collect() {
  const v = {};
  for (const k of FIELDS) v[k] = $(k).value;
  for (const k of CHECKS) v[k] = $(k).checked;
  const pending = $("addWord");
  if (pending && openGroup >= 0) addWords(openGroup, pending.value);  // a word typed but not yet entered counts
  v.word_groups = groups;
  for (const ai of Object.keys(AIS)) v[ai + "_model"] = $(ai + "_model").value;
  v.diarize_speakers = Number($("diarize_speakers").value);
  v.screenshot_scale = Number(document.querySelector('input[name="screenshot_scale"]:checked')?.value);
  for (const k of HOTKEYS) v[k] = $(k).dataset.spec;
  return v;
}
function render(snap) {
  state = snap;
  const sel = $("default_prompt"); sel.innerHTML = "";
  for (const p of snap.prompts) sel.add(new Option(p.name, p.name));
  fill(snap.values);
  renderAI();
  $("restart").hidden = !snap.restart_needed;
  renderPrompts();
  if (snap.config_error) { say(`${snap.config_error} The settings shown are the defaults. Fix the file, or use Reset to defaults (the file is kept as config.toml.bak).`, "err"); configErrorShown = true; }
  else if (configErrorShown) { say(""); configErrorShown = false; }  // fixed since: the message goes
}
$("save").addEventListener("click", () => run(async () => {
  const snap = await call("save_values", { values: collect() });
  render(snap);
  say(snap.restart_needed ? "Saved. Restart to apply “Start muted”." : "Saved.", "ok");
}));
$("restart").addEventListener("click", () => run(() => call("restart")));
$("choose").addEventListener("click", () => run(async () => { const p = await call("choose_folder"); if (p) $("meetings_dir").value = p; }));
$("openDir").addEventListener("click", () => run(() => call("open_folder", { path: $("meetings_dir").value })));
$("resetAll").addEventListener("click", async () => {
  if (!(await ask({ title: "Reset settings to defaults?", body: "Every setting goes back to its default. Your current settings are kept as config.toml.bak. Your summary styles are not affected.", ok: "Reset", danger: true }))) return;
  run(async () => render(await call("reset_settings")), "Settings reset to defaults.");
});

// ---- prompts
function dirty(name) { return name in drafts && drafts[name] !== state.prompts.find((p) => p.name === name)?.text; }
function renderPrompts() {
  const list = $("promptList"); list.innerHTML = "";
  if (!state.prompts.some((p) => p.name === currentPrompt)) currentPrompt = state.prompts[0]?.name ?? null;
  for (const p of state.prompts) {
    const b = document.createElement("button");
    b.textContent = p.name + (dirty(p.name) ? " •" : "");
    if (p.builtin) { const t = document.createElement("span"); t.className = "tag"; t.textContent = "built-in"; b.append(t); }
    b.setAttribute("aria-current", p.name === currentPrompt);
    b.addEventListener("click", () => { stash(); currentPrompt = p.name; renderPrompts(); });
    list.append(b);
  }
  const p = state.prompts.find((x) => x.name === currentPrompt);
  $("promptText").value = p ? (drafts[p.name] ?? p.text) : "";
  $("resetPrompt").hidden = !p?.builtin; $("renamePrompt").hidden = !p || p.builtin; $("deletePrompt").hidden = !p || p.builtin;
}
function stash() {
  if (currentPrompt) { const v = $("promptText").value; const orig = state.prompts.find((p) => p.name === currentPrompt)?.text;
    if (v === orig) delete drafts[currentPrompt]; else drafts[currentPrompt] = v; }
}
$("promptText").addEventListener("input", () => { stash(); renderPromptsKeepFocus(); });
function renderPromptsKeepFocus() { // update the list's unsaved marker without touching the textarea
  [...$("promptList").children].forEach((b, i) => { const p = state.prompts[i];
    b.firstChild.textContent = p.name + (dirty(p.name) ? " •" : ""); });
}
$("savePrompt").addEventListener("click", () => run(async () => {
  const name = currentPrompt; render(await call("save_prompt", { name, text: $("promptText").value })); delete drafts[name]; renderPrompts();
}, "Style saved. It is used for the next summary."));
$("resetPrompt").addEventListener("click", async () => {
  const name = currentPrompt;
  if (!(await ask({ title: `Reset the "${name}" style to its default?`, body: "Your edited version is kept as " + name + ".md.bak.", ok: "Reset", danger: true }))) return;
  run(async () => { delete drafts[name]; render(await call("reset_prompt", { name })); }, "Style reset to default.");
});
$("newPrompt").addEventListener("click", async () => {
  const name = await ask({ title: "New style", body: "It starts as a copy of your default style.", ok: "Create", input: "" });
  if (!name) return;
  run(async () => { stash(); render(await call("new_prompt", { name })); currentPrompt = name.trim(); renderPrompts(); }, "Style created.");
});
$("renamePrompt").addEventListener("click", async () => {
  const old = currentPrompt, name = await ask({ title: `Rename "${old}"`, ok: "Rename", input: old });
  if (!name || name === old) return;
  run(async () => { const d = drafts[old]; delete drafts[old]; render(await call("rename_prompt", { old, new: name })); currentPrompt = name.trim(); if (d !== undefined) drafts[currentPrompt] = d; renderPrompts(); }, "Renamed.");
});
$("deletePrompt").addEventListener("click", async () => {
  const name = currentPrompt;
  if (!(await ask({ title: `Delete the "${name}" style?`, body: "This removes the style file.", ok: "Delete", danger: true }))) return;
  run(async () => { delete drafts[name]; render(await call("delete_prompt", { name })); }, "Deleted.");
});

// ---- start
window.start = () => run(async () => { const snap = await call("load"); for (const a of Object.values(AIS)) a.listedFor = null; render(snap); });  // ask again each time it opens
window.addEventListener("load", () => { if (window.webkit?.messageHandlers?.bridge) window.start(); });
