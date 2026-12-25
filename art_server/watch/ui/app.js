/* Watch it learn: the page around the map. It asks the server only three things, "feed", "now" and "list". The one thing it ever sends is which finished lesson to replay, picked from that list.
   Every word that comes from a lesson is put on the page as plain text, never as markup. */
(function () {
  "use strict";
  var W = window.Watch, $ = function (id) { return document.getElementById(id); };
  var calm = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  var S = { snap: null, L: null, t: 0, mode: "", speed: 10, fast: 10, seen: new Set(), focus: -1, focusAt: 0, tag: null, v: null, pick: null, items: [], first: null, liveNow: false, live: { clock: 0, wall: 0 }, look: null, words: null, drag: false, lastDom: 0, newExam: -1, cardKey: "", sayKey: "", insideKey: "", heat: [] };
  var cv = $("map"), map = new W.MapView(cv, { still: calm }); map.spin = calm ? 0 : 0.07;
  var sv = $("scope"), scope = new W.Scope(sv); scope.still = calm;
  var KIND = { l: "Lesson question", n: "New wording", e: "Exam question", o: "An earlier answer that moved" }, FULL = { lesson: "Lesson question", "new": "New wording of a lesson question", exam: "Exam question", old: "Earlier answer" };
  var RAIL = ["Ask", "Read", "Find the wrong word", "Change weights", "Check earlier answers", "Save"];
  var STATE = { wrong: "#ff526e", redo: "#ffcc40", right: "#36e8a0", saved: "#36e8a0" };

  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function clear(e) { while (e.firstChild) e.removeChild(e.firstChild); return e; }
  function setText(e, v) { if (e.textContent !== v) e.textContent = v; }
  function mmss(s) { s = Math.max(0, Math.round(s)); var m = Math.floor(s / 60), r = s % 60; return (m < 10 ? "0" : "") + m + ":" + (r < 10 ? "0" : "") + r; }
  function num(n) { return (n || 0).toLocaleString("en-US"); }
  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function day(d) { var m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(d || ""); return m ? ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][+m[2] - 1] + " " + (+m[3]) : ""; }
  function million(s) { return s.params ? Math.round(s.params * 1000) + " million" : ""; }
  function short(t, n) { t = String(t || "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n - 1).trim() + "…" : t; }

  /* ---------- a new snapshot ---------- */
  function load(snap, tag) {
    snap.nodes = snap.nodes || []; snap.fixes = snap.fixes || []; snap.links = snap.links || []; snap.exams = snap.exams || []; snap.events = snap.events || []; snap.ideas = snap.ideas || [];
    var first = !S.snap, changed = first || snap.mode !== S.mode || snap.title !== S.snap.title || (snap.mode === "replay" && tag !== S.tag);
    S.snap = snap; S.tag = tag; S.L = new W.Lesson(snap); S.mode = snap.mode; if (changed) map.sel = -1; map.setLesson(S.L);
    if (snap.mode === "live") { S.live = { clock: snap.clock || snap.at || 0, wall: performance.now() }; if (changed) { S.look = null; S.t = S.live.clock; jump(S.t); } }
    else if (changed) { S.fast = clamp(S.L.end / 170, 3, 12); S.speed = S.fast; S.look = null; S.t = 0; jump(0); }
    build(); S.lastDom = 0;
  }
  function jump(t) {
    S.seen = new Set(); var best = -1, at = -1;
    S.L.happenings.forEach(function (h) { if (h.at <= t) { S.seen.add(h.key); if (h.type === "node" && h.at >= at) { at = h.at; best = h.i; } } });
    S.focus = best; S.focusAt = -1e9; map.bursts.length = 0; S.cardKey = ""; S.sayKey = ""; S.insideKey = ""; S.feedKey = ""; S.examKey = "";
  }
  /* A replay runs fast between questions and slows down for each repair, so the repair can be followed. */
  function pace(t) {
    var f = S.snap.fixes, k, best = S.fast;
    for (k = 0; k < f.length; k++) { var e = f[k][0], b = e - (f[k][2] || 0) - 1; if (t > e - 1.3 && t < e + 1.2) return 0.6; if (t >= b && t <= e - 1.3) best = Math.min(best, 4); }
    return best;
  }

  /* ---------- the parts that only change with a new snapshot ---------- */
  function build() {
    var s = S.snap, L = S.L, who = s.model || "The learner", blocks = s.blocks || 24;
    var pill = $("mode"); pill.className = "pill " + s.mode; $("modeText").textContent = s.mode === "live" ? "Live" : "Replay";
    var subj = clear($("subj")); subj.appendChild(el("b", null, s.title || "")); subj.appendChild(document.createTextNode((s.model ? " · " + s.model : "") + (s.mode !== "live" && day(s.day) ? " · " + day(s.day) : "")));
    var lede = clear($("lede")), b = el("b", null, who), how = " Helper AIs ask it questions. When it gets one wrong, a few of its weights are changed until it gets it right. Then its earlier answers are asked again.";
    if (s.mode === "live") { lede.appendChild(b); lede.appendChild(document.createTextNode(" is learning ")); lede.appendChild(el("b", null, s.title)); lede.appendChild(document.createTextNode(" right now." + how)); }
    else { lede.appendChild(document.createTextNode(S.liveNow ? "A lesson is running right now. You are watching a replay of " : "No lesson is running this minute, so this is a replay of ")); lede.appendChild(b); lede.appendChild(document.createTextNode(" learning ")); lede.appendChild(el("b", null, s.title)); lede.appendChild(document.createTextNode((day(s.day) ? " on " + day(s.day) : "") + ". It is sped up, and slows down for each repair." + how)); }
    $("primerLearner").textContent = "A small AI" + (s.model ? " named " + s.model : "") + ". Everything it knows sits in " + (million(s) || "millions of") + " numbers called weights. Together they decide what it says.";
    $("primerBlocks").textContent = "The weights sit in " + blocks + " blocks, stacked like floors. Every question passes through all of them.";
    var strip = clear($("strip")); S.bars = [];
    L.nodes.forEach(function (n, i) { if (n.kind !== "lesson" && n.kind !== "new") return; var bt = el("button"); bt.type = "button"; bt.title = n.q; bt.setAttribute("aria-label", n.q); bt.addEventListener("click", function () { select(i); }); strip.appendChild(bt); S.bars.push([i, bt, ""]); });
    $("stripName").textContent = S.bars.length + " lesson questions";
    var marks = clear($("marks")); s.exams.forEach(function (e) { var m = el("i"); m.style.left = clamp(e.at / Math.max(1, L.end) * 100, 0, 100) + "%"; marks.appendChild(m); });
    $("total").textContent = mmss(L.end);
    S.tiles = {}; var tiles = clear($("tiles"));
    [["right", "Questions right", "g"], ["old", "Earlier answers still right", "y"], ["weights", "Weights changed", "c"], ["fixed", "Answers fixed", ""], ["exam", "Newest exam", "g"], ["calls", "Times a helper was asked", "c"]].forEach(function (x) { var t = el("div", "tile " + x[2]), bb = el("b", null, "0"); t.appendChild(bb); t.appendChild(el("span", null, x[1])); tiles.appendChild(t); S.tiles[x[0]] = [bb, t.lastChild, ""]; });
    var rail = clear($("rail")); S.rail = RAIL.map(function (name) { return rail.appendChild(el("li", "", name)); }); S.insideKey = "";
  }

  /* ---------- the parts that change with time ---------- */
  function setTile(k, big, small, label) { var T = S.tiles[k], key = big + "|" + small + "|" + label; if (T[2] === key) return; T[2] = key; clear(T[0]).appendChild(document.createTextNode(big)); if (small) T[0].appendChild(el("small", null, " " + small)); if (label) T[1].textContent = label; }
  function dom(now) {
    var s = S.snap, L = S.L, t = S.t, c = L.countsAt(t), done = s.mode !== "live" && t >= L.end, m = million(s);
    setText($("clock"), mmss(s.mode === "live" ? t : Math.min(t, L.end))); setText($("when"), mmss(s.mode === "live" ? t : Math.min(t, L.end)));
    var span = Math.max(1, s.mode === "live" ? Math.max(L.end, S.live.clock + (now - S.live.wall) / 1000) : L.end), seek = $("seek"); $("fill").style.width = clamp(t / span * 100, 0, 100) + "%"; if (!S.drag) seek.value = Math.round(clamp(t / span, 0, 1) * 1000);
    var vt = mmss(Math.min(t, span)) + " of " + mmss(span); if (S.vt !== vt) { S.vt = vt; seek.setAttribute("aria-valuetext", vt); }
    if (s.mode === "live") setText($("total"), "now");
    $("golive").hidden = !(s.mode === "live" && S.look != null);
    var asked = Math.max(0, (c.of || 0) - (c.wait || 0));
    setTile("right", num(c.right), "of " + num(asked) + " asked", "Questions right");
    setTile("old", c.old ? num(c.old[0]) : "0", c.old ? "of " + num(c.old[1]) : "", "Earlier answers still right");
    setTile("weights", num(c.weights), "", m ? "Weights changed, out of " + m : "Weights changed");
    setTile("fixed", num(c.fixed), "", "Answers fixed");
    var pass = done && s.passed && s.exams[s.passed.exam - 1] ? s.exams[s.passed.exam - 1] : null;
    if (pass) setTile("exam", pass.score + "", "of " + pass.of, "The exam it passed. Same questions before the lesson: " + pass.before + " of " + pass.of);
    else setTile("exam", c.exam ? c.exam.score + "" : "–", c.exam ? "of " + c.exam.of : "", c.exam ? "Newest exam. Same questions before the lesson: " + c.exam.before + " of " + c.exam.of : "Newest exam");
    setTile("calls", num(c.calls), "", "Times a helper was asked");
    S.bars.forEach(function (b) { var st = L.stateAt(b[0], t), cls = (st === "wait" ? "" : st) + (b[0] === map.sel ? " on" : ""); if (b[2] !== cls) { b[2] = cls; b[1].className = cls; b[1].setAttribute("aria-label", L.nodes[b[0]].q + (st === "wait" ? "" : ", " + (st === "redo" ? "being fixed" : st === "saved" ? "right" : st))); } });
    var blocks = s.blocks || 24, heat = [], most = 1, k; for (k = 0; k < blocks; k++) heat.push(0);
    s.fixes.forEach(function (f) { if (f[0] <= t && f[4] >= 0 && f[4] < blocks) { heat[f[4]]++; if (heat[f[4]] > most) most = heat[f[4]]; } }); for (k = 0; k < blocks; k++) heat[k] /= most; S.heat = heat;
    var ex = $("exams"), shown = s.exams.filter(function (e) { return e.at <= t; }), ek = s.exams.length + ":" + shown.length + ":" + S.newExam;
    if (S.examKey !== ek) { S.examKey = ek; clear(ex); shown.forEach(function (e, k2) { var sp = el("span", (e.score >= 0.9 * e.of ? "pass" : "") + (k2 === S.newExam ? " new" : "")); sp.appendChild(el("em", null, "Exam " + (k2 + 1) + "  ")); sp.appendChild(document.createTextNode(e.score + " of " + e.of)); ex.appendChild(sp); }); if (!shown.length) ex.appendChild(el("span", null, "The first exam comes after the lesson questions")); $("examNote").hidden = shown.length < 2; }
    var feed = $("feed"), ev = s.events, hi = ev.length; while (hi > 0 && ev[hi - 1][0] > t) hi--; var key = hi + ":" + ev.length + ":" + (hi ? ev[hi - 1][0] + ev[hi - 1][2] : "");
    if (S.feedKey !== key) { S.feedKey = key; clear(feed); for (k = hi - 1; k >= Math.max(0, hi - 6); k--) { var e = ev[k], li = el("li", { missed: "bad", repair: "bad", moved: "redo", fixed: "good", approved: "good", saved: "good", agent: "mind", trim: "redo", word: "redo" }[e[1]] || "note"); li.appendChild(el("time", null, mmss(e[0]))); li.appendChild(el("span", null, e[2])); feed.appendChild(li); } if (!hi) feed.appendChild(el("li", "note", "The lesson is about to begin")); }
    nowPanel(now, done); card();
  }
  function nowPanel(now, done) {
    var s = S.snap, L = S.L, t = S.t, i = S.focus, phase = $("phase"), words = s.mode === "live" && S.look == null && S.words && S.words.lines && S.words.lines.length ? S.words.lines[S.words.lines.length - 1] : null, cls = done && s.passed ? "tag passed" : "tag";
    if (phase.className !== cls) phase.className = cls;
    if (i < 0 || !L.nodes[i]) {
      setText(phase, done && s.passed ? "Passed" : s.mode === "live" ? "Learning now" : "Replay"); setText($("nowIdea"), ""); $("now").style.setProperty("--st", "transparent");
      var sk0 = "none|" + (words && words.q ? words.q + "|" + words.text : ""); if (S.sayKey !== sk0) { S.sayKey = sk0; var sy = clear($("nowSay")); if (words && words.q) { setText($("nowQ"), words.q); sy.appendChild(el("span", "live", words.text)); } else setText($("nowQ"), "The first question is on its way."); }
      inside(null, -1, 0, null, t, now, done); return;
    }
    var n = L.nodes[i], seen = L.seenAt(i, t), st = seen ? n.story[seen - 1] : null, state = st ? st[5] : "wait", liveLine = words && !words.done && words.q;
    setText(phase, done && s.passed ? "Passed: " + s.passed.score + " of " + s.passed.of + " on questions it had never seen" : st ? KIND[st[6]] || "Question" : "Question");
    setText($("nowIdea"), n.idea >= 0 && s.ideas[n.idea] ? "Learning about: " + s.ideas[n.idea] : "");
    setText($("nowQ"), liveLine ? words.q : n.q);
    $("now").style.setProperty("--st", STATE[state] || "transparent");
    var reply = null, wasWrong = null, j; for (j = 0; j < seen; j++) { if (n.story[j][3]) reply = n.story[j][3]; if (n.story[j][5] === "wrong" && n.story[j][3]) wasWrong = n.story[j][3]; if (n.story[j][5] === "redo" && n.story[j][3] && !wasWrong) wasWrong = n.story[j][3]; }
    var typing = state === "wrong" && !calm ? Math.min(400, Math.floor((now - S.focusAt) / 22)) : 0, sk = i + "|" + seen + "|" + state + "|" + (liveLine ? words.text : typing);
    if (S.sayKey !== sk) {
      S.sayKey = sk; var say = clear($("nowSay"));
      if (liveLine) say.appendChild(el("span", "live", words.text));
      else if (W.GOOD[state]) { if (wasWrong && wasWrong !== (reply || n.want)) { say.appendChild(el("span", "was", wasWrong)); say.appendChild(el("span", "arrow", "→")); } say.appendChild(el("span", "good", reply || n.want || "Right")); }
      else if (state === "redo") { say.appendChild(el("span", "was", wasWrong || reply || n.first || "")); say.appendChild(el("span", "arrow", "→")); say.appendChild(el("span", "next", n.want ? "right answer: " + n.want : "being fixed")); }
      else if (state === "wrong") { var txt = reply || n.first || ""; say.appendChild(el("span", "bad", calm || txt.length <= typing ? txt : txt.slice(0, Math.max(1, typing)))); }
    }
    inside(n, i, seen, st, t, now, done, wasWrong || n.first || "", reply);
  }

  /* ---------- what is happening inside the learner, in plain words, and the close-up that goes with it ---------- */
  function inside(n, i, seen, st, t, now, done, wrongReply, reply) {
    var s = S.snap, L = S.L, j, k = 0, title = "Ask", text = "", ph = "ask", fx = null, mv = null, live = s.mode === "live" && S.look == null, w = live && S.words && S.words.work ? S.words.work : null;
    var blocks = s.blocks || 24, m = million(s), kind = st ? st[1] : "", exam = st ? st[6] === "e" : !!n && n.kind === "exam", prev = seen > 1 ? n.story[seen - 2][5] : "", since = -1;
    if (n) {
      for (j = 0; j < seen; j++) if (n.story[j][1] === "missed" || n.story[j][1] === "open" || (n.story[j][1] === "fixing" && (!j || W.GOOD[n.story[j - 1][5]]))) since = n.story[j][0];
      for (j = 0; j < s.fixes.length; j++) if (s.fixes[j][1] === i && s.fixes[j][0] <= t + 1.5 && s.fixes[j][0] >= since && since >= 0) fx = s.fixes[j];
      for (j = 0; j < s.links.length; j++) if (s.links[j][1] === i && s.links[j][2] <= t && (s.links[j][3] == null || s.links[j][3] > t)) mv = s.links[j];
    }
    var sl = n && n.slip, said = sl && sl[1] && String(sl[1]).trim().length > 1 && !/^none$/i.test(String(sl[1]).trim()) ? String(sl[1]).trim() : "", want = sl && sl[2] && String(sl[2]).trim().length > 1 ? String(sl[2]).trim() : "";
    var old = fx ? L.countsAt(fx[0] + 1).old : L.countsAt(t).old, d = { key: "" + i, blocks: blocks, trial: s.trial || [], block: -1, weights: 0, wrong: short(wrongReply, 26), right: short(n && n.want || reply, 26), old: old || null, size: 0 };
    var here = fx && fx[3] ? " Here: " + num(fx[3]) + (fx[3] === 1 ? " weight" : " weights") + (fx[4] != null && fx[4] >= 0 ? " in block " + fx[4] : "") + "." : "";
    var push = "A light push at the wrong word shows which blocks can bring out the right one. A few are tried and one is picked.", cut = "Now the change is cut to the fewest weights that still work. No weight moves by more than 0.08.";
    if (done && s.passed) { k = 6; ph = "passed"; title = "Passed"; text = "It passed exam " + s.passed.exam + " with " + s.passed.score + " of " + s.passed.of + " right on questions it had never seen." + (s.exams.length > s.passed.exam ? " The lesson went on until each missed question was fixed." : "") + (s.old && s.old[1] && s.old[0] === s.old[1] ? " All " + num(s.old[1]) + " earlier answers are still right." : ""); }
    else if (!n) { text = "A question goes in. It passes through all " + blocks + " blocks, and an answer comes out. The learner has nothing to look up."; }
    else if (w && w.step === "adjust" || (mv && kind !== "trim" && !fx)) { k = 4; ph = "adjust"; title = "Adjust"; text = "Fixing another question moved this answer. That fix stays. This answer gets its own small change, then both are checked."; }
    else if (w && w.step === "together") { k = 3; ph = "pick"; title = "Lesson"; text = "Ideas that belong together are taught together, in three of the " + blocks + " blocks."; }
    else if (w && (w.step === "map" || w.step === "block")) { k = 3; ph = "pick"; title = "Change weights"; d.block = w.block != null ? w.block : -1; text = push + (d.block >= 0 ? " Trying block " + d.block + "." : ""); }
    else if (w && w.step === "size") { k = 3; ph = "size"; title = "Change weights"; d.block = w.block != null ? w.block : -1; d.size = w.size || 0; text = cut + (w.size ? " Trying " + num(w.size) + " weights." : ""); }
    else if (w && w.step === "old") { k = 4; ph = "check"; title = "Check earlier answers"; text = "Every earlier answer is asked again in full. If one moved, it gets its own small change."; }
    else if (!st || kind === "open") { text = exam ? "This question is new to it, but the idea is the same. Did it learn the idea, or only the words?" : "A question goes in. It passes through all " + blocks + " blocks, and an answer comes out. The learner has nothing to look up."; }
    else if (kind === "missed") { k = 2; ph = "wrong"; title = "Find the wrong word"; text = "Its answer is set beside the right one, word by word. " + (said && want ? "The fix starts here: it said \u201c" + short(said, 24) + "\u201d where \u201c" + short(want, 24) + "\u201d belongs." : "The fix starts at the first wrong word."); }
    else if (kind === "fixing" || kind === "clearer") { k = 3; ph = "pick"; title = "Change weights"; text = push; }
    else if (fx && (kind === "trim" || kind === "saved" || kind === "right")) {
      ph = "edit"; d.key = i + ":" + fx[0]; d.block = fx[4] != null ? fx[4] : -1; d.weights = fx[3] || 0; var beat = scope.key === "edit|" + d.key ? scope.beat : 0, moved = old && old[0] < old[1];
      if (beat === 0) { k = 3; title = "Change weights"; text = cut + here; }
      else if (beat < 3) { k = 4; title = "Ask again"; text = "The same question goes in again. Now the right answer comes out, from its own changed weights."; }
      else if (beat === 3) { k = 4; title = "Check earlier answers"; text = "Every earlier answer is asked again in full." + (old ? moved ? " One moved, so it gets its own small change next." : " All " + num(old[1]) + " are still right." : ""); }
      else { k = 5; title = "Save"; text = "The change is now part of the learner. So far " + num(L.countsAt(t).weights) + (m ? " of its " + m : "") + " weights are different."; }
    }
    else if (kind === "saved") { k = 5; ph = "right"; title = "Save"; text = "The change is now part of the learner. So far " + num(L.countsAt(t).weights) + (m ? " of its " + m : "") + " weights are different."; }
    else if (kind === "right" && (prev === "redo" || prev === "wrong")) { k = 4; ph = "right"; title = "Ask again"; text = "Asked again, it now gets it right by itself. Next, its earlier answers are asked again."; }
    else if (kind === "right") { k = 1; ph = "right"; title = "Read"; text = "The answer means the right thing, so no weights change. It does not need the exact words."; }
    else { k = 1; ph = "ask"; title = "Read"; text = "The whole answer is read for what it means. It does not need the exact words."; }
    scope.set(ph, d, now);
    var key = k + "|" + title + "|" + text; if (S.insideKey === key) return; S.insideKey = key;
    S.rail.forEach(function (li, x) { var c = k >= 6 || x < k ? "done" : x === k ? "on" : ""; if (li.className !== c) li.className = c; });
    $("whatTitle").textContent = title; $("whatText").textContent = text;
  }

  /* ---------- one question's history ---------- */
  function select(i) { var was = map.sel; map.sel = i; S.cardKey = ""; if (i >= 0) { var st = $("stage"), r = st.getBoundingClientRect(); if (r.top > window.innerHeight * 0.75 || r.bottom < window.innerHeight * 0.3) st.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "center" }); } card(); if (i >= 0 && i !== was) { var x = $("card").firstChild; if (x && x.focus) try { x.focus({ preventScroll: true }); } catch (e) { } } }
  function card() {
    var box = $("card"), i = map.sel; if (i < 0 || !S.L.nodes[i]) { if (!box.hidden) { box.hidden = true; clear(box); } return; }
    var s = S.snap, L = S.L, t = S.t, n = L.nodes[i], seen = L.seenAt(i, t), links = s.links.filter(function (l) { return (l[0] === i || l[1] === i) && l[2] <= t; }), key = i + ":" + seen + ":" + links.map(function (l) { return l[3] != null && l[3] <= t ? 1 : 0; }).join("");
    if (S.cardKey === key && !box.hidden) return; S.cardKey = key; var hadFocus = document.activeElement && box.contains && box.contains(document.activeElement); clear(box); box.hidden = false;
    var x = el("button", "x", "×"); x.type = "button"; x.setAttribute("aria-label", "Close this question"); x.addEventListener("click", function () { select(-1); }); box.appendChild(x); if (hadFocus) try { x.focus({ preventScroll: true }); } catch (e) { }
    box.appendChild(el("p", "kind", FULL[n.kind] + (n.idea >= 0 && s.ideas[n.idea] ? " · " + s.ideas[n.idea] : "")));
    box.appendChild(el("h4", null, n.q));
    if (!seen) { box.appendChild(el("p", "none", "It has not been asked this one yet.")); return; }
    var state = n.story[seen - 1][5], firstWrong = n.story[0][5] !== "right" && n.story[0][5] !== "saved", dl = el("dl"), reply = null; n.story.slice(0, seen).forEach(function (m) { if (m[3]) reply = m[3]; });
    if (n.first) { dl.appendChild(el("dt", null, "First answer")); dl.appendChild(el("dd", firstWrong ? "bad" : "good", n.first)); }
    if (W.GOOD[state] && reply && (firstWrong || reply !== n.first)) { dl.appendChild(el("dt", null, "Now it says")); dl.appendChild(el("dd", "good", reply)); }
    if (!W.GOOD[state] && n.want) { dl.appendChild(el("dt", null, "Right answer")); dl.appendChild(el("dd", "now", n.want)); }
    if (dl.childNodes.length) box.appendChild(dl);
    var ol = el("ol", "story"), lastKind = null; n.story.slice(0, seen).forEach(function (m) { var kd = m[6] !== lastKind ? KIND[m[6]] : ""; lastKind = m[6]; var li = el("li", m[5]); li.appendChild(el("time", null, mmss(m[0]))); li.appendChild(document.createTextNode(m[2])); if (m[3]) li.appendChild(el("q", null, m[3])); if (m[4] || kd) li.appendChild(el("small", null, (kd || "") + (m[4] ? (kd ? ", read by " : "Read by ") + m[4] : ""))); ol.appendChild(li); }); box.appendChild(ol);
    s.fixes.forEach(function (f) { if (f[1] !== i || f[0] > t || !f[5]) return; box.appendChild(el("p", "fact", "Fixed at " + mmss(f[0]) + " in " + f[2] + (f[2] === 1 ? " second" : " seconds") + (f[3] ? ", by changing " + num(f[3]) + (f[3] === 1 ? " weight" : " weights") + (f[4] >= 0 ? " in block " + f[4] : "") : "") + ".")); });
    links.forEach(function (l) { var other = l[0] === i ? l[1] : l[0], adjusted = l[3] != null && l[3] <= t, p = el("p", "fact"), b = el("button", null, "Show that question"); b.type = "button"; b.addEventListener("click", function () { select(other); });
      p.appendChild(document.createTextNode(l[1] === i ? "At " + mmss(l[2]) + " fixing another question moved this answer too. " + (adjusted ? "It was adjusted " + (l[3] - l[2]) + " seconds later, and both answers are right. " : "It is being adjusted now. ") : "At " + mmss(l[2]) + " this fix moved another answer too. " + (adjusted ? "That one was adjusted " + (l[3] - l[2]) + " seconds later, and both are right. " : "That one is being adjusted now. "))); p.appendChild(b); box.appendChild(p); });
  }

  /* ---------- time ---------- */
  var prev = performance.now();
  function fit(c) { var r = c.getBoundingClientRect(), dpr = Math.min(2, window.devicePixelRatio || 1), w = Math.round(r.width), h = Math.round(r.height); if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); } return w && h && r.bottom > -50 && r.top < window.innerHeight + 50 ? [w, h, dpr] : null; }
  function tick(now) {
    requestAnimationFrame(tick);
    var dt = Math.min(0.1, (now - prev) / 1000); prev = now; if (!S.L) return;
    var L = S.L;
    if (S.mode === "live") { if (S.look != null) S.t = S.look; else { var want = S.live.clock + (now - S.live.wall) / 1000; S.t = Math.abs(want - S.t) > 2 ? want : Math.max(S.t, Math.min(want, S.t + dt * 1.5)); } }
    else if (!S.drag) { S.speed += (pace(S.t) - S.speed) * 0.2; S.t += dt * S.speed; if (S.t > L.end + 14) { S.t = 0; jump(0); } }
    var near = S.mode === "live" ? 30 : 25, t = S.t;
    for (var k = 0; k < L.happenings.length; k++) { var h = L.happenings[k]; if (h.at > t) break; if (S.seen.has(h.key)) continue; S.seen.add(h.key); if (t - h.at > near) continue; map.fire(h, now);
      if (h.type === "node") { if (h.i !== S.focus || h.state === "wrong") S.focusAt = now; S.focus = h.i; } else if (h.type === "exam") { S.newExam = h.k; } }
    map.focus = S.focus;
    var a = fit(cv); if (a) map.frame(t, now, a[0], a[1], a[2]);
    if (now - S.lastDom > 110) { S.lastDom = now; dom(now); }
    var b = fit(sv); if (b) scope.frame(now, b[0], b[1], b[2], S.heat);
  }

  /* ---------- turning the map ---------- */
  var ptr = {}, start = null, resume = 0;
  function at(e) { var r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  cv.addEventListener("pointerdown", function (e) { if (e.pointerType === "mouse" && e.button !== 0) return; ptr[e.pointerId] = at(e); if (Object.keys(ptr).length === 1) start = { x: e.clientX, y: e.clientY, many: false }; else if (start) start.many = true; map.auto = false; clearTimeout(resume); cv.classList.add("drag"); $("hint").hidden = true; try { cv.setPointerCapture(e.pointerId); } catch (x) { } });
  cv.addEventListener("pointermove", function (e) {
    if (e.pointerType === "mouse" && !e.buttons && ptr[e.pointerId]) up(e);
    var p = at(e), ids = Object.keys(ptr);
    if (ptr[e.pointerId] && ids.length === 1) { var o = ptr[e.pointerId], dx = p[0] - o[0], dy = p[1] - o[1]; map.yaw += dx * 0.006; map.pitch = clamp(map.pitch + dy * 0.005, -1.2, 1.2); ptr[e.pointerId] = p; }
    else if (ptr[e.pointerId] && ids.length === 2) { var other = ptr[ids[0] == e.pointerId ? ids[1] : ids[0]], was = Math.hypot(ptr[e.pointerId][0] - other[0], ptr[e.pointerId][1] - other[1]), is = Math.hypot(p[0] - other[0], p[1] - other[1]); if (was > 0) map.zoom = clamp(map.zoom * is / was, 0.5, 3.2); ptr[e.pointerId] = p; }
    else if (!ids.length && e.pointerType === "mouse") { var i = map.pick(p[0], p[1]), tip = $("tip"); map.hov = i; if (i >= 0) { tip.textContent = S.L.nodes[i].q; tip.hidden = false; tip.style.left = Math.max(8, Math.min(p[0], cv.clientWidth - 320)) + "px"; tip.style.top = Math.min(p[1], cv.clientHeight - 70) + "px"; cv.style.cursor = "pointer"; } else { tip.hidden = true; cv.style.cursor = ""; } }
  });
  function up(e) { var had = ptr[e.pointerId]; delete ptr[e.pointerId]; cv.classList.remove("drag"); if (had && start && !start.many && e.type === "pointerup" && Math.hypot(e.clientX - start.x, e.clientY - start.y) < (e.pointerType === "mouse" ? 5 : 12)) { var p = at(e); select(map.pick(p[0], p[1])); } if (!Object.keys(ptr).length) { start = null; clearTimeout(resume); resume = setTimeout(function () { map.auto = true; }, 3500); } }
  cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up); cv.addEventListener("lostpointercapture", up); cv.addEventListener("pointerleave", function () { map.hov = -1; $("tip").hidden = true; });
  cv.addEventListener("wheel", function (e) { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); map.zoom = clamp(map.zoom * Math.exp(-e.deltaY * 0.0025), 0.5, 3.2); }, { passive: false });
  $("zin").addEventListener("click", function () { map.zoom = clamp(map.zoom * 1.25, 0.5, 3.2); }); $("zout").addEventListener("click", function () { map.zoom = clamp(map.zoom / 1.25, 0.5, 3.2); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && map.sel >= 0) select(-1); });

  /* ---------- looking at another moment (this moves only what this page shows) ---------- */
  var seek = $("seek");
  function seekTo() { if (!S.L) return; var span = Math.max(1, S.mode === "live" ? Math.max(S.L.end, S.live.clock + (performance.now() - S.live.wall) / 1000) : S.L.end), t = seek.value / 1000 * span; if (S.mode === "live") S.look = seek.value >= 995 ? null : t; S.t = S.look != null || S.mode !== "live" ? t : S.t; jump(S.t); S.lastDom = 0; }
  seek.addEventListener("input", function () { S.drag = true; seekTo(); }); seek.addEventListener("change", function () { S.drag = false; seekTo(); });
  ["pointerup", "pointercancel", "blur"].forEach(function (n) { seek.addEventListener(n, function () { S.drag = false; }); });
  $("golive").addEventListener("click", function () { S.look = null; S.t = S.live.clock + (performance.now() - S.live.wall) / 1000; jump(S.t); });

  /* ---------- where the lesson comes from ---------- */
  function getFeed() { var pick = S.pick; return fetch(pick ? "feed?r=" + encodeURIComponent(pick) : "feed", { cache: "no-store", credentials: "omit" }).then(function (r) { if (!r.ok) throw new Error(r.status); var tag = r.headers.get("ETag"); return r.json().then(function (j) { if (pick === S.pick) { load(j, tag); drawPick(); } }); }); }
  /* The list of finished lessons. Choosing one only changes what this visitor is shown. */
  function label(it) { return it.title + (it.long ? " · long questions" : "") + (day(it.day) ? " · " + day(it.day) : "") + " · " + it.minutes + " min" + (it.score != null && it.of ? " · exam " + it.score + " of " + it.of : ""); }
  function drawPick() {
    var row = $("pickrow"), sel = $("pick"), items = S.items || [], show = items.length > 1 || (S.liveNow && items.length > 0);
    row.hidden = !show; $("menuBtn").hidden = !show && $("how").hidden; if (!show) return;
    var want = S.pick || (S.liveNow ? "" : S.first || ""), key = (S.liveNow ? "L" : "-") + items.map(function (it) { return it.k; }).join(",");
    if (sel.getAttribute("data-key") !== key) {
      sel.setAttribute("data-key", key); clear(sel);
      if (S.liveNow) { var o = el("option", null, "Live now"); o.value = ""; sel.appendChild(o); }
      items.forEach(function (it) { var o = el("option", null, "Replay: " + label(it)); o.value = it.k; sel.appendChild(o); });
    }
    if (sel.value !== want) sel.value = want;
  }
  function getList() {
    return fetch("list", { cache: "no-store", credentials: "omit" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
      if (!j) return; S.items = (j.items || []).filter(function (it) { return it && typeof it.k === "string" && typeof it.title === "string"; }); S.first = j.first || null; var was = S.liveNow; S.liveNow = !!j.live;
      if (S.pick && !S.items.some(function (it) { return it.k === S.pick; })) { S.pick = null; getFeed().catch(function () { }); }      /* the server restarted and gave out new keys */
      drawPick(); if (was !== S.liveNow && S.snap) build();
    }).catch(function () { });
  }
  /* The About button and the menu only open and close a panel on this page. */
  var POPS = [["aboutBtn", "about"], ["menuBtn", "menu"]];
  function openPop(which) { POPS.forEach(function (p) { var on = p[1] === which; $(p[1]).hidden = !on; $(p[0]).setAttribute("aria-expanded", on ? "true" : "false"); }); }
  POPS.forEach(function (p) { $(p[0]).addEventListener("click", function (e) { e.stopPropagation(); openPop($(p[1]).hidden ? p[1] : null); }); $(p[1]).addEventListener("click", function (e) { e.stopPropagation(); }); });
  document.addEventListener("click", function () { openPop(null); });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") openPop(null); });
  $("menuBtn").hidden = $("pickrow").hidden && $("how").hidden;
  $("pick").addEventListener("change", function () {
    var v = this.value; S.pick = v && !(v === S.first && !S.liveNow) ? v : null; S.v = null;
    getFeed().catch(function () { });
  });
  function poll() {
    if (document.hidden) return;
    fetch("now", { cache: "no-store", credentials: "omit" }).then(function (r) { return r.ok ? r.json() : null; }).then(function (n) { if (!n) return; S.words = S.mode === "live" ? n.words || null : null; if ((n.mode === "live") !== S.liveNow) getList(); if (n.mode === "live" && S.mode === "live" && typeof n.clock === "number") S.live = { clock: n.clock, wall: performance.now() }; if (!S.pick && (n.v !== S.v || !S.snap)) { var v = n.v; return getFeed().then(function () { S.v = v; }); } }).catch(function () { });
  }
  if (window.WATCH_DATA) load(window.WATCH_DATA, "built-in");
  else { getFeed().catch(function () { $("lede").textContent = "The lesson could not be reached just now. This page will keep trying."; }); getList(); setInterval(poll, 1500); setInterval(function () { if (!document.hidden) getList(); }, 60000); }
  requestAnimationFrame(tick);
})();
