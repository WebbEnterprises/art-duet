"use strict";
const B = document.body.dataset.base, API = B + "/api/duet-trainer-v11", $ = id => document.getElementById(id);
let info = null, fork = location.hash === "#tideline" ? "tideline" : "art", open = null, runs = [], busyNow = false;
// Text always goes in as text, never as markup.
function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) { if (v === null || v === undefined || v === false) continue; if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else if (k === "class") e.className = v; else if (k in e && typeof v !== "string") e[k] = v; else e.setAttribute(k, v === true ? "" : v); }
  for (const c of kids.flat(Infinity)) if (c !== null && c !== undefined && c !== false) e.append(c);
  return e;
}
function draw(tag, attrs, ...kids) {   // the same for a drawing
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(attrs || {})) if (v !== null && v !== undefined && v !== false) e.setAttribute(k, v); e.append(...kids.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false)); return e;
}
async function call(path, data) {
  const r = await fetch(API + path, data === undefined ? {} : { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(data) });
  if (r.status === 401) { location.href = B + "/login"; throw new Error("Sign in to The Crow first."); }
  const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "The Crow answered with an error (" + r.status + ")."); return j;
}
function say(text, kind) { $("say").textContent = text; $("say").className = kind || ""; }
const names = { rounds: "Most rounds", exam_questions: "Exam questions per idea", family_weights: "Weights per family lesson", protect_everyday: "Everyday answers protected", protect_chapters: "Questions asked from other chapters", threads: "Processor threads", short_ideas: "Ideas in a short lesson", echo_words: "New wordings after an exam miss", step_minutes: "Longest step, in minutes", longest: "Longest long answer, in word pieces" };
const RADIO = ["fixing", "answers"], radio = n => (document.querySelector("input[name=" + n + "]:checked") || { value: { fixing: "strategic", answers: "short" }[n] }).value;
const PICK = { echo_story: ["Little story after an exam miss", { short: "One scene", long: "Three or four sentences" }], reading_level: ["Reading level", {}], protect: ["Old answers it holds", { asked: "Questions asked, plus 3 fixed", wide: "Everyday questions too" }] };
const F = () => info.forks[fork];

function drawTabs() {
  $("tabs").replaceChildren(...Object.entries(info.forks).map(([k, v]) => el("button", { type: "button", role: "tab", id: "tab-" + k, "aria-selected": String(k === fork), tabindex: k === fork ? "0" : "-1", onclick: () => choose(k), onkeydown: e => { if (e.key === "ArrowLeft" || e.key === "ArrowRight") { choose(k === "art" ? "tideline" : "art"); $("tab-" + fork).focus(); } } }, el("b", {}, v.name), el("small", {}, v.line))));
  document.body.dataset.fork = fork;
  $("links").replaceChildren(...Object.values(info.forks).map(v => el("a", { href: v.how }, el("b", {}, v.name), el("span", {}, "The full method, step by step, and its download."))),
    el("a", { href: "https://thecrow.ai/art/duet/" }, el("b", {}, "Run it yourself"), el("span", {}, "The whole trainer in one free download.")),
    el("a", { href: "https://github.com/WebbEnterprises/art-duet" }, el("b", {}, "GitHub"), el("span", {}, "The open source code, with its guide.")));
}
function choose(k) { if (k === fork) return; fork = k; order = []; touched = byHand = false; wasOn = null; open = null; look = null; R = K = stick = null; asking = false; history.replaceState(null, "", k === "art" ? location.pathname : "#" + k); say(""); lifted = null; $("run").replaceChildren(); $("runs").replaceChildren(); drawTabs(); drawStart(); refresh(); }

let order = [], touched = false, wasOn = null;
/* The model the next lesson builds on: the one picked by hand, or else the one the server names, which is the newest once a lesson has passed. */
let byHand = false;
function drawModels() {
  const p = F().prefs, models = F().models, good = models.filter(m => !m.problem), old = document.querySelector("input[name=model]:checked"), want = [byHand && old && old.value, p.model, old && old.value].find(v => good.some(m => m.id === v)) || (good[0] && good[0].id);
  $("models").replaceChildren(...(models.length ? models.map(m => el("label", { class: "pick" + (m.problem ? " off" : "") }, el("input", { type: "radio", name: "model", value: m.id, checked: m.id === want, disabled: !!m.problem, onchange: () => { byHand = true; count(); } }), el("span", {}, m.name, el("small", {}, m.problem || (m.at ? "Taught here, " + when(m.at) : m.kind))))) : [el("p", { class: "hint" }, "No model yet. Upload one under Models on The Crow.")]));
}
function drawStart() {
  const p = F().prefs;
  const fine = info.chapters.filter(c => !c.problem).map(c => c.name); order = order.filter(n => fine.includes(n)); if (!order.length && !touched) order = (p.chapters || []).filter(n => fine.includes(n)).slice(0, SETS ? 99 : 1); if (!order.length && !touched && fine.length) order = [fine[0]];
  drawModels();
  $("chapters").replaceChildren(...(info.chapters.length ? grouped(info.chapters, c => el("label", { class: "pick" + (c.problem ? " off" : "") }, el("input", { type: SETS ? "checkbox" : "radio", name: "chapter", value: c.name, checked: order.includes(c.name), disabled: !!c.problem, onchange: count }), el("span", {}, c.title, el("small", {}, c.problem || c.ideas + " ideas"))), (name, n, kids) => [el("p", { class: "hint" }, el("b", {}, name), ": " + n + " subjects, our own questions"), ...kids]) : [el("p", { class: "hint" }, "No chapters yet. Add them under Training data on The Crow.")]));
  $("agents").replaceChildren(...Object.entries(info.jobs).map(([j, v]) => el("div", { class: "agent" }, el("label", {}, el("span", {}, el("b", {}, v.name), " " + v.does), el("select", { id: "a-" + j, onchange: () => { modelsFor(j); count(); } }, info.agents.map(a => el("option", { value: a.id, selected: p.agents[j] === a.id }, a.name + (a.ready ? "" : ", no key saved"))))),
    el("label", {}, el("span", {}, "Model"), el("select", { id: "m-" + j })), el("details", { "data-k": "p" + j }, el("summary", {}, "Instructions"), el("textarea", { id: "p-" + j, rows: "7", maxlength: "6000", "aria-label": "Instructions for the " + v.name.toLowerCase() }), el("button", { type: "button", class: "link", onclick: () => { $("p-" + j).value = v.prompt; } }, "Restore the original")))));
  for (const [j, v] of Object.entries(info.jobs)) { modelsFor(j, (p.agent_models || {})[j]); $("p-" + j).value = (p.prompts || {})[j] || v.prompt; }
  const s = p.settings; kindSeen = null; $("short").checked = s.short_lesson; $("general").checked = !!s.general; $("prerun").checked = !!s.prerun; $("deep").checked = !!s.deep; $("cache").checked = s.cache !== false; $("paths").checked = s.paths !== false; $("stories").checked = !!s.stories; $("examram").checked = !!s.exam_in_ram; $("prove2").checked = Number(s.prove) > 1; info.kept_prove = Number(s.prove) || 1; for (const [n, v] of [["fixing", s.fixing || "strategic"], ["answers", s.answers === "long" ? "long" : "short"]]) document.querySelectorAll("input[name=" + n + "]").forEach(x => { x.checked = x.value === v; });
  $("more").replaceChildren(...Object.entries(names).filter(([k]) => info.limits[k]).map(([k, n]) => el("label", { class: "num" }, el("span", {}, n, el("small", {}, info.help[k])), el("input", { type: "number", id: "s-" + k, value: String(s[k]), min: String(info.limits[k][0]), max: String(info.limits[k][1]) }))),
    ...Object.entries(info.choices).filter(([k]) => PICK[k]).map(([k, list]) => el("label", { class: "num" }, el("span", {}, PICK[k][0], el("small", {}, info.help[k])), el("select", { id: "s-" + k }, list.map(v => el("option", { value: v, selected: s[k] === v }, PICK[k][1][v] || v))))));
  count();
}
function modelsFor(j, want) { const a = info.agents.find(x => x.id === $("a-" + j).value), list = a ? a.models : []; $("m-" + j).replaceChildren(...list.map(m => el("option", { value: m, selected: m === (list.includes(want) ? want : a.model) }, m))); if (a) $("m-" + j).value = list.includes(want) ? want : a.model; }
const ticked = () => [...document.querySelectorAll("input[name=chapter]:checked")].map(x => x.value);
function picked() { const now = ticked(); order = [...order.filter(n => now.includes(n)), ...now.filter(n => !order.includes(n))]; return order; }
const titleOf = n => (info.chapters.find(c => c.name === n) || { title: n }).title;
function move(i, by) { const n = order[i]; order.splice(i, 1); order.splice(i + by, 0, n); count(); }
const SETS = true;   // a whole set can be taught in one go, one subject after another; false brings back one chapter a lesson
let ready = { ok: false, what: "" }, starting = false;
const setName = list => { const g = (info.chapters.find(c => c.name === list[0]) || {}).group, all = g ? info.chapters.filter(c => c.group === g && !c.problem) : []; return g && all.length > 1 && all.length === list.length && all.every(c => list.includes(c.name)) ? g : null; };
function count() {
  const list = picked(), n = list.length, short = $("short").checked, m = document.querySelector("input[name=model]:checked"), model = m && F().models.find(x => x.id === m.value);
  $("picked").textContent = n ? n + (n === 1 ? " chapter chosen" : " chapters chosen") : "None chosen yet";
  $("order").replaceChildren(...(n > 1 ? [el("p", { class: "hint" }, "Taught in this order"), el("ol", { class: "order" }, list.map((c, i) => el("li", {}, el("span", {}, titleOf(c)), el("button", { type: "button", "aria-label": "Move " + titleOf(c) + " up", disabled: i === 0, onclick: () => move(i, -1) }, "↑"), el("button", { type: "button", "aria-label": "Move " + titleOf(c) + " down", disabled: i === n - 1, onclick: () => move(i, 1) }, "↓"))))] : []));
  const using = [...new Set(Object.keys(info.jobs).map(j => (info.agents.find(a => a.id === $("a-" + j).value) || {}).name).filter(Boolean))], calls = F().prefs.settings.max_calls, free = calls >= info.no_limit, bits = model && n;
  quick(list); $("general-note").textContent = $("general").checked ? "Everyday questions, other chapters and small puzzles come before the lesson." : $("s-protect").value === "wide" ? "Straight to the chapter. Old answers are held from the model’s saved list. Without a list, they are asked once before the first repair." : "Straight to the chapter. It holds every question it has been asked and got right, plus 3 fixed ones that are always the same.";
  $("fixing-note").textContent = radio("fixing") === "grouped" ? "The missed wordings of one idea are fixed together. It can take one bigger edit." : "One question at a time, with the smallest edit that works. An old answer that moves is adjusted next.";
  const many = short && n > 1, mins = (runs.find(r => r.minutes && !r.subjects) || {}).minutes, hours = many && mins ? Math.round(mins * n / 60) : 0;
  $("plan").textContent = bits ? many ? n + " short lessons, one after another, on one model that keeps growing. It is saved after each exam, and you can pause and resume anywhere." + (using.length ? " " + using.join(", ") + (using.length === 1 ? " helps" : " help") + (free ? "." : " with at most " + (calls * n).toLocaleString("en-US") + " calls in all, " + calls + " a lesson.") : "") + (hours > 1 ? " Your last lesson took " + mins + " minutes. At that pace, this takes about " + hours + " hours." : "") : (short ? "A short lesson. It finds the " + $("s-short_ideas").value + " ideas your model misses most in " + titleOf(list[0]) + ", teaches them, and ends with a sealed exam." : model.name + " learns " + (n === 1 ? titleOf(list[0]) : n + " chapters") + ", round by round, until each passes.") + (using.length ? " " + using.join(", ") + (using.length === 1 ? " helps" : " help") + (free ? "." : " with at most " + calls + " calls in all.") : "") : "";
  const none = Object.entries(info.jobs).filter(([j]) => !(info.agents.find(a => a.id === $("a-" + j).value) || {}).ready).map(([, v]) => v.name.toLowerCase()), out = [];
  if (!model) out.push((F().models[0] && F().models[0].problem) || "No model is on The Crow yet. Upload one under Models."); if (!n) out.push(info.chapters.some(c => !c.problem) ? "Choose at least one chapter." : "No training data is ready yet. Add a chapter under Training data.");
  if (none.length) out.push("No key is saved for the " + none.join(", ") + ". Add one on the Agents page. Without it, only the chapter's own questions are used.");
  if (/^Still being tested/.test(F().line)) out.unshift(F().name + " is still being tested. It hasn’t passed a full lesson here yet.");
  if (!SETS && n > 1) out.unshift("One chapter at a time for now. Pick just one to start.");
  $("missing").textContent = out.join(" "); ready = { ok: !!bits && (SETS || n === 1), what: bits ? (n === 1 ? titleOf(list[0]) : setName(list) || n + " chapters") + " on " + model.name : "" }; controls();
}
// The two choices most people make, up front. They set the same boxes as the full list below.
/* Chapters that belong together sit under one name; the others come first, on their own. */
function grouped(list, one, wrap) { const names = [...new Set(list.map(c => c.group).filter(Boolean))]; return [...list.filter(c => !c.group).map(one), ...names.map(g => { const l = list.filter(c => c.group === g); return wrap(g, l.length, l.map(one)); }).flat()]; }
function quick(list) {
  const qm = $("quick-model"), qc = $("quick-chapter"), m = document.querySelector("input[name=model]:checked"), fine = info.chapters.filter(c => !c.problem);
  qm.replaceChildren(...F().models.filter(x => !x.problem).map(x => el("option", { value: x.id, selected: !!m && m.value === x.id }, x.name + (x.at ? " · " + when(x.at) : "")))); qm.disabled = !qm.children.length; if (m) qm.value = m.value;
  qc.replaceChildren(...(list.length > 1 && !setName(list) ? [el("option", { value: "", selected: true }, list.length + " chapters chosen")] : []), ...grouped(fine, c => el("option", { value: c.name, selected: list.length === 1 && list[0] === c.name }, c.title), (name, n, kids) => [SETS && el("option", { value: "all:" + name, selected: setName(list) === name }, name + ": all " + n + " subjects, in order"), el("optgroup", { label: SETS ? "Or one " + name + " subject. Our own questions" : name + ": " + n + " subjects, our own questions" }, kids)].filter(Boolean))); qc.disabled = !fine.length; qc.value = setName(list) ? "all:" + setName(list) : list.length === 1 ? list[0] : "";
}
$("quick-model").addEventListener("change", e => { const x = [...document.querySelectorAll("input[name=model]")].find(i => i.value === e.target.value); if (x) x.checked = true; byHand = true; count(); });
$("quick-chapter").addEventListener("change", e => { const v = e.target.value; if (!v) return; const set = v.startsWith("all:") ? info.chapters.filter(c => c.group === v.slice(4) && !c.problem).map(c => c.name) : [v]; order = []; document.querySelectorAll("input[name=chapter]").forEach(x => { x.checked = set.includes(x.value); }); touched = true; count(); });
function choices() {
  const settings = { short_lesson: $("short").checked, general: $("general").checked, prerun: $("prerun").checked, deep: $("deep").checked, cache: $("cache").checked, paths: $("paths").checked, stories: $("stories").checked, exam_in_ram: $("examram").checked, prove: $("prove2").checked ? Math.max(2, info.kept_prove || 1) : 1 }, by = p => Object.fromEntries(Object.keys(info.jobs).map(j => [j, $(p + j).value])); for (const k of Object.keys(names)) settings[k] = Number($("s-" + k).value); for (const k of Object.keys(info.choices)) if (RADIO.includes(k) || PICK[k]) settings[k] = RADIO.includes(k) ? (k === "answers" && radio(k) !== "long" ? "short" : radio(k)) : $("s-" + k).value;
  return { settings, agents: by("a-"), agent_models: by("m-"), prompts: by("p-") };
}
async function start() {
  const m = document.querySelector("input[name=model]:checked"), chapters = picked(); if (!m || !chapters.length) return count();
  starting = true; say(""); controls();
  try { const r = await call("/runs", { fork, model: m.value, chapters, ...choices(), ...($("name").value.trim() ? { name: $("name").value.trim() } : {}) }); open = r.id; byHand = false; R = K = stick = null; $("name").value = ""; await refresh(); say("Started. You can leave this page and come back.", "good"); setTimeout(() => { if (/^Started/.test($("say").textContent)) say(""); }, 8000); scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }
  catch (e) { say(e.message, "bad"); } finally { starting = false; controls(); }
}
/* One idea drives the lesson view: view() makes the whole lesson from the last two answers of the server, and morph() changes only what is different on the page.
   Nothing is thrown away and rebuilt, so the page never jumps, and an open list, a scroll position and the keyboard's place all stay where they were. */
const keyOf = n => n.nodeType === 1 ? n.getAttribute("data-k") : null;
function morph(a, b) {
  if (a.nodeType === 3) { if (a.data !== b.data) a.data = b.data; return a; }
  for (const x of [...a.attributes]) if (!b.hasAttribute(x.name) && x.name !== "open") a.removeAttribute(x.name);      // "open" belongs to the reader
  for (const x of [...b.attributes]) if (x.name !== "open" && a.getAttribute(x.name) !== x.value) a.setAttribute(x.name, x.value);
  if (a.nodeName === "PROGRESS" && a.value !== b.value) a.value = b.value; if (a.nodeName === "BUTTON" && !a.dataset.wait) a.disabled = b.disabled;
  kids(a, [...b.childNodes]); return a;
}
function kids(a, want) {
  want = want.filter(Boolean);   // a part that isn't there right now is left out: a browser takes only real nodes
  const old = [...a.childNodes], keyed = new Map(old.filter(keyOf).map(n => [keyOf(n), n])), free = old.filter(n => !keyOf(n)); let at = a.firstChild;
  for (const n of want) {
    const k = keyOf(n); let m = null; if (k) { m = keyed.get(k); if (m && m.nodeName !== n.nodeName) m = null; keyed.delete(k); } else { const i = free.findIndex(x => x.nodeName === n.nodeName); if (i >= 0) m = free.splice(i, 1)[0]; }
    const put = m ? morph(m, n) : n; if (put === at) at = at.nextSibling; else a.insertBefore(put, at);
  }
  const keep = new Set(); let c = a.firstChild; for (let i = 0; i < want.length; i++, c = c.nextSibling) keep.add(c); for (const n of [...a.childNodes]) if (!keep.has(n)) n.remove();
}
const clockText = x => Math.floor(Math.max(0, x) / 60) + ":" + String(Math.floor(Math.max(0, x)) % 60).padStart(2, "0");
const when = t => { const d = new Date(t || ""); return isNaN(d) ? "" : d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }); };
const plural = (n, one, many) => n.toLocaleString() + " " + (n === 1 ? one : many || one + "s"), quote = t => "“" + (t || "").replace(/\*\*/g, "").trim() + "”";
const frac = t => { const m = /^(\d+)\/(\d+)$/.exec(t || ""); return m && Number(m[2]) ? [Number(m[1]), Number(m[2])] : null; }, ofText = t => { const f = frac(t); return f ? f[0] + " of " + f[1] : "…"; };
const good = x => x.state === "right" || x.state === "fixed";
function table(head, rows) { return el("div", { class: "wrap", tabindex: "0", role: "region", "aria-label": head[0] + " table" }, el("table", {}, el("thead", {}, el("tr", {}, head.map(h => el("th", { scope: "col" }, h)))), el("tbody", {}, rows.map(r => el("tr", {}, r.map(c => c instanceof Node ? el("td", {}, c) : el("td", { class: /^[\d,/ .]+$/.test(String(c)) ? "n" : null }, String(c ?? "")))))))); }

// "Can't reach" is said only when nothing has come through for a while. One slow answer, or a fault in the page itself, is not that.
let gone = 0; const reached = () => { gone = lost = 0; }, missedIt = e => { if (!(e instanceof TypeError) && !/answered with an error \(5/.test(e.message)) return console.error(e); gone = gone || performance.now(); if (performance.now() - gone > 12000) lost++; };
let lifted = null, R = null, K = null, asking = false, lost = 0, show = "all", stick = null, told = "";

// ---------- what is happening, in one plain sentence ----------
const SAY = {
  open: ["Opening your lesson from its last save", "Everything it has fixed is still there. It goes straight on once the model is loaded."],
  choose: ["Finding out what it doesn’t know", "The ideas it misses most are the ones it will be taught."],
  know: ["Checking what it already knows", "What it gets right here is protected. If a repair moves one of them, it gets a small adjustment."],
  fact: ["Reading the fact first", "It reads the fact, then says it in its own words."],
  lesson: ["Asking every question before teaching", "Right answers are approved. Missed ones go to repair."],
  push: ["Teaching it the right words", "It is being helped here, so these are practice answers."],
  solve: ["Writing the lesson into its memory", "The lesson is made smaller and smaller, as long as the answers hold."],
  nudge: ["Guiding it to the right words", "The words it already had right are kept. Help starts at the first wrong one."],
  edit: ["Looking for the smallest change that fixes it", "It starts tiny and grows only if the answer doesn’t hold."],
  again: ["Asking again, with no help", "This is its own answer, from what it has learned."],
  same: ["Asking the first questions again", "The same questions as at the start, so you can compare."],
  old: ["Checking every old answer", "Its old answers are asked again after every change."],
  exam: ["Taking the sealed exam", "New questions it has never seen, with no help at all."],
  easier: ["Learning a shorter question first", "Two tries at the full question didn’t hold. It must get a new short one right, then it goes back."],
  block: ["Making it stick", "It has the right word, but only with help so far. Now it finds the place in the model that can keep it, so it says it by itself."],
  together: ["Teaching ideas together", "These ideas kept getting mixed up, so one lesson fixes all their questions at once."],
  adjust: ["Adjusting an old answer that moved", "The last fix moved it, so its spot gets the smallest change that puts it back."],
  size: ["Making it stick", "It finds a size where the answer comes by itself, then takes weights away until only the ones it needs are left."]
}; SAY.reload = SAY.exam; const ONE = { lesson: ["Asking one question", "If it is right, on to the next. If not, it is repaired right away."] };
const PRACTICE = ["push", "solve", "nudge", "edit"], WAITS = { teacher: ["The teacher is writing new questions", "Same ideas, new words, so it can’t just repeat what it heard."], reviewer: ["The reviewer is checking the questions", "Confusing or unfair ones are thrown out before they are used."], "exam writer": ["The exam is being written", "The exam writer hasn’t seen the lesson, and nobody sees the questions yet."], grader: ["The grader is reading the answers", "Other words count when they mean the same."] }; for (const k of ["reviewer", "grader"]) WAITS[k + " to read one answer"] = ["The " + k + " is reading this answer", "Was it fair, and is the new answer the right one? Nothing is changed before that is settled."];
const one = r => (r.settings || {}).way !== "together";   // one question at a time, or many together
function headline(r, t, past) {   // past: the last repair is over and other questions are being asked
  const f0 = !past && one(r) && r.board && r.board.deep && r.board.deep[0]; if (f0 && f0.done && r.board.deep.length === 1) return ["Fixed and saved", "It gives this answer by itself now. The next question comes in a moment."]; const m = t && ((one(r) && ONE[t.mode]) || (t.work && PRACTICE.concat("old").includes(t.mode) && SAY[t.work.step]) || SAY[t.mode]), w = /^waiting for the (.+?)(, second try)?$/.exec(r.status.busy || ""), words = t && (t.lines || []).length > 0; if (w && WAITS[w[1]] && !words) return WAITS[w[1]]; if (f0 && !f0.done && !words && !(t && t.work) && t && !PRACTICE.concat("old", "again").includes(t.mode)) return SAY.easier; if (m) return m;
  const at = r.board && r.board.stage; if (at === 6) return ["Getting ready for the exam", "What it learned is loaded fresh, so the exam tests only what was saved."]; return at === 5 ? ["Moving to the next repair", "Saved answers stay saved."] : ["Getting the model ready", "It works on a copy. Your own model is never changed."];
}

// ---------- the question, its answer, and the story of the repair ----------
function speaker(t) {
  const lines = (t && t.lines) || [], recent = [...((t && t.recent) || [])].reverse(); if (!lines.length && !recent.length) { stick = null; return null; }
  let x = stick && lines.find(l => l.q === stick.q); if (!x && stick && !stick.shown) { const done = recent.find(l => l.q === stick.q); if (done) { stick.shown = true; return { ...done, done: true }; } }   // stay with one question until its answer is in, then show how it went
  if (!x) x = lines.find(l => !l.done && l.text) || lines[0]; if (!x) return { ...recent[0], done: true }; stick = { q: x.q, shown: false }; return x;
}
// One question at a time: finished answers wait in line and are shown in order at reading pace, so nothing flashes past even when the model is quicker than the eye.
const PACE = 240, HOLD = 1400, MOST = 4; let typed = { key: "", shown: 0, at: 0 }, held = null, last = null, line = [], seen = null, moving = false;
function paced(x) {
  const key = (x.how || "") + x.q, now = performance.now(); if (typed.key !== key) typed = { key, shown: 0, at: 0 }; const w = (x.text || "").split(/\s+/).filter(Boolean);
  if (typed.shown < w.length && now - typed.at >= PACE) { typed.shown++; typed.at = now; } const all = w.length > 0 && typed.shown >= w.length;   // one word at a time, however many arrived together
  return { ...x, text: w.slice(0, typed.shown).join(" "), done: all && !!x.done, ok: all && x.done ? x.ok : undefined };
}
function inTurn(t) {
  const now = performance.now(), recent = t.recent || []; moving = true;
  if (seen === null) seen = recent.length ? recent[recent.length - 1].n : 0; for (const x of recent) if (x.n > seen) { seen = x.n; line.push({ ...x, done: true }); } if (line.length > MOST) line = line.slice(-MOST);
  if (held && now < held.until) return held.x; held = null;
  if (line.length) { const x = paced(line[0]); if (x.done) { held = { x, until: now + HOLD }; last = x; typed.key = ""; line.shift(); } return x; }
  const l = (t.lines || [])[0]; if (!l) { moving = false; return last; } const x = { ...l, how: t.mode }; if (PRACTICE.includes(t.mode) || t.mode === "old") { moving = false; return x; } last = null; return paced(x);
}
const forget = () => { typed = { key: "", shown: 0, at: 0 }; held = last = null; line = []; seen = null; };

// ---------- the map: the whole lesson in one row. One cell for each question, and the exam after it ----------
const CELL = { right: "knew", fixed: "fixed", fixing: "mend", missed: "miss", asked: "asked", open: "unread", aside: "aside" };
const graded = exams => exams.reduce((n, e) => n + (e.of || 0), 0);   // exam answers already scored
function lessonMap(r, x, t_) {
  const b = r.board || {}, at = b.stage; if (at === null || at === undefined || !b.rows) return null;
  const c = r.chapters[r.chapters.length - 1] || {}, exams = c.exams || [], sit = b.sit || {}, live = r.status.state === "running", L = b.rows.filter(y => y.kind === "lesson"), E = b.rows.filter(y => y.kind === "exam"), deep = (b.deep || []).filter(f => !f.closed), top = deep[0];
  const again = exams.length > 0 && at < 7 && live, sitting = at === 6 && sit.of, mine = E.slice(graded(exams)), on = Math.max(mine.length, sit.on || 0), inExam = !!top && top.kind === "exam", nowQ = top ? top.q : x && x.q, shown = again && at === 6 ? mine : exams.length ? E.slice(-(exams[exams.length - 1].of || 6)) : mine;
  const cell = (y, i) => { const here = live && (y ? y.q === nowQ && (at === 6 || inExam ? y.kind === "exam" : y.kind === "lesson") : at === 6 && (sit.on ? i === sit.on - 1 : i === mine.length && !!x && !x.done) && t_ === "exam"), st = y ? CELL[y.state] || "" : "", name = y ? (MARK[y.state] || MARK.asked)[0] : "Not asked yet";
    const inside = [el("span", { "aria-hidden": "true" }, st === "knew" || st === "fixed" ? "✓" : st === "miss" ? "×" : st === "unread" ? "?" : st === "aside" ? "–" : String(i + 1))];
    return y && y.state !== "waiting" ? el("button", { type: "button", class: "cell " + st + (here ? " here" : ""), "data-act": "look", "data-v": "q:" + y.kind + ":" + y.q, title: y.q, "aria-label": "Question " + (i + 1) + ", " + name.toLowerCase() + (here ? ", being worked on now" : "") + ". See its story", "data-k": "c" + i }, inside) : el("span", { class: "cell" + (!y && at === 6 && i < on - 1 ? " asked" : "") + (here ? " here" : ""), "data-k": "c" + i }, inside); };
  const thin = L.length > 16, asked = Math.max(L.findIndex(y => y.q === nowQ) + 1, L.filter(y => y.state !== "waiting").length), ok = L.filter(good).length;
  const leg = (key, name, note, cells, past, here) => el("li", { class: "leg " + key + (past ? " past" : "") + (here ? " on" : ""), "aria-current": here ? "step" : null, "data-k": key }, el("p", {}, el("b", {}, (past ? "✓ " : "") + name), note && el("span", {}, note)), cells);
  const slots = n => Array.from({ length: n }, (_, i) => cell(shown[i], i)), many = (sitting && sit.of) || (exams.length && exams[exams.length - 1].of) || 0;
  return el("ol", { class: "map" + (thin ? " thin" : "") + (at === 6 || inExam ? " sitting" : ""), "aria-label": "The whole lesson", "data-k": "map" },
    leg("ready", "Get ready", "", el("div", { class: "cells" }, [0, 1, 2].map(i => el("span", { class: "cell prep" + (at > i ? " knew" : live && at === i ? " here" : ""), "aria-hidden": "true" }))), at > 2, live && at <= 2),
    leg("asks", "Questions", !L.length ? "" : asked < L.length && asked && live ? "on " + asked + " of " + L.length : ok + " of " + L.length + " right", el("div", { class: "cells" }, thin ? L.map((y, i) => el("span", { class: "cell " + (CELL[y.state] || ""), "data-k": "c" + i })) : L.length ? L.map(cell) : Array.from({ length: 8 }, () => el("span", { class: "cell" }))), at > 5 || (again && !live), live && at >= 3 && at <= 5 && !inExam),
    leg("exam", "Exam" + (again && at === 6 ? " " + (exams.length + 1) : ""), many ? (exams.length && !(at === 6 && live) ? exams[exams.length - 1].score + " of " + exams[exams.length - 1].of : "on " + Math.min(many, sit.on || mine.length + (x && !x.done ? 1 : 0)) + " of " + many) : "sealed until the end", el("div", { class: "cells" }, many ? slots(many) : Array.from({ length: 6 }, () => el("span", { class: "cell sealed" }))), c.status === "passed", live && (at === 6 || inExam)));
}

// ---------- an answer under repair: what is already right sits under the question, and the white box holds only the part being fixed ----------
const tidyText = t => (t || "").replace(/\*\*|__/g, "");   // the model's own bold marks are not words
const reach = (of, c) => Math.ceil(of * Math.min(90, (c || {}).mark || 100) / 100);   // the score that passes: 90%, or the finish mark when that is lower
const lengthy = t => (t || "").length > 90 ? " lengthy" : "";
/* The kept words, in one strip across the top of the white box. Once the fix holds, the whole answer stands here. */
const strip = (label, text, more) => el("div", { class: "keep", "data-k": "keep" }, el("p", { class: "tab" }, label), el("p", { class: "line" + lengthy(text + (more || "")) }, tidyText(text), more && el("b", {}, " " + tidyText(more).trim())));
const sentence = t => { t = tidyText(t).trim(); return t && t[0].toUpperCase() + t.slice(1).replace(/[.\s]+$/, "") + "."; };
function fix_(sl, said, x, ok, how) {
  const kept = (sl.kept || "").trim(), early = !!(kept && x && x.text && kept.startsWith(x.text.trim())), cut = t => (kept && t.startsWith(kept) ? t.slice(kept.length) : t).trimStart(), n = kept ? kept.split(/\s+/).length : 0, was = (said || "").trim().slice(kept.length).trim(), short = !was;
  const now = early ? "" : cut(x && x.text ? x.text : ok && ok.text ? ok.text : ""), next = early ? "" : (x && x.next) || "", word = tidyText(sl.wrong).replace(/[.,!?]+$/, "");
  return [el("p", { class: "who" }, how), el("dl", { class: "swap" + lengthy(was.length > now.length ? was : now), "data-k": "swap" }, el("dt", {}, "Was"), el("dd", {}, short ? el("span", { class: "bad" }, "It stopped here, too soon") : el("s", {}, tidyText(was))), el("dt", {}, now || next ? "Now" : "Needs"), el("dd", {}, el("b", { class: x && !x.still ? "typing" : null }, tidyText(now), next || (now ? "" : sl.want))), sl.reason && [el("dt", {}, "Why"), el("dd", { class: "why" }, sentence(sl.reason))]),
    sl.kindest && el("p", { class: "from" }, "Judged as a second grader would be. The kindest reading, " + quote(tidyText(sl.kindest).replace(/[.\s]+$/, "")) + ", still doesn't answer it."),
    el("p", { class: "from" }, short ? "Repair starts where it stopped" : ["Repair starts at ", el("b", {}, quote(word))], ", word " + (n + 1) + (sl.token ? ", token " + sl.token + " from the beginning" : "") + ".")];
}
// What a finished repair cost, in three numbers. It takes the place of the search it just did.
function receipt(f) {
  const n = f.seconds || 0, list = [f.weights && [Number(String(f.weights).replace(/,/g, "")).toLocaleString(), "weights changed"], n > 0 && [n < 60 ? String(n) : clockText(n), n < 60 ? "seconds" : "minutes"], f.adjusted && [f.adjusted[0].toLocaleString(), (f.adjusted[0] === 1 ? "old answer" : "old answers") + " moved, adjusted with " + plural(f.adjusted[1], "weight")], f.kept && [f.kept, "old answers held"]].filter(Boolean);
  return el("div", { class: "work", "data-k": "work" }, list.length > 0 && el("ul", { class: "receipt" }, list.map(([a, b]) => el("li", {}, el("b", {}, a), " " + b))));
}
function track(f, at) {   // at: the step the title is about, while it works on it
    // f: { old, group, many, block, weights, kept, by, saved }
  const small = !!(f.weights || f.by), steps = [[f.old ? "Moved" : "Missed", true, f.many > 1 ? plural(f.many, "answer") : ""], ["Right word", !!f.ok || !!f.block || small, f.ok && !f.old ? "approved" : ""], ["Best spot", !!f.block || small, f.block ? "block " + f.block : ""], ["Smallest fix", f.group ? !!f.by : small, f.weights ? f.weights + " weights" : ""], ["Old answers", !!(f.kept || f.by), f.kept || ""], ["Fixed and saved", !!f.saved, f.saved ? "at " + clockText(f.saved) : ""]], here = at ?? steps.findIndex(s => !s[1]);
  return el("ol", { class: "track", "data-k": "track", "data-now": here < 0 ? "All 6 steps done: fixed and saved" : "Step " + (here + 1) + " of 6: " + steps[here][0].toLowerCase() }, steps.map(([name, ok, note], i) => el("li", { class: i === here ? "here" : (at === undefined ? ok : i < here) ? "past" : null, "aria-current": i === here ? "step" : null }, el("b", {}, name), el("small", {}, ok ? note : ""))));
}
// The slow steps. Each try gets its own chip, so there is always something that moved, and the seconds tick in the page itself.
// An old answer being checked while a repair is open. The question under repair keeps its place.
const aside = x => x && el("p", { class: "aside", "data-k": "aside" }, "Checking an old answer: " + x.q + " ", el("b", {}, x.text || "…"));
function lanes(of, look, say, num) {   // every block of the model in a row, the first on the left: what each one can do, and where the work is
  return el("ul", { class: "blocks", "aria-label": "Blocks of the model" }, Array.from({ length: of }, (_, b) => el("li", { "data-k": "b" + b, class: look(b), title: "Block " + b + ": " + say(b), "aria-label": "Block " + b + ", " + say(b) }, el("small", {}, String(b)), el("b", {}, num(b) ? String(num(b)) : ""))));
}
function working(w, got) {
  if (!w) return null; const secs = Math.floor((w.seconds || 0) + (performance.now() - got) / 1000), time = secs > 1 ? ", " + plural(secs, "second") : "";
  const parts = w.parts && el("ol", { class: "parts", "aria-label": "Steps of this group lesson" }, w.parts.map((p, i) => el("li", { "data-k": "g" + i, class: i < w.at ? "done" : i === w.at ? "on" : null, "aria-current": i === w.at ? "step" : null }, p)));
  if (w.step === "together") return el("div", { class: "work", "data-k": "work" }, w.names && w.names.length > 0 && el("p", {}, "One lesson for ", el("b", {}, w.names.join(", ")), ", " + plural(w.many || 0, "question") + " at once."), parts, el("p", { class: "on" }, w.line + time));
  if (w.step === "old") return el("div", { class: "work", "data-k": "work" }, parts, w.parts && el("p", { class: "aside" }, "A new lesson can nudge an old answer, so each one is asked again. Different words are fine, a wrong answer gets fixed."), el("p", {}, "Asking its old answers again: ", el("b", {}, w.done + " of " + w.of), w.right < w.done ? ", " + (w.done - w.right) + " moved" : ", all still right"), el("progress", { max: w.of, value: w.done, "aria-label": "Old answers asked again" }), w.on && el("p", { class: "on" }, w.on[0] + " ", el("b", {}, w.on[1])));
  if (w.step === "map") { const won = new Map((w.tried || []).map(([b, ok, n]) => [b, n])), now = new Set(w.now || []), few = Math.min(...won.values()); return el("div", { class: "work", "data-k": "work" }, el("p", {}, (now.size ? "Trying " + plural(w.size, "weight") + " in block" + (now.size > 1 ? "s " : " ") + [...now].sort((a, b) => a - b).join(", ").replace(/, (\d+)$/, " and $1") : "Checking what each block can do") + ". " + (won.size ? plural(won.size, "block") + " can turn this answer so far" : "None turns this answer yet") + time), lanes(w.blocks, b => won.has(b) ? (won.get(b) === few ? "best" : "yes") : now.has(b) ? "on" : null, b => won.has(b) ? "right with " + plural(won.get(b), "weight") : now.has(b) ? "being tried" : (w.done || []).includes(b) ? "not enough yet" : "not tried", b => won.get(b))); }
  const of = w.all || [], tried = new Map(w.tried || []), spot = w.step === "block", best = spot ? w.pick || w.best : null;
  const can = new Map(w.step === "size" ? w.can || [] : []), lane = !spot && w.row && w.block !== undefined && lanes(w.row, b => (can.has(b) ? (b === w.block ? "best" : "yes") : "") + (b === w.block ? " here" : "") || null, b => (b === w.block ? (w.step === "adjust" ? "an old answer is being adjusted here" : "the fix goes here") : "") + (can.has(b) ? (b === w.block ? ", " : "") + "right on the map with " + plural(can.get(b), "weight") : b === w.block ? "" : "not in use"), b => can.get(b));
  let rest = w.none ? "No small change held in block " + w.block + ", so other places are tested." : w.pick ? "Block " + w.pick + " works best, so the fix goes there." : spot ? "Testing place " + (tried.size + 1) + " of " + of.length + ": block " + w.now + time : "Block " + w.block + (w.works === false ? " comes closest, so it gets more weights. " : " works, so the fix goes there. ") + (tried.has(w.now) ? "" : "Now with " + plural(w.now, "weight") + time);
  if (w.step === "adjust") rest = (w.line || "Adjusting an old answer") + ". The new answer is held while this one is put back. " + (w.cut ? w.cut[0].toUpperCase() + w.cut.slice(1) : "Trying " + plural(w.now, "weight")) + time;
  if (!spot && (w.tried || []).some(x => x[2] !== undefined && x[2] !== null)) return el("div", { class: "work", "data-k": "work" }, el("p", {}, rest), lane, el("ul", { class: "alone", "aria-label": "What it says by itself at each size" }, w.tried.slice(-3).map(([n, ok, said, lost]) => el("li", { "data-k": "t" + n, class: ok ? "yes" : lost ? "near" : "no" }, el("b", {}, plural(n, "weight")), el("span", {}, "By itself it said ", el("q", {}, said || "nothing"), ok ? lost === null || lost === undefined ? ". Right. Its old answers are asked next" : ". Right" + (lost ? ", and " + plural(lost, "old answer") + " moved, adjusted next" : ", and every old answer held") : lost ? ". " + plural(lost, "old answer") + " moved" : ". Not yet")))));
  const mark = k => k === best ? "best" : tried.get(k) ? "yes" : "no", say = { best: spot && w.pick ? "best" : "best so far", yes: "works", no: spot ? "won’t hold it" : "too small" };
  return el("div", { class: "work", "data-k": "work" }, el("p", {}, rest), lane, el("ul", { class: "tries", "aria-label": spot ? "Places tested" : "Sizes tested" }, of.map(k => el("li", { "data-k": "t" + k, class: tried.has(k) ? mark(k) : k === w.now ? "on" : null }, el("b", {}, String(k)), el("small", {}, tried.has(k) ? say[mark(k)] : k === w.now ? "testing" : "")))));
}
function story(r) {
  if (one(r)) { const f = r.board && r.board.deep && r.board.deep[0]; return f ? { ...f, row: r.board.rows.find(x => x.q === f.q), group: !!f.group, many: f.many || 1, old: f.kind === "old" } : null; }
  const b = r.board, ev = (b && b.events) || [], at = b && b.stage; if (at !== 4 && at !== 5) return null; let i = -1; ev.forEach((e, n) => { if (e.kind === "try" && /^(Repair started|Bringing back|Adjusting|Teaching|Stuck)/.test(e.text)) i = n; }); if (i < 0) return null;
  const head = ev[i], part = ev.slice(i), last = k => part.filter(e => e.kind === k).pop(), n = b.now, q = head.q || (n && n.q), row = b.rows.find(x => x.q === q), group = /^Teaching/.test(head.text), trim = last("trim"), hit = last("fixed"), save = last("saved"), look = part.filter(e => /[Bb]lock \d+/.test(e.text || "")).pop(), num = trim && /([\d,]+) weights/.exec(trim.text), blk = look && /[Bb]lock (\d+)/.exec(look.text);
  const next = save && ["old", "lesson", "new", "exam"].map(k => b.rows.find(x => x.kind === k && (x.state === "missed" || x.state === "fixing") && x.q !== q)).find(Boolean);
  return { q, row, group, many: n ? n.count : 1, old: !!row && row.kind === "old", block: !group && blk ? blk[1] : "", weights: num ? num[1] : "", by: hit ? hit.by || "the answer key" : "", saved: save ? save.at : 0, done: !!save, next, slip: n && n.slip, said: (n && n.reply) || (row && row.first) };
}


// ---------- the stage: one question, its words, and the one step it is on ----------
const WHY = { easier: "Two tries at UP didn’t hold, so it learns this shorter one first.", broke: "Fixing UP moved this old answer, so its spot gets a small adjustment now.", split: "Too many at once, so it takes a smaller group." };
// Every test makes the model say the right answer again. It is written out once, and then it stays while the tests go on.
let answer = { id: null, q: "", text: "" };
function steady(f, x) {
  const id = f.id ?? f.q, text = ((x.text || "") + (x.next || "")).trim(); if (answer.id !== id || answer.q !== x.q) answer = { id, q: x.q, text: "" }; if (f.ok && f.ok.text) return { ...x, text: f.ok.text, next: "", still: true }; if (text.length > answer.text.length) answer.text = text;
  return { ...x, text: answer.text, next: "", still: text.length < answer.text.length };
}
/* The chapter being taught, from the lesson itself: right for an older lesson too, and it moves on with a set. */
const nowOn = r => { const c = r.chapters.find(c => c.number === r.status.chapter) || r.chapters.find(c => c.status !== "passed") || r.chapters[r.chapters.length - 1]; return (c && c.title) || r.status.title || "This lesson"; };
function stage(r, t, x) {
  const s0 = story(r), help = t && (PRACTICE.includes(t.mode) || (one(r) && t.mode === "old" && !!s0 && !s0.done)), side = t && (help || t.mode === "old"), past = s0 && s0.done && x && x.q !== s0.q && !side, [title0, why0] = one(r) && r.status.busy === "waiting for the teacher" && ((r.board && r.board.deep) || []).some(g => !g.done && !g.closed && g.slip) ? ["Two tries didn’t hold, so the teacher writes a shorter question", "It learns the shorter one first, then comes back to this one."] : past && t.mode === "lesson" && t.of > 1 && r.board.rows.some(y => y.q === x.q && good(y)) ? ["Asking its questions again", "Each one is asked once more with no help, to see that the answers stayed."] : headline(r, t, past), s = past ? null : s0, all = past ? [] : (r.board && r.board.deep) || [], deep = all.filter(f => !f.closed), closed = all.filter(f => f.closed), more = t ? (t.lines || []).length - 1 : 0, group = t && t.of > 1 && !help;
  const f = deep.length > 1 ? deep[deep.length - 1] : null, above = f && deep[deep.length - 2], up = deep.length > 2 ? "step " + (deep.length - 2) : above && above.group ? "the lesson" : "the main question", end = f && f.done, it = f || s, sl = it && !it.group && !it.done && it.slip;
  const title = end ? "That one is fixed" : f && f.failed ? "Leaving this one for later" : f && help && (!t.work || t.work.step === "adjust") && f.why === "broke" ? "Adjusting an old answer that moved" : f && help && !t.work && f.why === "easier" ? "Learning a shorter one first" : title0, why = end ? (above.done ? "The old answer is right again, and the new one stays." : "Now back to " + up + ".") : f && f.failed ? "No small change held this time. It stays on the list and gets another turn." : f ? (f.why === "broke" && above.group ? "The lesson moved this old answer, so its spot is adjusted now." : (WHY[f.why] || why0).replace(/^UP/, up[0].toUpperCase() + up.slice(1)).replace("UP", up)) : it && it.kind === "exam" && !it.done ? "It missed this in the exam, so it is repaired. The next exam asks new questions." : why0;
  const mine = x && (!f || x.q === f.q) && !(it && (!it.group || it.done) && (side || !it.done) && x.q !== it.q), other = x && !mine && one(r) && t && t.mode === "old" && !(t.work && t.work.step === "old") ? x : null, q = f ? (f.group && !f.done ? plural(f.many, "missed answer") + " taught together" : f.q) : (mine && x.q) || (s && (s.group && !s.done ? plural(s.many, "missed answer") + " taught together" : s.q)) || (x && x.q), who = nowOn(r) + (help ? ", practising with help" : ""), done = !!(it && it.done && it.reply), ok = mine && x.ok;
  const loose = one(r) && q && (((f || s || {}).first) || ((r.board && r.board.rows) || []).filter(y => y.q === q && y.asked_first).map(y => y.asked_first)[0]);
  const busyOn = one(r) && t && it && !it.done && (it.slip || (t.work && t.work.step === "adjust") || (it.group && t.work && t.work.parts)) ? t.work : null; if (mine && help && busyOn && it.slip && busyOn.step !== "old" && x.q === it.q) x = steady(it, x);
  const words = mine && !help ? el("p", { class: "words own" + lengthy(x.text) + (x.done ? "" : " typing") }, tidyText(x.text) || el("span", { class: "sr" }, "Thinking")) : mine ? el("p", { class: "words typing" + lengthy(x.text) }, tidyText(x.text), x.next && el("b", {}, x.next)) : done ? el("p", { class: "words own" + lengthy(it.reply) }, tidyText(it.reply)) : null;
  const fixing = sl && !(mine && !help && !x.done) && !(mine && !help && ok), whole = done && it.slip && (it.slip.kept || "").trim() && it.reply.startsWith(it.slip.kept.trim()) && !(mine && !x.done);
  const kept = fixing && (sl.kept || "").trim() ? strip("Kept so far", sl.kept.trim()) : whole ? strip("Its answer now", it.slip.kept.trim(), it.reply.trim().slice(it.slip.kept.trim().length)) : null;
  const slab = whole ? [el("p", { class: "who" }, who), it.said && el("dl", { class: "swap" + lengthy(it.said), "data-k": "swap" }, el("dt", {}, "Was"), el("dd", {}, el("s", {}, tidyText(it.said.trim().slice(it.slip.kept.trim().length)).trim() || "It stopped too soon")), it.reason && [el("dt", {}, "Why"), el("dd", { class: "why" }, sentence(it.reason))])] : fixing ? fix_({ ...sl, reason: it.reason, kindest: it.kindest }, it.said, mine && help ? x : null, it.ok, who) : [el("p", { class: "who" }, !q && r.status.busy ? r.status.busy[0].toUpperCase() + r.status.busy.slice(1) : who), words || el("p", { class: "words resting" }, el("span", { class: "dots", "aria-hidden": "true" }, el("i", {}), el("i", {}), el("i", {})))];
  const verdict = mine && x.fair && x.ok && !help ? el("span", { class: "tag good" }, "✓ Fair answer, so it counts") : x && x.done && x.ok === null && mine && !help ? el("span", { class: "tag wait" }, "Being read for its meaning") : mine && typeof x.ok === "boolean" && !help ? el("span", { class: "tag " + (x.ok ? "good" : "bad") }, x.ok ? "✓ Right" : t && t.mode === "choose" ? "Doesn’t know this yet" : one(r) && t && t.mode !== "exam" ? "× Missed, repair starts now" : "× Missed, goes to repair") : done && it.by && (!mine || tidyText(x.text) === tidyText(it.reply)) ? el("span", { class: "tag good" }, it.saved ? "✓ Fixed and saved" : "✓ Right by itself") : sl && it.ok && help ? el("span", { class: "tag good" }, "✓ Right word, with help") : null;
  const swap = it && it.ok && it.ok.change, only = swap && (swap[0] && swap[1] ? ["Its own sentence stays. Only ", el("s", {}, quote(swap[0])), " changes, to ", el("b", {}, quote(swap[1])), ". "] : swap[0] ? ["Its own sentence stays, without ", el("s", {}, quote(swap[0])), ". "] : ["Its own sentence stays, with ", el("b", {}, quote(swap[1])), " added. "]);
  const by = sl && it.ok && help && !done ? el("p", { class: "from by" }, only, "Approved by " + it.ok.by + "." + (it.ok.why && it.said && !it.reason ? " What was wrong" + (it.said.length > 60 ? "" : " with " + quote(it.said)) + ": " + it.ok.why[0].toLowerCase() + it.ok.why.slice(1).replace(/[.\s]+$/, "") + "." : "")) : null;
  const was = done && it.said && el("p", { class: "from" }, !whole && ["It used to say ", el("s", {}, quote(it.said)), ". "], "Checked by " + it.by + "."), work = working(busyOn, t && t.got);
  return el("section", { class: "stage" + (f ? " dive d" + Math.min(3, deep.length - 1) : ""), "aria-label": "Happening now", "data-k": "stage" },
    el("div", { class: "now" }, el("h3", {}, title), el("p", {}, why)),
    f && el("ol", { class: "above", "aria-label": "Questions waiting for this one" }, deep.slice(0, -1).map((g, i) => el("li", { "data-k": "up" + i }, el("b", {}, i ? "Step " + i : g.group ? "The lesson" : g.kind === "exam" ? "Exam question" : "Main question"), el("span", {}, g.group ? plural(g.many, "missed answer") + " taught together" : g.q), el("em", {}, g.done ? "Fixed" : "Waiting")))),
    el("div", { class: "box", "data-k": "box" }, f && el("p", { class: "boxname" }, "Step " + (deep.length - 1) + (f.why === "broke" ? ": an old answer that moved" : f.why === "easier" ? ": a shorter question" : ": a smaller group")),
      q ? el("p", { class: "ask-q" }, q) : null, loose && el("p", { class: "loose", "data-k": "loose" }, "First asked as " + quote(loose.q) + " It said " + quote(loose.reply) + ", which is fair but not the exact name, so it is asked in clearer words."), el("div", { class: "answer" + (kept ? " split" : ""), "data-k": "answer" }, kept, el("div", { class: "slab" + (sl || was ? "" : " free") + (help ? " helped" : "") + (verdict && (done || x.ok) ? " yes" : "") }, slab, el("p", { class: "verdict" }, verdict), by, was))),
    group ? el("div", { class: "count" }, el("progress", { max: 1, value: Math.min(1, t.done / t.of), "aria-label": "Questions answered" }), el("span", {}, Math.min(t.done, t.of) + " of " + t.of + (one(r) && t.mode === "lesson" ? " asked" : t.mode === "old" ? " old answers asked again" : " answered") + (more > 0 ? ", " + (more + 1) + " at a time" : ""))) : null,
    !/^waiting for/.test(r.status.busy || "") && it && (it.slip || it.group || it.done) && !(f && f.failed) ? [aside(other), work || (it.done ? receipt(it) : el("div", { class: "work", "data-k": "work" }, el("p", {}, closed.length && !f ? [el("b", {}, "Fixed on the way: "), closed.map(g => g.q).join(" ")] : it.weights ? "Now it has to give the answer with no help." : t && t.mode === "solve" ? "One lesson for the whole idea, so this question and its other wordings are learned together." : it.block ? "Next it looks for the smallest change that holds." : "Next it tries a small change in a few places, and keeps the one that helps most."))), track({ old: it.kind === "old", ...it, block: it.block || (busyOn && busyOn.block) }, it.done || !t ? undefined : busyOn ? { block: 2, size: 3, adjust: 3, together: 3, old: 4 }[busyOn.step] : ["solve", "edit"].includes(t.mode) ? 3 : it.group && t.mode === "old" ? 4 : help && !it.block ? (it.ok ? 2 : 1) : undefined)] : null);
}

// ---------- the panel: six numbers, always in the same place. Press one and its details open right there ----------
let look = null;
const quietFor = t => t ? Math.max(0, t.now - (t.beat || t.now)) : 0;
function figures(r) {
  const b = r.board || {}, rows = b.rows || [], c = r.chapters[r.chapters.length - 1] || {}, L = rows.filter(x => x.kind === "lesson"), N = rows.filter(x => x.kind === "new"), ok = L.filter(good).length, live = r.status.state === "running", ex = c.exams || [], last = ex[ex.length - 1], sit = b.sit || {}, sat = b.stage === 6 && live && rows.some(x => x.kind === "exam") || b.stage === 6 && live && sit.on ? rows.filter(x => x.kind === "exam").slice(graded(ex)) : null;
  const old = (live ? b.old : null) || (c.protected ? [c.held, c.protected] : b.old || null), unasked = b.unasked === true, fixed = L.filter(x => x.state === "fixed"), wait = waiting(r), now_ = wait.filter(x => x.state === "fixing").length, unread = wait.filter(x => x.state === "open").length, later = wait.filter(x => x.later && x.state === "missed").length, rest = wait.length - now_ - unread - later, used = Object.values(r.calls || {}).reduce((a, n) => a + n, 0), most = r.calls_most ?? (r.settings || {}).max_calls, save = (b.events || []).filter(e => e.kind === "saved").pop();
  return [
    ["right", "Questions right", L.length ? ok + " of " + (live ? L.filter(x => x.state !== "waiting").length : L.length) : "…", [fixed.length > 0 && el("i", { class: "sw", "aria-hidden": "true" }), [fixed.length > 0 && fixed.length + " fixed here", live && ok < L.length && L.some(x => x.state === "waiting") && L.filter(x => x.state === "waiting").length + " still to ask", N.length > 0 && N.filter(good).length + " of " + N.length + " new wordings"].filter(Boolean).join(", ") || (L.length ? "Knew every one" : "Not asked yet")], L.length ? ok / L.length : null, ""],
    ["old", "Old answers held", unasked ? "Not checked yet" : old && old[1] ? old[0] + " of " + old[1] : "…", unasked ? (live ? "Asked once, before the first repair" : "Nothing was changed, so none were asked") : old && old[0] < old[1] ? plural(old[1] - old[0], "is", "are") + " being adjusted" : "What it knew before this lesson", !unasked && old && old[1] ? old[0] / old[1] : null, old && old[0] < old[1] ? "wait" : ""],
    ["weights", "Weights changed", c.changed ? c.changed.toLocaleString() : "None yet", save ? "Last saved at " + clockText(save.at) : "Your own model stays as it is", null, ""],
    ["review", "Fixed", String(mended(r).length), !wait.length ? (mended(r).length ? "Every miss so far is fixed" : "No misses so far") : !live ? plural(wait.length, "answer") + (r.can_go_on ? " to go when you press Resume" : (r.status || {}).state === "queued" ? " to go when it starts" : " still open") : andList([now_ > 0 && now_ + " being fixed now", unread > 0 && unread + " not graded yet", later + rest > 0 && later + rest + " more to go"].filter(Boolean)), null, wait.length ? "wait" : ""],
    ["exam", "Exam", sat ? (sat.length ? sat.filter(good).length + " right so far" : "Question " + (sit.on || 1)) : last ? last.score + " of " + last.of : "Sealed", sat ? (sat.length ? "Out of " + sit.of + " questions" : "Of " + sit.of + ". The score comes at the end") : last ? (last.of < 10 ? "Too few questions to pass" : "It needs " + reach(last.of, c)) : "Nobody has seen it yet", null, last && !sat && (last.of < 10 || last.score < reach(last.of, c)) ? "wait" : ""],
    ["agents", "Helper calls", used + (most ? " of " + most : ""), most ? "To write, check and grade" : "No limit, all counted", null, ""]];
}
/* Do its explanations stay as full as they were? Counted in words over the fixed ones, and over old answers that are right in new words. */
function full(r, m) {
  const c = r.chapters[r.chapters.length - 1] || {}, n = t => (t || "").split(/\s+/).filter(Boolean).length, L = [...m.filter(x => x.was && x.now), ...(c.new_words || [])].filter(x => n(x.was) >= 8 || n(x.now) >= 8); if (!L.length) return null;
  const mean = k => Math.round(L.reduce((a, x) => a + n(x[k]), 0) / L.length); return "Its longer answers had " + mean("was") + " words on average before, and have " + mean("now") + " now.";
}
// Every answer that was wrong and is right now: what it said first and what it says now, both from that question's own record. The newest first.
function mended(r) {
  const b = r.board || {}, last = new Map((b.done || []).map(x => [(x.kind || "lesson") + x.q, x]));
  return (b.rows || []).filter(x => x.state === "fixed").map(x => ({ q: x.q, was: x.wrong || x.first, now: x.reply, kind: x.kind, at: x.fixed_at || 0, nums: last.get(x.kind + x.q) })).sort((a, c) => c.at - a.at);
}
// Everything it still owes: each answer that isn't right yet, the review list, and what was carried over because it never held. While it works and after it ends.
function waiting(r) {
  const out = new Map(), rows = (r.board && r.board.rows) || [];
  for (const c of r.chapters) { for (const x of c.review || []) out.set(x.q, x); for (const x of c.open_repairs || []) { const q = typeof x === "string" ? x : x.q || (Array.isArray(x) ? x[0] : ""); if (q && !out.has(q)) out.set(q, typeof x === "object" && !Array.isArray(x) ? x : { q }); } }
  if (r.status.state !== "done") for (const x of rows) if (x.kind === "lesson") { if (["missed", "fixing", "open"].includes(x.state)) out.set(x.q, { ...out.get(x.q), ...x }); else if (good(x)) out.delete(x.q); }
  return [...out.values()];
}
const andList = l => l.length < 2 ? l.join("") : l.slice(0, -1).join(", ") + " and " + l[l.length - 1];
/* What is left, in the order it comes. Said while a lesson works, in the question before Stop, and after it. */
function left(r) {
  const b = r.board || {}, L = (b.rows || []).filter(x => x.kind === "lesson"), ask = L.filter(x => x.state === "waiting").length, wait = waiting(r), n = wait.length, later = wait.filter(x => x.later).length, at = b.stage;
  if (!L.length || at === null || at === undefined || at < 3) return ["its questions", "a repair for each one it misses", "a sealed exam"];
  if (at === 7) return []; if (at === 6 && r.status.state === "running") return ["its exam score"];
  return [ask > 0 && plural(ask, "question") + " to ask", n > 0 && plural(n, "answer") + " to fix" + (later && later < n ? ", " + later + " of them in a group lesson" : later ? " in a group lesson" : ""), "a check of every old answer", "the sealed exam"].filter(Boolean);
}
const undone = r => { const w = waiting(r), n = w.filter(x => x.state !== "open").length, unread = w.length - n, ask = ((r.board || {}).rows || []).filter(x => x.kind === "lesson" && x.state === "waiting").length, sat = ((r.chapters[r.chapters.length - 1] || {}).exams || []).length; return andList([n > 0 && plural(n, "answer") + " still wrong", unread > 0 && plural(unread, "answer") + " not graded yet", ask > 0 && plural(ask, "question") + " not asked", sat ? "the next exam" : "the exam"].filter(Boolean)); };
// Every repair in plain numbers: how long it took, how many weights it changed, and how many old answers it held.
const took = s => s < 100 ? plural(s, "second") : clockText(s) + " minutes", sums = x => [took(x.seconds), x.weights > 0 && plural(x.weights, "weight"), x.old && x.old[0] + " of " + x.old[1] + " old answers held"].filter(Boolean).join(", ");
function repairs(b) {
  const L = b.done || []; if (!L.length) return null; const mid = L.map(x => x.seconds).sort((a, c) => a - c)[Math.floor(L.length / 2)];
  return [el("h4", {}, plural(b.done_n || L.length, "repair") + " saved" + (L.length > 2 ? ", half of them in " + took(mid) + " or less" : "")), el("ul", { class: "fixes" }, [...L].reverse().map(x => el("li", { "data-k": "f" + x.at + x.q }, el("b", {}, x.why === "lesson" ? plural(x.many, "missed answer") + " taught together" : x.q), x.why !== "lesson" && x.reply && el("span", {}, el("s", {}, quote(x.said)), " is now " + quote(x.reply)), el("span", { class: "sums" }, (x.why === "simpler step" ? "Easier step. " : x.why === "old answer" ? "Old answer adjusted. " : "") + sums(x)))))];
}
const facts = list => el("dl", { class: "facts" }, list.filter(x => x[1]).map(([a, b]) => el("div", {}, el("dt", {}, a), el("dd", {}, b)))), none = t => el("p", { class: "hint" }, t);
/* a missed exam question once it was fixed: the new wordings it had to get right, and its little story */
function afterMiss(a) {
  const said = (L, one) => L.map(h => one + (h === null ? " not read yet" : h ? " right by itself" : " missed, then repaired")).join(", ");
  if (!a.wordings.length && !a.stories.length) return a.done ? "Fixed." : "Next, once it is fixed: " + a.need + (a.need === 1 ? " new wording" : " new wordings") + " and a little story.";
  return "Then: " + [said(a.wordings, "new wording"), said(a.stories, "little story")].filter(Boolean).join("; ") + ".";
}
function details(r) {   // the title and the body of what was pressed
  const b = r.board || {}, rows = b.rows || [], c = r.chapters[r.chapters.length - 1] || {}, live = r.status.state === "running", L = rows.filter(x => x.kind === "lesson");
  if (look.startsWith("q:")) { const [, kind, ...q] = look.split(":"), x = rows.find(y => y.kind === kind && y.q === q.join(":")); return x ? ["This question", [el("p", { class: "ask-q" }, x.q), el("p", {}, tagOf(x)), tale(x)]] : ["This question", none("It isn’t on the board any more.")]; }
  if (look === "right") return ["Questions", [el("ul", { class: "ideas" }, (c.ideas || []).map(i => { const mine = L.filter(x => x.idea === i.term), n = mine.filter(good).length; return mine.length ? el("li", {}, el("span", {}, i.term), el("b", {}, n + " of " + mine.length), el("progress", { max: 1, value: n / mine.length, "aria-hidden": "true" })) : null; })), questions(r, "lesson"), rows.some(x => x.kind === "new") && [el("h4", {}, "New wordings it was never taught"), questions(r, "new")]]];
  if (look === "old") return ["Old answers", [none("What it knew before the lesson. All of them are asked again after every change."), facts([["Held now", b.old && b.old[0] + " of " + b.old[1]], ["Right in new words", (c.new_words || []).length || null], ["Everyday questions held", c.everyday && c.everyday[0] + " of " + c.everyday[1]], ["Reasoning puzzles", c.reason && c.reason.of > 0 && (c.reason.after ?? c.reason.before) + " of " + c.reason.of + (c.reason.after !== undefined && c.reason.after !== null ? ", " + c.reason.before + " before" : "")]]), rows.some(x => x.kind === "old") ? [el("h4", {}, "Moved, and adjusted"), questions(r, "old")] : none("None has changed so far."), (c.new_words || []).length > 0 && [el("h4", {}, "Still right, now in its own new words"), el("ul", { class: "fixes" }, c.new_words.map(x => el("li", { class: "ok", "data-k": "n" + x.q }, el("b", {}, x.q), el("span", {}, quote(x.now)), el("span", { class: "sums" }, "It used to say " + quote(x.was)))))]]];
  if (look === "weights") return ["Weights changed", [none(c.changed ? c.changed.toLocaleString() + " weights differ from your model. Your own model is never touched." : "Nothing has been changed yet."), c.changed && c.moved && facts([["Usual change in one weight", String(c.moved.median)], ["Average change", String(c.moved.mean)], ["Largest change", String(c.moved.most)]]), repairs(b)]];
  if (look === "review") { const w = waiting(r), u = c.unread || [], m = mended(r), fu = full(r, m); return ["Fixed", [fu && none(fu), m.length ? el("ul", { class: "fixes" }, m.map(x => el("li", { class: "ok", "data-k": "m" + x.kind + x.q }, el("b", {}, x.q), el("span", {}, x.was && el("s", {}, quote(x.was)), x.was ? " is now " + quote(x.now) : quote(x.now)), (x.nums || x.kind === "old") && el("span", { class: "sums" }, (x.kind === "old" ? "Old answer adjusted. " : "") + (x.nums ? sums(x.nums) : ""))))) : none("Each answer it gets wrong shows here once it is fixed, with what it said before and what it says now."), w.length ? [el("h4", {}, live ? "Still being worked on" : "Not fixed yet"), none(w.every(x => x.state === "open") ? "These haven’t been graded yet." : (w.some(x => x.state === "open") ? "These aren’t right yet, or haven’t been graded." : "These aren’t right yet.") + (live ? " It keeps working on them." : "")), el("ul", { class: "fixes" }, w.map(x => el("li", {}, el("b", {}, x.q), x.reply && el("span", {}, "It says " + quote(x.reply)), x.why && el("span", {}, x.why), x.state === "fixing" ? el("span", {}, "Being fixed now") : x.state === "open" ? el("span", {}, "Not graded yet") : x.later && el("span", {}, "Waiting for the group lesson"))))] : null, u.length > 0 && [el("h4", {}, "Waiting for the grader to read"), el("ul", { class: "fixes" }, u.map(x => el("li", {}, el("b", {}, x.q), el("span", {}, "It says " + quote(x.reply)))))]]]; }
  if (look === "exam") { const ex = c.exams || []; return ["Exam", [none("New questions, written without seeing the lesson. It passes at " + Math.min(90, c.mark || (r.settings || {}).finish || 100) + "%, on ten questions or more."), ex.length ? ex.map((e, i) => el("div", { class: "sat" }, el("h4", {}, "Exam " + (i + 1) + ": " + e.score + " of " + e.of), typeof e.before === "number" && none("Before the lesson: " + e.before + " of " + e.of), el("ul", { class: "fixes" }, (e.rows || []).map(x => el("li", { class: x.hit ? "ok" : "no" }, el("b", {}, x.q), el("span", {}, (x.hit ? "✓ " : "× ") + quote(x.reply)), x.aside && el("small", {}, "Set aside, still counted as missed. Too hard for this model: " + x.aside + "."), x.after && el("small", {}, afterMiss(x.after))))))) : null]]; }
  if (look === "agents") return ["Helpers", [none("They write and check the questions. The numbers are calls to each one."), Object.keys(r.calls_kinds || {}).length > 0 && el("ul", { class: "fixes kinds" }, tallies(r.calls_kinds)), el("ul", { class: "fixes" }, Object.entries(r.agents || {}).map(([j, a]) => el("li", {}, el("b", {}, a.job + ": " + (r.calls[j] || 0)), el("span", {}, [a.agent, a.model, a.silent && "didn’t answer"].filter(Boolean).join(", ")))))]];
  if (look === "about") return ["This lesson", [facts([["Model it began with", r.model], ["First questions, before", c.before && ofText(c.before)], ["The same questions now", c.same && ofText(c.same)], ["Now", r.status.phase], ["This step has run", live && r.status.since && clockText(r.now - r.status.since)], ["It is ended after", live && r.status.limit && Math.round(r.status.limit / 60) + " minutes"]]), el("button", { type: "button", "data-act": "rename" }, "Rename this lesson"), el("h4", {}, "Full log"), el("pre", { tabindex: "0" }, r.log)]];
  return ["Everything so far", feed(r)];
}
const live7 = r => r.status.state === "running";
function panel(r) {
  if (look) { const [title, body] = details(r); return el("section", { class: "panel open", "data-k": "panel", "aria-label": title }, el("div", { class: "panel-top" }, el("button", { type: "button", "data-act": "look", "data-v": "", class: "backto", "aria-label": "Back to the numbers" }, "‹ Back"), el("h3", {}, title)), el("div", { class: "drawer", tabindex: "0", "data-k": "d" + look }, body)); }
  const ev = ((r.board && r.board.events) || []).filter(e => e.kind !== "agent").slice(-3).reverse();
  return el("section", { class: "panel", "data-k": "panel", "aria-label": "Control panel" },
    el("ul", { class: "figs" }, figures(r).map(([k, name, val, sub, bar, tone]) => el("li", { "data-k": k }, el("button", { type: "button", "data-act": "look", "data-v": k, class: tone || null }, el("span", { class: "fname" }, name), el("b", {}, val), sub && el("small", {}, sub), bar !== null && el("progress", { max: 1, value: bar, "aria-hidden": "true" }))))),
    ev.length > 0 && el("div", { class: "just" }, el("h4", {}, "Just now"), el("ul", {}, ev.map(e => el("li", { "data-k": "j" + e.at + e.kind + (e.q || "") + e.text }, el("time", {}, clockText(e.at)), " ", el("span", {}, e.text)))), el("button", { type: "button", class: "link", "data-act": "look", "data-v": "events" }, live7(r) ? "See everything so far" : "See everything that happened")));
}

// ---------- what just happened: long runs of answers fold into one line ----------
const KINDS = { approved: ["good", "✓"], missed: ["bad", "×"], repair: ["wait", "↻"], try: ["busy", "•"], word: ["good", "✓"], read: ["quiet", "•"], clearer: ["busy", "?"], trim: ["busy", "✂"], fixed: ["good", "✓"], notfixed: ["bad", "×"], review: ["wait", "!"], broke: ["wait", "!"], saved: ["save", "↓"], agent: ["quiet", "•"], reviewed: ["good", "✓"], stage: ["quiet", "•"], numbers: ["save", "#"] }, ANSWERS = ["approved", "missed", "repair", "fixed"];
const VIEWS = { all: ["All", () => true], fix: ["Repairs", e => ["repair", "try", "word", "clearer", "trim", "fixed", "notfixed", "broke", "numbers"].includes(e.kind)], review: ["Decisions", e => ["approved", "word", "read", "repair", "missed", "fixed", "reviewed", "review"].includes(e.kind)], saved: ["Saves", e => e.kind === "saved"] };
function feed(r) {
  const all = (r.board && r.board.events) || []; if (!all.length) return none("Nothing has happened yet."); const list = all.filter(VIEWS[show][1]), out = [], cut = all.length >= 60;
  const id = e => "e" + e.at + e.kind + (e.q || "") + e.text, one = (e, inside) => { const k = KINDS[e.kind] || KINDS.agent; return el("li", { class: k[0] + (e.level ? " lvl" + Math.min(3, e.level) : ""), "data-k": (inside ? "i" : "") + id(e) }, el("i", { "aria-hidden": "true" }, k[1]), el("div", {}, el("b", {}, e.text), e.q && el("p", {}, e.q), e.reply && el("p", { class: "quote" }, quote(e.reply)), (e.why || e.by) && el("small", {}, [e.why, e.by && "Checked by " + e.by].filter(Boolean).join(" "))), el("time", {}, clockText(e.at))); };
  for (let i = 0; i < list.length;) {
    let j = i; while (j < list.length && ANSWERS.includes(list[j].kind)) j++;
    if (list[i].items && list[i].items.length) { const e = list[i], k = KINDS[e.kind] || KINDS.agent; out.push(el("li", { class: "bunch", "data-k": id(e) }, el("details", {}, el("summary", {}, el("b", {}, k[1] + " " + e.text), el("span", {}, "Show them"), el("time", {}, clockText(e.at))), el("ul", { class: "feed" }, e.items.map(x => el("li", { class: k[0], "data-k": "i" + x.q }, el("i", { "aria-hidden": "true" }, k[1]), el("div", {}, el("b", {}, x.q), x.reply && el("p", { class: "quote" }, quote(x.reply)), x.why && el("small", {}, x.why)))))))); i++; continue; }
    while (j > i && list.slice(i, j).some(e => e.items && e.items.length)) j--;
    if (j - i < 4) { out.push(one(list[i])); i++; continue; }
    const g = list.slice(i, j), n = k => g.filter(e => k.includes(e.kind)).length, bits = [n(["approved"]) && n(["approved"]) + " right", n(["fixed"]) && n(["fixed"]) + " fixed and approved", n(["repair"]) && n(["repair"]) + " sent to repair", n(["missed"]) && n(["missed"]) + " missed"].filter(Boolean), end = g[g.length - 1];
    out.push(el("li", { class: "bunch", "data-k": cut && i === 0 ? "gfirst" : "g" + g[0].at + (g[0].q || "") }, el("details", {}, el("summary", {}, el("b", {}, (cut && i === 0 ? "The last " : "") + g.length + " answers checked"), el("span", {}, bits.join(", ")), el("time", {}, clockText(end.at))), el("ul", { class: "feed" }, [...g].reverse().map(e => one(e, true)))))); i = j;
  }
  return el("div", {}, el("div", { class: "feed-top" }, el("div", { class: "views", role: "group", "aria-label": "Show" }, Object.entries(VIEWS).map(([k, v]) => el("button", { type: "button", "data-act": "view", "data-v": k, "aria-pressed": String(k === show) }, v[0])))),
    out.length ? el("ul", { class: "feed", "aria-label": "Newest first" }, out.reverse()) : el("p", { class: "hint" }, "Nothing of this kind yet."));
}


// ---------- every question, each with its own story ----------
const MARK = { right: ["Knew it", "good"], fixed: ["Fixed", "good"], fixing: ["In repair", "wait"], missed: ["Missed", "bad"], asked: ["Asked", ""], waiting: ["Not asked yet", ""], open: ["Not graded yet", "wait"], aside: ["Missed, set aside", "wait"] };
const tagOf = x => { const m = x.state === "fixing" && x.live ? ["Right in this try", "good"] : x.kind === "exam" && x.state === "right" ? ["Right", "good"] : MARK[x.state] || MARK.asked; return el("span", { class: "tag " + m[1] }, (x.fair && x.state === "right" ? "Fair answer" : m[0]) + (x.saved ? ", saved" : "")); };
// How the wrong answer and the right one part inside the model, at the word where they differ: one path until the block of the edit, two after it.
const place = n => n === 1 ? "first" : n + (n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th"), gap = g => Math.abs(g).toFixed(1) + (g > 0 ? " ahead" : " behind");
function paths(x) {
  const p = x.path; if (!p || !p.line || p.line.length < 3) return null;
  const n = p.line.length - 1, W = 640, H = 170, L = 8, R = 92, mid = 74, top = Math.max(...p.line.map(Math.abs)) || 1, X = i => L + (W - L - R) * i / n, Y = v => mid - 56 * v / top, step = (W - L - R) / n, ok = good(x);
  const way = k => p.line.map((v, i) => (i ? "L" : "M") + X(i).toFixed(1) + " " + Y(k * v).toFixed(1)).join(""), marks = [...new Set([0, 5, 10, 15, 20, n - 1])].filter(b => b === n - 1 || n - 1 - b > 1);
  return el("figure", { class: "paths", "data-k": "paths" },
    draw("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": `Both paths are the same up to block ${p.block}, then they part` },
      draw("rect", { class: "at", x: X(p.block).toFixed(1), y: 8, width: step.toFixed(1), height: 132, rx: 4 }),
      draw("path", { class: "was", d: way(-1) }), draw("path", { class: ok ? "now" : "now not", d: way(1) }),
      draw("circle", { class: "was", cx: X(n), cy: Y(-p.line[n]).toFixed(1), r: 4 }), draw("circle", { class: ok ? "now" : "now not", cx: X(n), cy: Y(p.line[n]).toFixed(1), r: 4 }),
      draw("text", { x: W - R + 10, y: (Y(p.line[n]) + 5).toFixed(1) }, "after"), draw("text", { x: W - R + 10, y: (Y(-p.line[n]) + 5).toFixed(1) }, "before"),
      marks.map(b => draw("text", { class: "tick", x: (X(b) + step / 2).toFixed(1), y: 158, "text-anchor": "middle" }, b === p.block ? "" : String(b))), draw("text", { class: "tick on", x: (X(p.block) + step / 2).toFixed(1), y: 158, "text-anchor": "middle" }, String(p.block)),
      p.line.slice(1).map((v, i) => draw("rect", { class: "hit", x: X(i).toFixed(1), y: 0, width: step.toFixed(1), height: 146 }, draw("title", {}, `After block ${i}: ` + (p.far[i + 1] ? `the paths are ${p.far[i + 1].toFixed(1)} apart` : "still the same path"))))),
    el("figcaption", {}, `Both paths are the same up to block ${p.block}, where the edit is. `, el("b", {}, p.word ? "“" + p.word + "”" : "The end of the answer"), ` was ${place(p.was[0])} in line, ${gap(p.was[1])}. Now it’s ${place(p.now[0])}, ${gap(p.now[1])}. ` + (p.tried > p.weights ? `It worked with ${plural(p.tried, "weight")}, and ${p.weights.toLocaleString("en-US")} were enough.` : `It took ${plural(p.weights, "weight")}.`)));
}
function tale(x) { const told = x.story && x.story.length ? x.story : [x.first && x.first !== x.reply && { text: "It first said", reply: x.first }, x.reply && { text: x.why && !good(x) ? "Not accepted: " + x.why : "It says", reply: x.reply, by: x.by }].filter(Boolean); return told.length ? el("ol", { class: "tale" }, told.map(s => el("li", {}, s.at !== undefined && el("time", {}, clockText(s.at)), " ", el("div", {}, s.text, s.reply && " " + quote(s.reply), s.by && el("small", {}, "Checked by " + s.by))))) : none("Its turn hasn’t come yet."); }
function questions(r, kind) {
  const rank = { fixing: 0, missed: 1, open: 1, fixed: 2, right: 3, asked: 4, waiting: 5 }, rows = r.board.rows.filter(x => x.kind === kind);
  return el("ul", { class: "qs" }, rows.map((x, i) => [x, i]).sort((a, c) => rank[a[0].state] - rank[c[0].state] || a[1] - c[1]).map(([x]) => el("li", { "data-k": x.kind + x.q }, el("details", {}, el("summary", {}, el("span", { class: "tq" }, x.q), tagOf(x)), paths(x), tale(x)))));
}

// ---------- how it ended, or why it is standing still. It takes the stage's place ----------
// What changed, in its own words: the same fork, now with both ends real answers.
function learned(r) {
  const L = ((r.board && r.board.rows) || []).filter(x => x.kind === "lesson" && x.state === "fixed" && (x.wrong || x.first) && (x.wrong || x.first) !== x.reply).filter((x, i, a) => a.findIndex(y => (y.idea || y.q) === (x.idea || x.q)) === i).slice(0, 3); return L.length ? el("ul", { class: "learned" }, L.map(x => el("li", {}, el("p", {}, x.q), el("span", { class: "ways" }, el("s", {}, el("span", { class: "sr" }, "Before: "), x.wrong || x.first), el("b", {}, el("span", { class: "sr" }, "Now: "), x.reply))))) : null;
}
function ending(r) {
  const s = r.status, c = r.chapters[r.chapters.length - 1] || { exams: [] }, last = (c.exams || []).filter(e => typeof e.score === "number").pop(), passed = s.state === "done" && r.chapters.every(x => x.status === "passed"), saved = c.changed ? "Everything it has fixed so far is saved." : "Nothing was changed yet.";
  const box = (kind, title, text, ...more) => el("section", { class: "stage ending " + kind, "data-k": "stage", "aria-label": "How it went" }, el("h3", {}, title), el("p", { class: "lead" }, text), more, files(r));
  const adds = r.carry_adds ? " Its helper calls are used up, so Resume allows up to " + r.carry_adds + " more." : "";
  if (s.state === "queued") {
    const o = ahead(r.id), w = o && where(o); const back = /server restart/.test(s.phase || "") ? "The site was restarted, so this lesson is back in line by itself. " : "";
    return box("rest", "Waiting its turn", back + (o ? w.name + " is still teaching " + quote(o.name) + (o.minutes >= 1 ? ", started " + plural(o.minutes, "minute") + " ago" : "") + ". Only one lesson can run at a time, so nothing has started here yet. This one starts by itself after it." : "Nothing has started here yet. This one starts by itself in a moment."), o && w.href && el("p", {}, el("a", { class: "button", href: w.href }, "Open " + w.name.replace(/^Version/, "version")), " ", el("span", { class: "muted" }, "You can watch or stop that lesson there.")));
  }
  if (s.state === "paused") return box("rest", "Paused", saved + " Still to come: " + undone(r) + ". Press Resume whenever you like. The repair it was on starts over." + adds);
  if (s.state === "stopped") return box("rest", "Stopped", saved + " Not done yet: " + undone(r) + "." + (r.can_go_on ? " Press Resume to go on from there, or leave it." + adds : ""));
  if (s.state === "failed") return box("trouble", "Something went wrong", (s.phase || "").replace(/press Carry on/gi, "press Resume"), el("p", {}, saved + " Your own model was not touched." + (r.can_go_on ? " Resume tries this step again." + adds : "")));
  if (r.subjects && s.state === "done") { const n = r.subjects.filter(x => x.status === "passed").length, of = r.subjects.length; return n === of ? box("won", "All " + of + " subjects passed", "Each one was taught on the same model, and every exam used questions it had never seen.") : box("close", n + " of " + of + " subjects passed", "Everything it learned is saved. Resume gives the other " + plural(of - n, "subject") + " another go." + adds); }
  const WHYEND = { stuck: "Not finished: some answers are still wrong", rounds: "Not finished: every miss is fixed, but not tested again yet", unread: "Not finished: some answers aren’t graded yet", calls: "Not finished: the helper calls are used up" };
  if (!last) return box("rest", c.status === "passed" ? "Finished" : WHYEND[c.end] || "Not passed yet", c.note || saved);
  const missed = (last.rows || []).filter(x => !x.hit), need = reach(last.of, c), kept = (r.board || {}).unasked ? " It needed no repair, so its old answers were not asked." : c.protected ? " It still knows " + (c.held === c.protected ? "all " + c.protected : c.held + " of " + c.protected) + " old answers." : "", was = typeof last.before !== "number" ? "" : last.before >= need ? "It could already answer this exam before the lesson: it got " + last.before + " of " + last.of + " then. The lesson’s own questions show what changed. " : "Before the lesson it got " + last.before + " of " + last.of + ". ";
  const Q = ((r.board || {}).rows || []).filter(x => x.kind === "lesson" && x.state !== "waiting"), fx = Q.filter(x => x.state === "fixed").length, rt = Q.filter(x => x.state === "right").length, tally = Q.length > 0 && el("p", {}, plural(Q.length, "lesson question") + ": " + rt + " right first time, " + fx + " fixed" + (Q.length > rt + fx ? ", " + (Q.length - rt - fx) + " still open" : "") + ".");
  const P = c.passed || last, all = (c.exams || []).filter(e => typeof e.score === "number"), row = all.length > 1 && el("ol", { class: "sat-row", "aria-label": "Every exam, in order" }, all.map((e, i) => el("li", { class: e.score === e.of ? "full" : e.score >= reach(e.of, c) ? "ok" : "low" }, el("span", {}, "Exam " + (i + 1)), el("b", {}, e.score + " of " + e.of)))), list = missed.length > 0 && [el("h4", {}, c.closed ? "Missed on that exam, before the fixes" : missed.length === 1 ? "The one it missed on the last exam" : "Missed on the last exam"), el("ul", { class: "missed" }, missed.map(x => el("li", {}, x.q, " ", el("s", {}, quote(x.reply)), x.answer && [" ", el("b", {}, x.answer)], x.aside && el("small", {}, " Set aside: " + x.aside + "."))))];
  return passed ? box("won", nowOn(r) + (c.more_to_do ? " passed, with more to fix" : " passed"), el("span", {}, el("b", { class: "score" }, P.score + " of " + P.of), " right on questions it had never seen, with no help."), row, el("p", {}, was.trim() + kept), tally, (c.more_to_do || c.closed) && c.note && el("p", {}, c.note.replace(/^It passed exam \d+ with \d+ of \d+\. ?/, "")), list, learned(r), el("p", { class: "from" }, "When you ask it something, end with “" + (({ long: "Answer in one or two short sentences.", both: "Answer in a few words.” or “Answer in one or two short sentences." })[(r.settings || {}).answers] || "Answer in a few words.") + "” That is how it was taught."))
    : box("close", last.score >= need && last.of < 10 ? "A good score, but too few questions" : WHYEND[c.end] || "Not passed yet", el("span", {}, el("b", { class: "score" }, last.score + " of " + last.of), " right on new questions." + (last.of < 10 ? " It takes at least 10 questions to pass." : last.score < need ? " It needs " + need + "." : "")), el("p", {}, was + (c.note && !/^Not passed yet/.test(c.note) ? c.note : "Everything it learned is saved." + (r.can_go_on ? " Resume teaches the ones it missed." : "")) + kept), tally, row, list, learned(r));
}

// ---------- the whole lesson ----------
const STATE = { running: ["Working", "on"], queued: ["Waiting its turn", "wait"], done: ["Finished", "good"], failed: ["Needs a look", "bad"], stopped: ["Stopped", ""], paused: ["Paused", "wait"] };
const stateOf = r => r.state === "done" && r.result ? (r.result === "passed" ? ["Passed", "good"] : ["Not passed yet", "wait"]) : STATE[r.state] || ["Waiting", ""];
let busyList = [];
// The lesson this one waits behind can belong to another page of the site, and have the same name.
const ahead = id => busyList.find(x => x.id !== id);
function where(o) {
  const m = /^(duet_trainer|resident)_v(\d+)$/.exec(o.engine || ""); return !m ? { name: "The Crow", href: B + "/" } : { name: m[1] === "resident" ? "Resident V" + m[2] : "Version " + m[2] + " of this page", href: o.engine === "duet_trainer_v11" ? null : B + "/" + m[1].replace("_", "-") + "-v" + m[2] + "/" };
}
function view(r, t, x) {
  const s = r.status, live = s.state === "running", get = what => B + "/api/runs/" + encodeURIComponent(r.id) + "/download/" + what, c = r.chapters[r.chapters.length - 1] || {}, st = stateOf({ state: s.state, result: s.state === "done" ? c.status : null }), silent = Object.values(r.agents).filter(a => a.silent), lastSave = ((r.board && r.board.events) || []).filter(e => e.kind === "saved").pop(), run = live ? Date.now() / 1000 - skew - r.asked_at : (r.metrics.wall_hours || 0) * 3600, passed = s.state === "done" && r.chapters.every(q => q.status === "passed"), quiet = quietFor(t), slow = live && (lost || quiet > 60);
  return el("article", { class: "lesson" },
    lost > 0 && el("p", { class: "note", "data-k": "lost" }, "The page can’t reach The Crow right now. The lesson keeps going there, and this page catches up by itself."),
    live && !lost && quiet > 60 && el("p", { class: "note", "data-k": "quiet" }, "Nothing new for " + clockText(quiet) + ". A big step can be quiet for a few minutes. If nothing has moved after 5 minutes, press Stop. What is saved stays saved."),
    live && r.board && r.board.came_back && el("p", { class: "note", "data-k": "back" }, "The site was restarted at " + when(r.board.came_back.at * 1000) + ", so this lesson started again by itself, " + (r.board.came_back.saved ? "from its last save." : "from the beginning.") + " Press Stop if you don’t want it."),
    silent.length > 0 && el("p", { class: "note" }, "The " + silent.map(a => a.job.toLowerCase()).join(" and the ") + " didn’t answer, so the lesson went on without."),
    el("div", { class: "deck" + (live ? " live" : ""), "data-k": "deck" }, live && el("p", { class: "ahead", "data-k": "ahead" }, left(r).length > 0 && el("span", {}, el("b", {}, "Still to come: "), andList(left(r)).replace(/ and (?=[^,]*$)/, ", then ") + "."), " ", r.model && el("span", { class: "with" }, "Teaching " + r.model)), s.state !== "queued" && lessonMap(r, x, t && t.mode), live ? stage(r, t, x) : ending(r), s.state !== "queued" && panel(r)),
    subjects(r));
}
/* Start, Pause, Resume and Stop, always in view and always in the same place. Each one says what it does now, or why it can't.
   They work on the lesson that is being taught or waits its turn, and on the open one when nothing is. */
function target() { const on = runs.find(r => r.state === "running") || runs.find(r => r.state === "queued"); return on || (R ? { id: R.id, name: R.name, state: R.status.state, phase: R.status.phase } : runs.find(r => r.id === open) || null); }
function duties(T, r) {
  const st = T && T.state, live = st === "running", wait = st === "queued", held = ["paused", "stopped", "failed"].includes(st), c = r && r.chapters[r.chapters.length - 1] || {}, go = !!(r && r.can_go_on), ends = live && /^(stopping|pausing)/.exec(T.phase || ""), again = r && r.subjects ? r.subjects.filter(x => x.status === "open").length : 0, opening = T && !r && !live && !wait;   // its page is still on the way: no wrong button for that moment
  if (opening) { const no = [false, "Opening your lesson"]; return { start: no, pause: no, resume: no, stop: no }; }
  return {
    start: [!live && !wait && !starting && ready.ok, starting ? "Starting" : live || wait ? "One lesson at a time" : ready.ok && ahead() ? "Waits in line: " + where(ahead()).name.replace(/^Version/, "version") + " is teaching" : ready.ok ? "Teach " + ready.what : "Choose a chapter first"],
    pause: [live && !ends || wait, ends ? (ends[1] === "pausing" ? "Pausing after this step" : "Stopping after this step") : live ? "Hold after this step" : wait ? "Hold it before it starts" : st === "paused" ? "Already paused" : "Nothing is working"],
    resume: [go && (held || st === "done"), live ? "Already working" : wait ? "Waiting its turn" : go && ahead() ? "Waits in line: " + where(ahead()).name.replace(/^Version/, "version") + " is teaching" : go && st === "failed" ? "Try that step again" : go && c.more_to_do ? "Teach what the exam missed" : go && held ? (c.changed || (r.subjects || []).some(x => x.score != null) ? "Go on from the last save" : "Start it from the beginning") : go ? (again ? "Another go at " + plural(again, "subject") : "Teach what it missed") : st === "done" ? "This lesson is finished" : "Nothing is paused"],
    stop: [live || wait, live ? "Choose how to stop" : wait ? "Take it out of the line" : "Nothing is working"] };
}
/* One switch for Short and Long, in the box that starts a lesson. While a lesson works, waits or is held, the switch is that lesson's: the question it is
   on is finished first and the next one follows the new choice, either way, and what it learned stays as it was learned. An older lesson that was started
   on both kinds keeps them until one of the two is picked. */
let kindSeen = null;
const kindOf = () => { const T = target(); return R && T && R.id === T.id && ["running", "queued", "paused", "stopped", "failed"].includes(T.state) ? T : null; };
function kindShown() {
  const T = kindOf(), now = T && ((R.settings || {}).answers || "short"), key = T && T.id + now; if (key && key !== kindSeen) document.querySelector("input[name=answers][value=" + now + "]").checked = true; kindSeen = key;
  $("answers-for").textContent = !T ? "Answers" : T.state === "running" ? "Answers, in the lesson at work now" : T.state === "queued" ? "Answers, in the lesson waiting to start" : "Answers, in your " + T.state.replace("failed", "stopped") + " lesson";
  const v = radio("answers"), does = v === "long" ? "it explains each idea in a sentence or two." : "it names each idea in a few words.";
  $("answers-note").textContent = v === "both" ? "This lesson asks for both kinds, short ones first. Pick one to change it." : T && T.state === "running" ? (R.switching ? "It finishes the question it is on. The next one is " + (v === "long" ? "Long." : "Short.") : "You can change this at any time. From the next question on, " + does)
    : T && T.state !== "failed" && T.state !== "stopped" ? "When this lesson goes on, " + does : (v === "long" ? "It explains each idea in a sentence or two. It takes longer and needs more helper calls." : "It names each idea in a word or a few.") + (!$("stories").checked ? "" : v === "long" ? " Little stories first is for Short answers, so this lesson starts without them." : " Little stories come first.");
}
function controls() {
  if (!info) return; kindShown(); const T = target(), r = R && T && R.id === T.id ? R : null, live = !!T && T.state === "running", d = duties(T, r), quiet = r ? quietFor(K && K.id === r.id ? K.t : null) : 0, slow = live && (lost || quiet > 60);
  const c = r && r.chapters[r.chapters.length - 1] || {}, st = T ? stateOf({ state: T.state, result: T.state === "done" ? (r && r.subjects ? null : c.status) : null }) : ["Ready", ""], run = r ? (live ? Date.now() / 1000 - skew - r.asked_at : (r.metrics.wall_hours || 0) * 3600) : 0, at = r && r.subjects ? c.number : 0, lastSave = r && ((r.board && r.board.events) || []).filter(e => e.kind === "saved").pop(); if (!live) asking = false;
  const first = d.resume[0] ? "resume" : d.start[0] ? "start" : null, b = (act, label) => el("button", { type: "button", class: act === first ? "main" : null, "data-act": act === "stop" && live ? "ask-stop" : act, "data-k": act, disabled: !d[act][0], ...(act === "stop" && live ? { "aria-expanded": String(asking) } : {}) }, el("b", {}, label), el("small", {}, d[act][1]));
  kids($("row"), [el("div", { class: "bar", "data-k": "bar" },
      el("div", { class: "state " + (slow ? "wait" : st[1]) }, el("b", {}, lost ? "Reconnecting" : slow ? "Quiet for now" : live && /^(stopping|pausing)/.test(T.phase || "") ? (T.phase.startsWith("pausing") ? "Pausing" : "Stopping") : st[0]), el("span", { class: "muted" }, !T ? "No lesson yet" : T.state === "queued" ? "starts by itself" : [clockText(run), live && r && r.last_minutes > 0 && !at ? el("span", { class: "roomy" }, " so far. The last one took " + plural(r.last_minutes, "minute")) : at ? el("span", {}, " · subject " + at + " of " + r.subjects.length) : null]), T && el("button", { type: "button", class: "name", "data-act": "look", "data-v": "about", title: "About this lesson" }, T.name)),
      el("div", { class: "buttons" }, b("start", "Start"), b("pause", "Pause"), b("resume", "Resume"), b("stop", "Stop"))),
    el("p", { class: "tip", "data-k": "tip" }, first ? (first === "start" ? "Start: " : "Resume: ") + d[first][1] : live ? "Pause holds after this step. What is saved stays saved." : ""),
    asking && live && el("div", { class: "ask", role: "group", "aria-label": "How to stop", "data-k": "ask" }, el("p", {}, el("b", {}, "Stop the lesson?"), " ", r && (lastSave || c.changed || ((r.board || {}).rows || []).some(x => x.saved)) ? plural(((r.board || {}).rows || []).filter(x => x.kind === "lesson" && x.state === "fixed" && x.saved).length, "fixed answer") + " saved, and kept." : "Nothing is saved yet.", r && " Not done yet: " + undone(r) + "."), el("div", { class: "go" }, el("button", { type: "button", "data-act": "pause" }, "Pause instead"), el("button", { type: "button", class: "main", "data-act": "stop" }, "Finish this step, then stop"), el("button", { type: "button", "data-act": "force" }, "Stop now, lose this step"), el("button", { type: "button", class: "link", "data-act": "keep-going" }, "Keep going")))]);
}
/* A set of subjects: how many passed, which need another go, and what comes next. */
function subjects(r) {
  if (!r.subjects) return null; const by = k => r.subjects.filter(x => x.status === k), good = by("passed"), open = by("open"), left = r.subjects.filter(x => x.status !== "passed" && x.status !== "open"), at = (r.chapters[0] || {}).number;
  const list = (title, l, kind) => el("div", {}, el("h4", { class: kind }, l.length + " " + title), l.length ? el("ul", {}, l.map(x => el("li", { "data-k": "s" + x.number }, el("span", {}, x.title), x.score && el("b", {}, ofText(x.score) + (x.later ? ", later " + ofText(x.later) : ""))))) : el("p", { class: "hint" }, "None yet"));
  return el("section", { class: "subjects", "data-k": "subjects", "aria-label": "The subjects of this set" }, el("h3", {}, "Subjects"), el("div", { class: "cols" }, list("passed", good, "good"), list(open.length === 1 ? "needs another go" : "need another go", open, "wait"), el("div", {}, el("h4", {}, left.length + " to come"), left.length ? el("ul", {}, left.slice(0, 5).map(x => el("li", { "data-k": "s" + x.number }, el("span", {}, x.title), x.number === at && r.status.state === "running" && el("b", {}, "now"))), left.length > 5 && el("li", { "data-k": "more", class: "muted" }, "and " + (left.length - 5) + " more")) : el("p", { class: "hint" }, "Every subject had its turn"))));
}
// What a lesson leaves behind to download.
function files(r) {
  const get = what => B + "/api/runs/" + encodeURIComponent(r.id) + "/download/" + what, passed = r.status.state === "done" && r.chapters.every(q => q.status === "passed"); if (!r.has_model) return null;
  const k = r.status.state === "done" && r.file_check, odd = k && k.wrong.length, sp = (k && k.spots) || { missing: [], elsewhere: [] }, off = sp.missing.length + sp.elsewhere.length, bad = k && (k.failed || odd || off);
  const un = k && (k.unread || []).length, nw = k && (k.new || []).length, fresh = nw ? `, ${nw} of them in new words` : "";
  const line = !k ? null : k.failed ? "The finished file couldn't be asked again, so test it before you use it." : off ? "Don't use this file yet. Its weights don't match what this lesson saved." : odd ? `Don't use this file yet. Asked on its own, it got ${k.right} of ${k.asked} old answers right.` : k.asked && un ? `The finished file was opened on its own and got ${k.right} of ${k.asked} old answers right${fresh}. The other ${un} came out in new words that no helper has read yet.` : k.asked ? `The finished file was opened on its own and got all ${k.asked} old answers right${fresh}.${k.spots ? " Only the weights it was taught have changed." : ""}` : null;
  return el("div", { class: "go files" }, line ? el("p", { class: bad ? "note" : "muted", style: "flex-basis:100%;margin:0" }, line) : null, el("a", { class: "button" + (passed && !bad ? " main" : ""), href: get("model") }, passed && !bad ? "Download the taught model" : "Download it as it is"), r.passed_model ? el("a", { class: "button", href: API + "/runs/" + encodeURIComponent(r.id) + "/passed-model" }, `Download the version that got ${r.passed_model.score} of ${r.passed_model.of}`) : null, el("a", { class: "button", href: get("results") }, "Download the report"));
}
let skew = 0;
// A repair that was being watched stays on screen for a moment once it is approved and saved. What comes after waits in line.
const REST = 5500, REST_DEEP = 3200; let won = null, watched = new Set();
function resting(r) {
  if (r.status.state !== "running" || !one(r)) { won = null; return null; } const now = performance.now(), deep = ((r.board && r.board.deep) || []).filter(f => !f.closed), f = deep[deep.length - 1];
  for (const g of deep) if (!g.done && !g.failed) watched.add(r.id + g.id);
  if (f && f.done && f.saved && f.reply && watched.delete(r.id + f.id)) won = { id: r.id, until: now + (deep.length > 1 ? REST_DEEP : REST), deep: r.board.deep };
  if (won && (won.id !== r.id || now >= won.until)) won = null; return won;
}
function draw() {
  controls(); if (!R) return; const w = resting(R); if (w) { kids($("run"), [view({ ...R, board: { ...R.board, deep: w.deep }, status: { ...R.status, busy: "" } }, null, null)]); say_(headline({ ...R, board: { ...R.board, deep: w.deep } }, null)[0], "Fixed and saved: " + w.deep.filter(f => !f.closed).pop().q); return; }
  const t0 = K && K.id === R.id ? K.t : null, x = t0 && (one(R) && t0.of < 2 ? inTurn(t0) : speaker(t0)), t = x && x.how ? { ...t0, mode: x.how } : t0; kids($("run"), [view(R, t, x)]);
  const live = R.status.state === "running", deepNow = ((R.board && R.board.deep) || []).filter(f => !f.closed), head = live ? headline(R, t)[0] : stateOf({ state: R.status.state, result: R.chapters.length && !R.subjects ? R.chapters[R.chapters.length - 1].status : null })[0], s = live ? story(R) : null, big = live ? (deepNow.length > 1 ? "Going deeper, step " + (deepNow.length - 1) + ": " + deepNow[deepNow.length - 1].q : s ? (s.done ? "Saved. " : s.group ? "Teaching the missed answers. " : "Repairing: " + s.q) : head) : head;
  say_(head, big);
}
function say_(head, big) { document.title = head + " · " + F().name; if (big !== told) { told = big; $("aloud").textContent = big; } }   // read out only when something real changes
function drawVersions(v) {
  $("versions").replaceChildren(v.length ? el("ul", { class: "versions" }, v.map(x => el("li", {}, el("div", {}, el("b", {}, x.name), el("small", {}, (x.lesson ? "Saved by “" + x.lesson + "”, " : "") + when(x.at) + (x.score ? ". Exam " + ofText(x.score) + (x.later ? ", a later exam " + ofText(x.later) : "") : "") + (x.kept ? ". Old answers kept " + ofText(x.kept) : ""))), el("a", { class: "button", href: B + "/api/runs/" + encodeURIComponent(x.id) + "/download/model" }, "Download" + (x.bytes ? ", " + (x.bytes / 1e9).toFixed(1) + " GB" : ""))))) : el("p", { class: "hint" }, "Each finished lesson saves a new version of your model here, to download or teach further."));
}

// Opening details moves the keyboard there, and closing them puts it back on the number that was pressed.
function showPanel(from, was) {
  const p = $("run").querySelector(".panel"); if (!p) return; const to = look ? p.querySelector(".backto") : [...p.querySelectorAll("[data-act=look]")].find(x => x.dataset.v === was); if (to) to.focus({ preventScroll: true }); const y = p.getBoundingClientRect(); if (y.top < 0 || y.top > innerHeight - 160) p.scrollIntoView({ block: "start" });
}
// One listener for the row of controls and one for the lesson, because the buttons stay and only their words change.
async function send(id, p, d) { say(""); try { await call("/runs/" + encodeURIComponent(id) + "/" + p, d || {}); await refresh(); } catch (x) { say(x.message, "bad"); } }
const inRow = act => { const x = $("row").querySelector("[data-act=" + act + "]"); if (x) x.focus(); };
$("row").addEventListener("click", async e => {
  const b = e.target.closest("[data-act]"), T = target(); if (!b || b.disabled) return; const a = b.dataset.act; if (a === "start") return start(); if (!T) return;
  if (a === "look") { if (!R || R.id !== T.id) { open = T.id; R = K = stick = null; forget(); await refresh(); } look = "about"; draw(); showPanel(b); }
  else if (a === "ask-stop") { if (!asking && (!R || R.id !== T.id)) { open = T.id; R = K = stick = null; forget(); await refresh(); } asking = !asking; controls(); if (asking) inRow("stop"); } else if (a === "keep-going") { asking = false; controls(); inRow("ask-stop"); }
  else { asking = false; b.disabled = true; await send(T.id, a); b.disabled = false; controls(); }
});
$("row").addEventListener("keydown", e => { if (e.key === "Escape" && asking) { asking = false; controls(); inRow("ask-stop"); } });
$("run").addEventListener("click", e => {
  const b = e.target.closest("[data-act]"); if (!b || !R) return; const a = b.dataset.act;
  if (a === "look") { const was = look; look = b.dataset.v || null; draw(); showPanel(b, was); } else if (a === "view") { show = b.dataset.v; draw(); }
  else if (a === "rename") { const n = prompt("Name for this lesson", R.name); if (n && n.trim()) send(R.id, "rename", { name: n.trim() }); }
});
$("run").addEventListener("keydown", e => { if (e.key === "Escape" && look) { const was = look; look = null; draw(); showPanel(null, was); } });

// An exam counts once it has a score, and a finished repair leaves the screen when the exam starts.
function tidy(r) { for (const c of r.chapters || []) if (c.exams) c.exams = c.exams.filter(e => typeof e.score === "number"); const b = r.board; if (b && b.stage >= 6 && b.deep && b.deep.every(f => f.done || f.closed)) b.deep = []; return r; }
let talking = false, readAgain = false;
async function talk() {
  if (talking || !R || document.hidden || R.status.state !== "running") return; talking = true;
  try { const id = R.id, t = await call("/runs/" + encodeURIComponent(id) + "/stream"); reached(); if (R && id === R.id) { t.got = performance.now(); K = { id, t }; if (R.board && t.deep) { R.board.deep = t.deep; tidy(R); } draw(); if (t.state !== "running" || t.phase !== R.status.phase) refresh(); }   /* a new step: read the board now, so the two never disagree */ } catch (e) { missedIt(e); draw(); } finally { talking = false; }
}
async function refresh() {
  if (busyNow) { readAgain = true; return; } busyNow = true;
  try {
    const mine = fork, x = await call("/runs"); if (mine !== fork) return; reached(); busyList = x.busy; runs = x.runs.filter(r => r.fork === fork); if (!runs.some(r => r.id === open)) open = runs.length ? runs[0].id : null;
    const top = runs[0], working = !!top && top.state !== "done", fresh = !!top && (working || Date.now() - new Date(top.created) < 12 * 3600e3), a = $("live"), b = $("start");
    if (wasOn && !working && top && wasOn === top.id) { const n = await call("/info"); if (mine !== fork) return; for (const k in n.forks) { info.forks[k].models = n.forks[k].models; info.forks[k].prefs.model = n.forks[k].prefs.model; } drawModels(); count(); } wasOn = working ? top.id : null;   // a lesson just ended: its model joins the list
    if (fresh !== lifted) { lifted = fresh; if (fresh) b.before(a); else b.after(a); } document.body.dataset.at = working ? "work" : fresh ? "after" : "start"; $("h-start").textContent = fresh ? "Your next lesson" : "Teach with " + F().name; $("h-live").textContent = "Your last lesson"; $("h-live").hidden = fresh; $("live").hidden = !runs.length;
    $("time").textContent = working ? "One lesson is taught at a time. You can get the next one ready here." : (runs.find(r => r.minutes) ? "The last lesson took " + runs.find(r => r.minutes).minutes + " minutes. You can leave the page while it works." : "You can leave the page while it works.");
    kids($("runs"), runs.length > 1 ? [el("h3", {}, "Your lessons"), el("div", { class: "runs" }, runs.map(r => el("button", { type: "button", "data-run": r.id, "data-k": r.id, "aria-pressed": String(r.id === open) }, el("b", {}, r.name), el("small", {}, (r.subjects ? (r.state === "done" ? "Finished" : stateOf(r)[0]) + ", " + r.subjects[0] + " of " + r.subjects[1] + " subjects passed" : stateOf(r)[0]) + (r.exam && !r.subjects ? ", " + ofText(r.exam) + (r.later ? ", a later exam " + ofText(r.later) : "") : "") + ". " + when(r.created)))))] : []);
    $("saved").hidden = !(x.versions[fork] || []).length; drawVersions(x.versions[fork] || []);
    if (open) { const r = await call("/runs/" + encodeURIComponent(open)); if (mine !== fork) return; skew = Date.now() / 1000 - r.now; R = tidy(r); if (r.status.state !== "running") K = null; draw(); if (r.status.state === "running" && !K) talk(); } else { R = null; controls(); $("run").replaceChildren(); document.title = F().name + " · The Crow"; }
  } catch (e) { if (R) { missedIt(e); draw(); } else say(e.message, "bad"); } finally { busyNow = false; if (readAgain) { readAgain = false; refresh(); } }
}
$("runs").addEventListener("click", e => { const b = e.target.closest("[data-run]"); if (!b) return; open = b.dataset.run; look = null; R = K = stick = null; forget(); asking = false; refresh().then(() => $("live").scrollIntoView({ block: "start" })); });
$("keep").addEventListener("click", async () => { try { F().prefs = await call("/settings", { fork, model: (document.querySelector("input[name=model]:checked") || {}).value || null, chapters: picked(), ...choices() }); say("Saved.", "good"); } catch (e) { say(e.message, "bad"); } });
$("all").hidden = !SETS; $("all").addEventListener("click", () => { document.querySelectorAll("input[name=chapter]:not(:disabled)").forEach(x => { x.checked = true; }); touched = true; count(); });
$("none").addEventListener("click", () => { document.querySelectorAll("input[name=chapter]").forEach(x => { x.checked = false; }); touched = true; count(); });
$("general").addEventListener("change", count); document.addEventListener("change", e => e.target.id === "s-protect" && count()); document.querySelectorAll("input[name=fixing]").forEach(x => x.addEventListener("change", count));
document.querySelectorAll("input[name=answers]").forEach(x => x.addEventListener("change", async () => { const T = kindOf(); count(); if (T) { await send(T.id, "answers", { answers: x.value }); kindSeen = null; controls(); } }));
$("short").addEventListener("change", count); $("stories").addEventListener("change", count);
const tallies = k => Object.entries(k).sort((a, b) => b[1] - a[1]).map(([n, v]) => el("li", { "data-k": n }, el("b", {}, n + ": " + v)));
function markNote() {
  const m = Number(radio("finish")), of = 3 * 4, n = Math.ceil(of * m / 100), same = m < 100 && n === of;
  $("finish-note").textContent = m === 100 ? "Every exam question must be right. After a miss it fixes it and sits a new exam." : "On a " + of + "-question exam that takes " + n + " right" + (same ? ", the same as 100%" : "") + ". What it missed is fixed, and then the lesson is done with no new exam.";
}
function drawAdmin(a) {
  const F_ = document.querySelector("input[name=finish][value=\"" + a.finish + "\"]"); if (F_) F_.checked = true; markNote();
  const some = a.max_calls !== null; document.querySelector("input[name=limit][value=" + (some ? "some" : "none") + "]").checked = true; $("limit-box").hidden = !some; if (some) $("limit").value = a.max_calls;
  const L = a.lessons.filter(x => x.calls); $("tally").replaceChildren(...(L.length ? [el("h3", {}, "Calls used"), el("ul", { class: "fixes" }, L.map(x => el("li", {}, el("b", {}, x.name + ": " + x.calls), el("span", {}, Object.entries(x.kinds).sort((p, q) => q[1] - p[1]).map(([n, v]) => n + " " + v).join(", ")))))] : []));
}
$("admin-box").addEventListener("toggle", async () => { if ($("admin-box").open) try { drawAdmin(await call("/admin")); } catch (e) { $("limit-said").textContent = e.message; } });
document.querySelectorAll("input[name=finish]").forEach(x => x.addEventListener("change", markNote));
document.querySelectorAll("input[name=limit]").forEach(x => x.addEventListener("change", () => { $("limit-box").hidden = radio("limit") !== "some"; }));
$("limit-save").addEventListener("click", async () => { try { const a = await call("/admin", { finish: Number(radio("finish")), max_calls: radio("limit") === "some" ? Number($("limit").value) : null }); drawAdmin(a); for (const k in info.forks) info.forks[k].prefs.settings.finish = a.finish; for (const k in info.forks) info.forks[k].prefs.settings.max_calls = a.max_calls === null ? info.no_limit : a.max_calls; count(); $("limit-said").textContent = "Saved. New lessons finish at " + a.finish + "%, " + (a.max_calls === null ? "with no limit on calls." : "with up to " + a.max_calls + " calls."); } catch (e) { $("limit-said").textContent = e.message; } });
async function load() {
  info = await call("/info"); drawTabs();
  const wait = () => { if (info.checking) setTimeout(async () => { try { const n = await call("/info"); const was = JSON.stringify(F().models); info.checking = n.checking; for (const k in n.forks) info.forks[k].models = n.forks[k].models; if (was !== JSON.stringify(F().models)) drawStart(); wait(); } catch (e) { say(e.message, "bad"); } }, 3000); }; wait();
}
setInterval(talk, 1000); setInterval(() => { if (R && K && !document.hidden && one(R) && R.status.state === "running" && (moving || K.t.work)) draw(); }, 240);
(async () => { for (;;) { try { await load(); drawStart(); say(""); await refresh(); break; } catch (e) { say(e instanceof TypeError ? "The page can’t reach The Crow right now. Trying again." : e.message, "bad"); await new Promise(r => setTimeout(r, 3000)); } } setInterval(() => { if (!document.hidden) refresh(); }, 3000); })();
