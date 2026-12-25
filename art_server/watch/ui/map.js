/* Watch it learn: the lesson as something you can ask about at any moment, and the floating map that draws it.
   Nothing here talks to the server. It is handed a snapshot and a time, and it draws. */
(function (root) {
  "use strict";
  var TAU = Math.PI * 2, GOLD = 2.399963229728653;
  var RGB = { wait: [86, 104, 140], wrong: [255, 82, 110], redo: [255, 204, 64], right: [54, 232, 160], saved: [54, 232, 160], aside: [120, 124, 138] };
  var CYAN = [108, 214, 255], CORAL = [255, 145, 112], WHITE = [236, 244, 255];
  var GOOD = { right: 1, saved: 1 };

  function norm(v) { var l = Math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; }
  function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
  function fib(k, n) {
    if (n <= 1) return norm([0.3, 0.25, 0.9]);
    var y = 1 - 2 * (k + 0.5) / n, r = Math.sqrt(Math.max(0, 1 - y * y)), a = k * GOLD + 0.6; return [r * Math.cos(a), y, r * Math.sin(a)];
  }
  function rgba(c, a) { return "rgba(" + (c[0] | 0) + "," + (c[1] | 0) + "," + (c[2] | 0) + "," + (a < 0 ? 0 : a > 1 ? 1 : a).toFixed(3) + ")"; }
  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function ease(x) { x = clamp(x, 0, 1); return x * x * (3 - 2 * x); }

  /* ---------- the lesson ---------- */
  function Lesson(s) {
    var L = this; L.s = s; L.nodes = s.nodes || []; L.end = Math.max(1, s.at || 0); L.ideas = s.ideas || [];
    var h = [];
    L.nodes.forEach(function (n, i) { (n.story || []).forEach(function (m, j) { h.push({ at: m[0], type: "node", i: i, j: j, state: m[5], kind: m[1], key: "n" + i + ":" + m[0] + ":" + m[1] + ":" + j }); }); });
    (s.calls || []).forEach(function (c, k) { h.push({ at: c[0], type: "call", job: c[1], key: "c" + k }); });
    (s.fixes || []).forEach(function (f, k) { h.push({ at: f[0], type: "fix", i: f[1], seconds: f[2], weights: f[3], block: f[4], ok: f[5], key: "f" + k }); });
    (s.links || []).forEach(function (l, k) { h.push({ at: l[2], type: "moved", k: k, key: "m" + k }); if (l[3] != null) h.push({ at: l[3], type: "adjusted", k: k, key: "a" + k }); });
    (s.exams || []).forEach(function (e, k) { h.push({ at: e.at, type: "exam", k: k, key: "e" + k }); });
    h.sort(function (a, b) { return a.at - b.at; }); L.happenings = h;
    L.layout(); L.weave();
  }
  /* What a question is at second t: wait, wrong, redo, right, saved or aside. */
  Lesson.prototype.stateAt = function (i, t) {
    var st = this.nodes[i].story, out = "wait";
    for (var j = 0; j < st.length && st[j][0] <= t; j++) out = st[j][5];
    return out;
  };
  Lesson.prototype.seenAt = function (i, t) { var st = this.nodes[i].story, n = 0; while (n < st.length && st[n][0] <= t) n++; return n; };
  function last(series, t, col) { var v = null; for (var i = 0; i < series.length && series[i][0] <= t; i++) v = series[i]; return v ? (col == null ? v : v[col]) : null; }
  /* The numbers of the lesson at second t. */
  Lesson.prototype.countsAt = function (t) {
    var s = this.s, L = this, c = { right: 0, wrong: 0, redo: 0, wait: 0, aside: 0, of: L.nodes.length, fixed: 0, calls: 0, exam: null, exams: 0 };
    for (var i = 0; i < L.nodes.length; i++) { var st = L.stateAt(i, t); if (GOOD[st]) c.right++; else c[st]++; }
    (s.fixes || []).forEach(function (f) { if (f[0] <= t && f[5]) c.fixed++; });
    (s.calls || []).forEach(function (x) { if (x[0] <= t) c.calls++; });
    (s.exams || []).forEach(function (e) { if (e.at <= t) { c.exam = e; c.exams++; } });
    var atEnd = t >= L.end;
    c.weights = atEnd && s.weights ? s.weights : (last(s.wseries || [], t, 1) || 0);
    var o = last(s.oseries || [], t); c.old = atEnd && s.old ? s.old : o ? [o[1], o[2]] : null;
    return c;
  };
  /* Where every dot floats. Each idea is a lobe around the learner; lesson questions sit close in, exam questions further out. */
  Lesson.prototype.layout = function () {
    var L = this, K = Math.max(1, L.ideas.length), extra = L.nodes.some(function (n) { return n.idea < 0; }) ? 1 : 0, G = K + extra;
    var amax = Math.min(1.3, 2.3 / Math.sqrt(G));
    L.hubs = [];
    for (var k = 0; k < G; k++) {
      var ang = k / G * TAU + 0.5, d = G <= 3 ? norm([Math.cos(ang), 0.42 * Math.sin(ang * 1.5 + 0.8), Math.sin(ang)]) : fib(k, G), u = norm(cross(d, Math.abs(d[1]) > 0.9 ? [1, 0, 0] : [0, 1, 0])), v = cross(d, u);
      L.hubs.push({ d: d, u: u, v: v, p: [d[0] * 178, d[1] * 178, d[2] * 178], name: k < L.ideas.length ? L.ideas[k] : "", shells: { a: [], b: [], c: [] } });
    }
    L.nodes.forEach(function (n, i) { var g = n.idea >= 0 && n.idea < K ? n.idea : K; n.g = g; L.hubs[Math.min(g, G - 1)].shells[n.kind === "exam" ? "b" : n.kind === "old" ? "c" : "a"].push(i); });
    var R = { a: 238, b: 318, c: 384 };
    L.hubs.forEach(function (H, hi) {
      ["a", "b", "c"].forEach(function (sh, si) {
        var list = H.shells[sh], n = list.length, a = Math.min(amax, 0.3 + 0.125 * Math.sqrt(n));
        list.forEach(function (i, k) {
          var th = a * Math.sqrt((k + 0.5) / n), ph = k * GOLD + si * 1.3 + hi, c = Math.cos(th), s = Math.sin(th), r = R[sh] + ((i * 37) % 23) - 11;
          var x = c * H.d[0] + s * (Math.cos(ph) * H.u[0] + Math.sin(ph) * H.v[0]), y = c * H.d[1] + s * (Math.cos(ph) * H.u[1] + Math.sin(ph) * H.v[1]), z = c * H.d[2] + s * (Math.cos(ph) * H.u[2] + Math.sin(ph) * H.v[2]);
          L.nodes[i].home = [x * r, y * r, z * r];
        });
      });
    });
  };
  /* The threads between questions. A question that comes right is tied to the nearest ones of its idea that were right before it. */
  Lesson.prototype.weave = function () {
    var L = this, first = L.nodes.map(function (n) { for (var j = 0; j < n.story.length; j++) if (GOOD[n.story[j][5]]) return n.story[j][0]; return null; });
    L.firstRight = first; L.threads = [];
    var byIdea = {};
    L.nodes.forEach(function (n, i) { if (first[i] != null) (byIdea[n.g] = byIdea[n.g] || []).push(i); });
    Object.keys(byIdea).forEach(function (g) {
      var list = byIdea[g].sort(function (a, b) { return first[a] - first[b] || a - b; });
      list.forEach(function (b, k) {
        if (!k) return;
        var pb = L.nodes[b].home, near = list.slice(0, k).map(function (a) { var pa = L.nodes[a].home, dx = pa[0] - pb[0], dy = pa[1] - pb[1], dz = pa[2] - pb[2]; return [dx * dx + dy * dy + dz * dz, a]; }).sort(function (x, y) { return x[0] - y[0]; });
        L.threads.push({ a: near[0][1], b: b, born: first[b] });
        if (near.length > 2 && near[1][0] < near[0][0] * 2.6) L.threads.push({ a: near[1][1], b: b, born: first[b] });
      });
    });
  };

  /* ---------- the map ---------- */
  function MapView(canvas, opts) {
    var M = this; opts = opts || {};
    M.cv = canvas; M.ctx = canvas.getContext("2d"); M.make = opts.makeCanvas || function (w, h) { var c = document.createElement("canvas"); c.width = w; c.height = h; return c; };
    M.yaw = 0.6; M.pitch = 0.22; M.zoom = 1; M.spin = 0.07; M.auto = true; M.still = !!opts.still;
    M.sel = -1; M.hov = -1; M.bursts = []; M.sprites = {}; M.shown = []; M.L = null; M.vis = []; M.arcs = []; M.th = []; M.stars = [];
    for (var i = 0; i < 170; i++) { var d = fib(i, 170); M.stars.push([d[0] * 1400, d[1] * 1400, d[2] * 1400, 0.25 + ((i * 7919) % 100) / 140]); }
  }
  MapView.prototype.sprite = function (c) {
    var key = c.join(","), s = this.sprites[key];
    if (!s) {
      s = this.sprites[key] = this.make(64, 64); var x = s.getContext("2d"), g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
      g.addColorStop(0, rgba([255, 255, 255], 0.95)); g.addColorStop(0.16, rgba(c, 0.95)); g.addColorStop(0.42, rgba(c, 0.28)); g.addColorStop(1, rgba(c, 0));
      x.fillStyle = g; x.fillRect(0, 0, 64, 64);
    }
    return s;
  };
  MapView.prototype.setLesson = function (L) {
    var M = this, old = M.vis, was = M.L; M.L = L;
    M.vis = L.nodes.map(function (n, i) { var o = was && was.nodes[i] && was.nodes[i].q === n.q ? old[i] : null; return o || { p: [n.home[0] * 0.2, n.home[1] * 0.2, n.home[2] * 0.2], c: RGB.wait.slice(), a: 0, st: "wait" }; });
    M.th = L.threads.map(function (t) { return { g: 0, c: RGB.right.slice() }; });
    M.arcs = (L.s.links || []).map(function () { return { g: 0, heat: 0, c: RGB.wrong.slice() }; });
    if (M.sel >= L.nodes.length) M.sel = -1;
  };
  /* Something just happened in the lesson: show it. */
  MapView.prototype.fire = function (h, nowMs) {
    var M = this, B = M.bursts; if (M.still) return;
    if (h.type === "node") B.push({ type: "ring", i: h.i, c: RGB[h.state] || RGB.wait, t0: nowMs, dur: h.state === "wrong" ? 1500 : 1100, big: h.state === "wrong" || h.state === "saved" ? 1.5 : 1 });
    else if (h.type === "fix") B.push({ type: "edit", i: h.i, block: h.block, text: h.weights ? h.weights.toLocaleString("en-US") + " weights" + (h.block >= 0 ? " · block " + h.block : "") : "", t0: nowMs, dur: 2400 });
    else if (h.type === "call") B.push({ type: "call", job: h.job, t0: nowMs, dur: 1700 });
    else if (h.type === "exam") B.push({ type: "wave", t0: nowMs, dur: 2600 });
    else if (h.type === "moved") B.push({ type: "jolt", k: h.k, t0: nowMs, dur: 1600 });
    if (B.length > 120) B.splice(0, B.length - 120);
  };
  MapView.prototype.project = function (p, o) {
    var M = this, cy = M._cy, sy = M._sy, cp = M._cp, sp = M._sp, x = p[0] * cy + p[2] * sy, z = -p[0] * sy + p[2] * cy, y = p[1] * cp - z * sp; z = p[1] * sp + z * cp;
    var k = M._f / (1050 + z); o = o || {}; o.x = M._cx + x * k; o.y = M._cyy - y * k; o.z = z; o.k = k; return o;
  };
  MapView.prototype.pick = function (x, y) {
    var M = this, best = -1, bd = 18 * 18;
    for (var i = 0; i < M.shown.length; i++) { var s = M.shown[i]; if (!s) continue; var dx = s.x - x, dy = s.y - y, d = dx * dx + dy * dy - (s.z < 0 ? 30 : 0); if (d < bd) { bd = d; best = i; } }
    return best;
  };
  MapView.prototype.frame = function (t, nowMs, w, h, dpr) {
    var M = this, x = M.ctx, L = M.L; dpr = dpr || 1;
    x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
    if (!L) return;
    var sec = nowMs / 1000; if (M.auto && !M.still) M.yaw += M.spin * Math.min(0.05, M._dt == null ? 0.016 : (nowMs - M._last) / 1000); M._dt = 1; M._last = nowMs;
    M._cy = Math.cos(M.yaw); M._sy = Math.sin(M.yaw); M._cp = Math.cos(M.pitch); M._sp = Math.sin(M.pitch); M._cx = w / 2; M._cyy = h / 2; M._f = 1050 * Math.min(w * (w < 640 ? 1.75 : 1.05), h * 1.25) / 860 * M.zoom;
    var o = {}, i, k, q = M.still ? 1 : 0.12;
    x.globalCompositeOperation = "lighter";

    // far points, so turning the map feels like moving through it
    for (i = 0; i < M.stars.length; i++) { var s = M.stars[i]; M.project(s, o); if (o.z > -200) continue; x.fillStyle = rgba(CYAN, 0.10 + 0.16 * s[3]); x.fillRect(o.x, o.y, 1.2, 1.2); }

    // the old answers it still holds: a faint shell around everything
    var c = L.countsAt(t), held = c.old ? Math.min(420, c.old[0]) : 0;
    for (i = 0; i < held; i++) { var d = fib(i, Math.max(held, 60)); M.project([d[0] * 455, d[1] * 455, d[2] * 455], o); var dep = clamp(0.5 - o.z / 950, 0.12, 1); x.fillStyle = rgba(CYAN, 0.34 * dep); var r = 1.15 * o.k * (0.8 + dep * 0.5); x.fillRect(o.x - r, o.y - r, r * 2, r * 2); }

    // every question eases toward where it belongs and what it is right now
    M.shown.length = L.nodes.length;
    for (i = 0; i < L.nodes.length; i++) {
      var n = L.nodes[i], v = M.vis[i], st = L.stateAt(i, t), tc = RGB[st], fl = M.still ? 0 : 5;
      var hx = n.home[0] + fl * Math.sin(sec * 0.55 + i * 1.7), hy = n.home[1] + fl * Math.sin(sec * 0.47 + i * 2.3), hz = n.home[2] + fl * Math.cos(sec * 0.51 + i * 1.1);
      v.p[0] += (hx - v.p[0]) * q; v.p[1] += (hy - v.p[1]) * q; v.p[2] += (hz - v.p[2]) * q;
      v.c[0] += (tc[0] - v.c[0]) * q; v.c[1] += (tc[1] - v.c[1]) * q; v.c[2] += (tc[2] - v.c[2]) * q; v.a += ((st === "wait" ? 0.6 : 1) - v.a) * q; v.st = st;
      M.shown[i] = M.project(v.p, M.shown[i] || {});
    }
    var core = M.project([0, 0, 0], {});
    function line(a, b, col, alpha, wd) { x.strokeStyle = rgba(col, alpha); x.lineWidth = wd; x.beginPath(); x.moveTo(a.x, a.y); x.lineTo(b.x, b.y); x.stroke(); }
    function depth(z) { return clamp(0.62 - z / 760, 0.2, 1.15); }

    // the learner reaches each idea, each idea reaches its questions
    var hubs = L.hubs.map(function (H) { return M.project(H.p, {}); });
    hubs.forEach(function (hp, hi) { var a = 0.2 * depth(hp.z); line(core, hp, CYAN, a, 1.2); var f = (sec * 0.35 + hi * 0.37) % 1; x.fillStyle = rgba(WHITE, 0.55 * depth(hp.z)); x.beginPath(); x.arc(core.x + (hp.x - core.x) * f, core.y + (hp.y - core.y) * f, 1.5, 0, TAU); x.fill(); });
    for (i = 0; i < L.nodes.length; i++) { var sp = M.shown[i], vv = M.vis[i], hp2 = hubs[Math.min(L.nodes[i].g, hubs.length - 1)]; line(hp2, sp, vv.c, (vv.st === "wait" ? 0.035 : 0.085) * depth(sp.z), 1); }

    // threads between questions: green while both hold, red while one of them is being redone
    for (k = 0; k < L.threads.length; k++) {
      var T = L.threads[k], tv = M.th[k], alive = T.born <= t ? 1 : 0; tv.g += (alive - tv.g) * (M.still ? 1 : 0.07); if (tv.g < 0.01) continue;
      var sa = L.stateAt(T.a, t), sb = L.stateAt(T.b, t), ok = GOOD[sa] && GOOD[sb], tc2 = ok ? RGB.right : RGB.wrong;
      tv.c[0] += (tc2[0] - tv.c[0]) * q; tv.c[1] += (tc2[1] - tv.c[1]) * q; tv.c[2] += (tc2[2] - tv.c[2]) * q;
      var A = M.shown[T.a], B = M.shown[T.b], g = ease(tv.g), ex = { x: A.x + (B.x - A.x) * g, y: A.y + (B.y - A.y) * g };
      line(A, ex, tv.c, (ok ? 0.30 : 0.75) * depth((A.z + B.z) / 2), ok ? 1 : 1.6);
    }

    // a fix that moved another answer: a red arc until that answer is adjusted, then green
    (L.s.links || []).forEach(function (l, k2) {
      var av = M.arcs[k2], on = l[2] <= t ? 1 : 0, fixed = l[3] != null && l[3] <= t; av.g += (on - av.g) * (M.still ? 1 : 0.08); if (av.g < 0.01) return;
      var tc3 = fixed ? RGB.right : RGB.wrong; av.c[0] += (tc3[0] - av.c[0]) * q; av.c[1] += (tc3[1] - av.c[1]) * q; av.c[2] += (tc3[2] - av.c[2]) * q; av.heat += ((fixed ? 0.3 : 1) - av.heat) * 0.03;
      var A2 = M.shown[l[0]], B2 = M.shown[l[1]], pa = M.vis[l[0]].p, pb = M.vis[l[1]].p, mid = M.project([(pa[0] + pb[0]) * 0.62, (pa[1] + pb[1]) * 0.62, (pa[2] + pb[2]) * 0.62], {});
      x.strokeStyle = rgba(av.c, (0.25 + 0.6 * av.heat) * av.g); x.lineWidth = fixed ? 1.3 : 2; x.beginPath(); x.moveTo(A2.x, A2.y); x.quadraticCurveTo(mid.x, mid.y, A2.x + (B2.x - A2.x) * 1, B2.y); x.stroke();
      if (!fixed && !M.still) for (var d2 = 0; d2 < 3; d2++) { var f2 = (sec * 0.9 + d2 / 3) % 1, u = 1 - f2; x.drawImage(M.sprite(RGB.wrong), u * u * A2.x + 2 * u * f2 * mid.x + f2 * f2 * B2.x - 7, u * u * A2.y + 2 * u * f2 * mid.y + f2 * f2 * B2.y - 7, 14, 14); }
    });

    // the learner in the middle, with its blocks in a ring
    var blocks = L.s.blocks || 24, pulse = M.still ? 0.5 : 0.5 + 0.5 * Math.sin(sec * 2.1), cr = 30 * core.k;
    x.drawImage(M.sprite(CYAN), core.x - cr * 3.4, core.y - cr * 3.4, cr * 6.8, cr * 6.8); x.drawImage(M.sprite(WHITE), core.x - cr * (1.3 + 0.12 * pulse), core.y - cr * (1.3 + 0.12 * pulse), cr * (2.6 + 0.24 * pulse), cr * (2.6 + 0.24 * pulse));
    var hot = {}; M.bursts.forEach(function (b) { if (b.type === "edit" && b.block >= 0) hot[b.block] = Math.max(hot[b.block] || 0, 1 - (nowMs - b.t0) / b.dur); });
    M._ring = [];
    for (i = 0; i < blocks; i++) { var a2 = i / blocks * TAU + (M.still ? 0 : sec * 0.12), bp = M.project([Math.cos(a2) * 62, Math.sin(a2 * 2 + sec * 0.3) * 3, Math.sin(a2) * 62], {}); M._ring[i] = bp; var hh = hot[i] || 0, rr = (1.6 + 3.2 * hh) * bp.k; x.fillStyle = rgba(hh ? CORAL : CYAN, (0.5 + 0.5 * hh) * depth(bp.z)); x.beginPath(); x.arc(bp.x, bp.y, rr, 0, TAU); x.fill(); if (hh) x.drawImage(M.sprite(CORAL), bp.x - 12 * hh - 4, bp.y - 12 * hh - 4, 24 * hh + 8, 24 * hh + 8); }
    for (k = 0; k < 2; k++) { x.strokeStyle = rgba(CYAN, 0.22); x.lineWidth = 1; x.beginPath(); for (i = 0; i <= 48; i++) { var a3 = i / 48 * TAU, tilt = k ? 1.1 : -0.7, rp = M.project([Math.cos(a3) * 88, Math.sin(a3) * 88 * Math.sin(tilt + sec * (M.still ? 0 : 0.2)), Math.sin(a3) * 88 * Math.cos(tilt + sec * (M.still ? 0 : 0.2))], o); if (i) x.lineTo(rp.x, rp.y); else x.moveTo(rp.x, rp.y); } x.stroke(); }

    // the helper minds, circling the learner
    var jobs = L.s.jobs || [], minds = [], busy = {};
    M.bursts.forEach(function (b) { if (b.type === "call") busy[b.job] = Math.max(busy[b.job] || 0, 1 - (nowMs - b.t0) / b.dur); });
    for (i = 0; i < jobs.length; i++) { var a4 = i / jobs.length * TAU + (M.still ? 0.4 : sec * 0.16), mp = M.project([Math.cos(a4) * 112, 30 * Math.sin(a4 * 2 + 1), Math.sin(a4) * 112], {}); minds.push(mp); var bz = busy[i] || 0, mr = (7 + 9 * bz) * mp.k; if (bz) { line(mp, core, WHITE, 0.75 * bz, 1.6); var f3 = (1 - bz) * 2 % 1; x.drawImage(M.sprite(WHITE), mp.x + (core.x - mp.x) * f3 - 6, mp.y + (core.y - mp.y) * f3 - 6, 12, 12); } x.drawImage(M.sprite(bz ? WHITE : CORAL), mp.x - mr * 1.6, mp.y - mr * 1.6, mr * 3.2, mr * 3.2); }

    // the questions, far ones first
    var order = []; for (i = 0; i < L.nodes.length; i++) order.push(i); order.sort(function (a, b) { return M.shown[b].z - M.shown[a].z; });
    for (k = 0; k < order.length; k++) {
      i = order[k]; var S = M.shown[i], V = M.vis[i], N = L.nodes[i], dd = depth(S.z), base = (N.kind === "exam" ? 5.2 : N.kind === "old" ? 4.6 : 6.4) * S.k, rad = base * (V.st === "wait" ? 0.8 : 1) * (V.st === "wrong" && !M.still ? 1.1 + 0.25 * Math.sin(sec * 6 + i) : 1);
      x.globalAlpha = clamp(V.a * dd, 0, 1); x.drawImage(M.sprite(V.st === "wait" ? RGB.wait : V.st === "wrong" ? RGB.wrong : V.st === "redo" ? RGB.redo : V.st === "aside" ? RGB.aside : RGB.right), S.x - rad * 2.6, S.y - rad * 2.6, rad * 5.2, rad * 5.2); x.globalAlpha = 1;
      if (V.st === "redo") { x.strokeStyle = rgba(RGB.redo, 0.9 * dd); x.lineWidth = 1.4; var a5 = M.still ? 0.5 : sec * 3 + i; x.beginPath(); x.arc(S.x, S.y, base * 1.9, a5, a5 + 1.9); x.stroke(); x.beginPath(); x.arc(S.x, S.y, base * 1.9, a5 + Math.PI, a5 + Math.PI + 1.9); x.stroke(); }
      if (V.st === "saved") { x.strokeStyle = rgba(RGB.right, 0.5 * dd); x.lineWidth = 1; x.beginPath(); x.arc(S.x, S.y, base * 1.55, 0, TAU); x.stroke(); }
      if (N.kind === "exam" && V.st !== "wait") { x.strokeStyle = rgba(WHITE, 0.35 * dd); x.lineWidth = 1; x.strokeRect(S.x - base * 1.05, S.y - base * 1.05, base * 2.1, base * 2.1); }
    }

    // what just happened
    for (k = M.bursts.length - 1; k >= 0; k--) {
      var b = M.bursts[k], u2 = (nowMs - b.t0) / b.dur; if (u2 >= 1) { M.bursts.splice(k, 1); continue; } if (u2 < 0) continue;
      if (b.type === "ring" && M.shown[b.i]) { var P = M.shown[b.i]; x.strokeStyle = rgba(b.c, (1 - u2) * 0.9); x.lineWidth = 2.2 * (1 - u2) + 0.4; x.beginPath(); x.arc(P.x, P.y, (6 + 34 * b.big * ease(u2)) * P.k, 0, TAU); x.stroke(); }
      else if (b.type === "edit" && M.shown[b.i]) { var P2 = M.shown[b.i], from = b.block >= 0 && M._ring[b.block] ? M._ring[b.block] : core, f4 = ease(clamp(u2 * 3, 0, 1)); line(from, { x: from.x + (P2.x - from.x) * f4, y: from.y + (P2.y - from.y) * f4 }, CORAL, 0.8 * (1 - u2), 1.6); x.drawImage(M.sprite(CORAL), from.x + (P2.x - from.x) * f4 - 9, from.y + (P2.y - from.y) * f4 - 9, 18, 18);
        if (b.text) { x.globalCompositeOperation = "source-over"; x.font = "600 " + Math.round(11.5) + "px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"; x.textAlign = "center"; x.fillStyle = rgba(CORAL, clamp((1 - u2) * 1.6, 0, 1)); x.fillText(b.text, P2.x, P2.y - 16 - 18 * u2); x.globalCompositeOperation = "lighter"; } }
      else if (b.type === "wave") { x.strokeStyle = rgba(CYAN, 0.5 * (1 - u2)); x.lineWidth = 2; x.beginPath(); x.arc(core.x, core.y, 480 * ease(u2) * core.k, 0, TAU); x.stroke(); }
      else if (b.type === "jolt" && L.s.links[b.k]) { var P3 = M.shown[L.s.links[b.k][1]]; if (P3) { x.strokeStyle = rgba(RGB.redo, 1 - u2); x.lineWidth = 2; x.beginPath(); x.arc(P3.x, P3.y, (8 + 40 * ease(u2)) * P3.k, 0, TAU); x.stroke(); } }
    }

    // names
    x.globalCompositeOperation = "source-over"; x.textAlign = "center"; x.textBaseline = "middle";
    var small = Math.min(w, h) < 520;
    hubs.forEach(function (hp, hi) { var nm = L.hubs[hi].name; if (!nm) return; var dd2 = depth(hp.z); x.font = "600 " + (small ? 10 : 12) + "px ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif"; var tw = x.measureText(nm.toUpperCase()).width + 16; x.fillStyle = "rgba(6,10,22," + (0.7 * dd2).toFixed(2) + ")"; x.strokeStyle = rgba(CYAN, 0.5 * dd2); x.lineWidth = 1; x.beginPath(); if (x.roundRect) x.roundRect(hp.x - tw / 2, hp.y - 10, tw, 20, 10); else x.rect(hp.x - tw / 2, hp.y - 10, tw, 20); x.fill(); x.stroke(); x.fillStyle = rgba(WHITE, clamp(dd2, 0.35, 1)); x.fillText(nm.toUpperCase(), hp.x, hp.y + 0.5); });
    if (!small) minds.forEach(function (mp, mi) { x.font = "600 11px ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif"; x.fillStyle = rgba(CORAL, clamp(depth(mp.z) * (0.85 + (busy[mi] || 0)), 0.5, 1)); x.fillText(jobs[mi], mp.x, mp.y + 15 * mp.k + 6); });
    [M.hov, M.sel].forEach(function (i2, which) { if (i2 < 0 || !M.shown[i2]) return; var P4 = M.shown[i2]; x.strokeStyle = rgba(WHITE, which ? 0.95 : 0.6); x.lineWidth = which ? 1.8 : 1.2; x.beginPath(); x.arc(P4.x, P4.y, 12 * P4.k + 3, 0, TAU); x.stroke(); if (which) { x.beginPath(); x.arc(P4.x, P4.y, 17 * P4.k + 5, 0, TAU); x.strokeStyle = rgba(WHITE, 0.35); x.stroke(); } });
  };


  /* ---------- the close-up: the learner's blocks in a row, and one repair going into the weights ----------
     The block numbers, the weight counts and the old-answer counts come from the lesson's record. Where each spark sits inside a block is a drawing. */
  function frac(v) { return v - Math.floor(v); }
  function Scope(canvas) { this.cv = canvas; this.ctx = canvas.getContext("2d"); this.key = ""; this.ph = "ask"; this.d = { blocks: 24, trial: [], block: -1 }; this.t0 = 0; this.beat = 0; this.still = false; this.open = []; }
  Scope.prototype.set = function (ph, d, nowMs) { var key = ph + "|" + d.key; if (key !== this.key) { this.key = key; this.t0 = nowMs; this.beat = 0; } this.ph = ph; this.d = d; };
  Scope.prototype.frame = function (nowMs, w, h, dpr, heat) {
    var S = this, x = S.ctx, d = S.d, n = Math.max(1, d.blocks || 24), ph = S.ph, e = S.still ? 1e7 : nowMs - S.t0, i, F = "ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif";
    x.setTransform(dpr, 0, 0, dpr, 0, 0); x.clearRect(0, 0, w, h);
    if (ph === "edit") S.beat = e < 1100 ? 0 : e < 1900 ? 1 : e < 2600 ? 2 : e < 3800 ? 3 : 4;
    var trial = d.trial || [], hot = ph === "edit" || ph === "size" ? d.block : ph === "pick" ? (d.block >= 0 ? d.block : trial.length && !S.still ? trial[Math.floor(e / 430) % trial.length] : -1) : -1, opened = ph === "edit" || ph === "size";
    if (S.open.length !== n) { S.open = []; for (i = 0; i < n; i++) S.open.push(0); }
    for (i = 0; i < n; i++) S.open[i] += ((opened && i === hot ? 1 : 0) - S.open[i]) * (S.still ? 1 : 0.16);
    var padL = 10, padR = 10, top = 30, bot = h - 40, gap = w < 430 ? 1.5 : 3, tot = 0, ws = [], xs = [], cx = padL;
    for (i = 0; i < n; i++) { ws.push(1 + (w < 430 ? 6 : 4.5) * S.open[i]); tot += ws[i]; }
    var unit = Math.max(1, (w - padL - padR - gap * (n - 1)) / tot); for (i = 0; i < n; i++) { xs.push(cx); cx += ws[i] * unit + gap; }
    var endX = cx - gap, hotX = hot >= 0 && hot < n ? xs[hot] + ws[hot] * unit / 2 : -1;

    // the signal: a question on its way through the blocks
    var u = -1, c1 = CYAN, c2 = CYAN, doneGood = ph === "right" || ph === "passed" || (ph === "edit" && S.beat >= 2);
    if (!S.still) {
      if (ph === "ask" || ph === "check" || ph === "adjust") u = (e % (ph === "check" ? 900 : 1900)) / (ph === "check" ? 700 : 1300);
      else if (ph === "wrong") { u = e / 1000; c2 = RGB.wrong; }
      else if (ph === "right") { u = e / 900; c1 = c2 = RGB.right; }
      else if (ph === "pick") u = (e % 2400) / 1500;
      else if (ph === "edit" && S.beat === 1) { u = (e - 1100) / 800; c2 = RGB.right; }
      else if (ph === "passed") { u = (e % 2600) / 1600; c1 = c2 = RGB.right; }
      if (ph === "adjust") c1 = c2 = RGB.redo;
    }
    var sx = u >= 0 && u <= 1.05 ? padL + (endX - padL) * Math.min(1, u) : -1, turn = hotX >= 0 && ph === "edit" ? hotX : (padL + endX) / 2;

    // the blocks
    for (i = 0; i < n; i++) {
      var bw = ws[i] * unit, bx = xs[i], mid = bx + bw / 2, near = sx >= 0 ? clamp(1 - Math.abs(sx - mid) / Math.max(24, w * 0.07), 0, 1) : 0, isHot = i === hot, ht = heat && heat[i] ? heat[i] : 0;
      var col = sx >= 0 && mid > turn ? c2 : c1, lit = doneGood && (ph !== "edit" || i >= hot);
      x.fillStyle = rgba(CYAN, 0.07); x.fillRect(bx, top, bw, bot - top);
      if (ht > 0) { x.fillStyle = rgba(CORAL, (0.1 + 0.3 * ht) * (1 - 0.8 * S.open[i])); x.fillRect(bx, top, bw, bot - top); }
      if (lit) { x.fillStyle = rgba(RGB.right, 0.13); x.fillRect(bx, top, bw, bot - top); }
      if (near > 0) { x.fillStyle = rgba(col, 0.55 * near); x.fillRect(bx, top, bw, bot - top); }
      if (isHot && ph === "pick") { x.fillStyle = rgba(RGB.redo, 0.5); x.fillRect(bx, top, bw, bot - top); }
      x.strokeStyle = isHot ? rgba(ph === "pick" ? RGB.redo : S.beat >= 4 ? RGB.right : CORAL, 0.95) : rgba(CYAN, 0.2 + 0.5 * near); x.lineWidth = isHot ? 1.6 : 1; x.strokeRect(bx + 0.5, top + 0.5, Math.max(1, bw - 1), bot - top - 1);
      if (isHot && opened && S.open[i] > 0.5) {
        var count = Math.min(128, d.weights || d.size || 0), show = ph === "edit" ? Math.round(count * clamp(e / 900, 0, 1)) : count, sc = ph === "edit" && S.beat >= 4 ? RGB.right : CORAL, k;
        for (k = 0; k < show; k++) { var px = bx + 3 + frac(Math.sin((k + 1) * 12.9898) * 43758.5453) * Math.max(1, bw - 7), py = top + 3 + frac(Math.sin((k + 1) * 78.233) * 12345.678) * (bot - top - 7), tw = S.still ? 1 : 0.6 + 0.4 * Math.sin(nowMs / 170 + k); x.fillStyle = rgba(sc, 0.25 * tw); x.fillRect(px - 2, py - 2, 6.5, 6.5); x.fillStyle = rgba(k % 3 ? sc : WHITE, tw); x.fillRect(px, py, 2.5, 2.5); }
      }
    }
    if (sx >= 0 && u <= 1) { var g = x.createLinearGradient(sx - 46, 0, sx + 3, 0), sc2 = sx > turn ? c2 : c1; g.addColorStop(0, rgba(sc2, 0)); g.addColorStop(1, rgba(sc2, 0.9)); x.fillStyle = g; x.fillRect(sx - 46, top - 4, 49, 2); x.fillRect(sx - 46, bot + 2, 49, 2); x.fillStyle = rgba(WHITE, 0.95); x.fillRect(sx - 1, top - 6, 2, bot - top + 12); }

    // words: what goes in on the left, what comes out on the right
    x.textBaseline = "middle"; x.textAlign = "left"; x.font = "600 10px " + F; x.fillStyle = "rgba(160,176,214,0.9)"; x.fillText("QUESTION IN", padL, 13);
    var out = "", oc = WHITE, landed = u < 0 || u >= 1;
    if (ph === "right" || ph === "passed" || (ph === "edit" && S.beat >= 2)) { out = landed || ph !== "right" ? d.right : ""; oc = RGB.right; }
    else if (ph === "wrong") { out = landed ? d.wrong : ""; oc = RGB.wrong; }
    else if (ph === "pick" || ph === "size" || ph === "adjust" || ph === "edit") { out = d.wrong; oc = ph === "adjust" ? RGB.redo : RGB.wrong; }
    x.textAlign = "right"; var lab = "ANSWER OUT", room = w - padR - padL - 84;
    if (out) { x.font = "600 13px " + F; while (out.length > 4 && x.measureText(out).width > room - 78) out = out.slice(0, -2).trim() + "…"; var ow = x.measureText(out).width; x.fillStyle = rgba(oc, 1); x.fillText(out, w - padR, 13); x.font = "600 10px " + F; x.fillStyle = "rgba(160,176,214,0.9)"; if (w - padR - ow - 10 - 70 > padL + 84) x.fillText(lab, w - padR - ow - 10, 13); }
    else { x.font = "600 10px " + F; x.fillStyle = "rgba(160,176,214,0.9)"; x.fillText(lab, w - padR, 13); }

    // under the blocks: which block, how many weights
    x.font = "600 11px " + F; x.textAlign = "center";
    if (hot >= 0 && hot < n) { var t1 = "block " + hot + (opened && (d.weights || d.size) ? " · " + (d.weights || d.size).toLocaleString("en-US") + ((d.weights || d.size) === 1 ? " weight" : " weights") : ""), half = x.measureText(t1).width / 2; x.fillStyle = rgba(ph === "pick" ? RGB.redo : S.beat >= 4 ? RGB.right : CORAL, 1); x.fillText(t1, clamp(hotX, padL + half, w - padR - half), bot + 13); }
    else { x.fillStyle = "rgba(127,141,179,0.9)"; x.textAlign = "left"; x.fillText("block 0", padL, bot + 13); x.textAlign = "right"; x.fillText("block " + (n - 1), w - padR, bot + 13); }

    // earlier answers, asked again after a change
    var old = d.old, showOld = old && old[1] > 0 && (ph === "check" || (ph === "edit" && S.beat >= 3));
    if (showOld) {
      var txt = old[0] === old[1] ? "all " + old[1].toLocaleString("en-US") + " earlier answers still right" : old[0].toLocaleString("en-US") + " of " + old[1].toLocaleString("en-US") + " still right, " + (old[1] - old[0]) + " moved";
      x.font = "600 11px " + F; if (x.measureText(txt).width > w * 0.62) txt = old[0].toLocaleString("en-US") + " of " + old[1].toLocaleString("en-US") + " still right";
      var tw2 = x.measureText(txt).width, ticks = Math.min(old[1], Math.max(8, Math.floor((w - padL - padR - tw2 - 14) / 4))), prog = ph === "check" ? (S.still ? 1 : (e % 1500) / 1100) : S.beat >= 4 ? 1 : clamp((e - 2600) / 1000, 0, 1), moved = Math.min(ticks, Math.ceil((old[1] - old[0]) * ticks / old[1]));
      for (i = 0; i < ticks; i++) { var on = i < prog * ticks; x.fillStyle = !on ? "rgba(127,141,179,0.35)" : i >= ticks - moved ? rgba(RGB.redo, 1) : rgba(RGB.right, 0.95); x.fillRect(padL + i * 4, h - 14, 2.4, 8); }
      if (prog >= 1 || ph === "check") { x.textAlign = "right"; x.fillStyle = rgba(old[0] === old[1] ? RGB.right : RGB.redo, 1); x.fillText(txt, w - padR, h - 10); }
    }
  };

  root.Watch = { Lesson: Lesson, MapView: MapView, Scope: Scope, RGB: RGB, GOOD: GOOD };
})(typeof window !== "undefined" ? window : globalThis);
