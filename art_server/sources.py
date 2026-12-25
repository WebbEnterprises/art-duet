"""Files to training data. The owner uploads their own material (CSV, spreadsheets, notes, documents, typed business details);
a team of API agents turns it into ART chapters the way a careful knowledge team works:

  proposer      reads one chunk and proposes concepts, each statement with an exact quote from the chunk
  (server)      checks every quote really is in the chunk and screens out private numbers; unbacked statements are dropped
  accuracy      a different agent checks each statement against the chunk itself
  improvement   a different agent again (when there are three or more) judges it as teaching material and offers rewrites
  decider       when several proposers saw the same concept, picks or merges the passed versions; may keep none
  owner         approves, edits or rejects each concept on the page; only approved concepts become chapter files

Several agents can be set up at once (OpenAI, Anthropic, xAI, or any OpenAI-compatible endpoint). Every agent proposes from every
chunk, so the owner gets different perspectives, and no agent reviews its own proposal when another one is available.

Everything for a set lives in ART_DATA_DIR/sources/<id>/: meta.json, files/, chunks.json, work.json (cached calls, so a stopped
build resumes where it left off), concepts.json, state.json, log.txt, usage.json, agents.enc (keys, encrypted with ART_SECRET).
Keys never go into logs, state, the page or results."""
import base64, csv, hashlib, html, io, json, os, re, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from . import runs as RU, roles as R, data as D

PROVIDERS = {
    "anthropic": dict(label="Anthropic (Claude)", api="anthropic", base_url=None, model="claude-opus-5-5", env="ANTHROPIC_API_KEY"),
    "openai": dict(label="OpenAI", api="openai", base_url="https://api.openai.com/v1", model="gpt-4.1-mini", env="OPENAI_API_KEY"),
    "xai": dict(label="xAI (Grok)", api="openai", base_url="https://api.x.ai/v1", model="grok-4-fast", env="XAI_API_KEY"),
    "custom": dict(label="Other OpenAI-compatible", api="openai", base_url="", model="", env=None),
}
LEVELS = ("second grade", "fifth grade", "plain adult")
DEFAULTS = dict(level="second grade", per_chunk=6, chapter_size=16, chunk_chars=5000, decider="")
EXT = (".csv", ".tsv", ".xlsx", ".txt", ".md", ".markdown", ".json", ".pdf", ".docx", ".html", ".htm")
MAX_FILE = 25 * 1024 * 1024; MAX_FILES = 40; MAX_CHARS = 2_000_000
NAME = re.compile(r"^[A-Za-z0-9 ._()-]{1,100}$")
NOTES = "Business details typed by the owner.txt"
PROMPTS = R.PROMPTS
_jobs = {}; _lock = threading.Lock(); _slock = threading.Lock()


def root(*p): return RU.root("sources", *p)
def sdir(sid, *p):
    if not re.match(r"^[a-z0-9-]{6,40}$", sid or ""): raise KeyError(sid)
    return root(sid, *p)
def now(): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
def rj(p, d=None): return RU.read_json(p, d)
_wlock = threading.Lock()
def wj(p, o):
    """Atomic write that is safe when several build threads save state at once."""
    with _wlock:
        tmp = f"{p}.{uuid.uuid4().hex[:6]}.tmp"
        with open(tmp, "w") as f: json.dump(o, f, indent=1)
        os.replace(tmp, p)


# ---------- keys ----------
def _fernet():
    from cryptography.fernet import Fernet
    sec = os.environ.get("ART_SECRET", "")
    if not sec: raise RuntimeError("ART_SECRET is not set on the server, so typed keys can't be stored. Set it, or set the providers' keys in the server's environment.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(("art-source-keys:" + sec).encode()).digest()))


def _keys(sid):
    p = sdir(sid, "agents.enc")
    if not os.path.exists(p): return {}
    try: return json.loads(_fernet().decrypt(open(p, "rb").read()))
    except Exception: return {}


def _save_keys(sid, k):
    p = sdir(sid, "agents.enc")
    if not k:
        if os.path.exists(p): os.remove(p)
        return
    open(p, "wb").write(_fernet().encrypt(json.dumps(k).encode()))


# ---------- sets ----------
def create(name, level=None, notes="", settings=None):
    sid = time.strftime("%Y%m%d-%H%M%S").lower() + "-" + uuid.uuid4().hex[:4]
    os.makedirs(sdir(sid, "files"))
    s = {**DEFAULTS, **{k: v for k, v in (settings or {}).items() if k in DEFAULTS}}
    if level in LEVELS: s["level"] = level
    wj(sdir(sid, "meta.json"), dict(id=sid, name=(name or "").strip()[:80] or "My material", created=now(), settings=s, agents=[]))
    if notes and notes.strip(): open(sdir(sid, "files", NOTES), "w", encoding="utf-8").write(notes.strip()[:200000])
    _state(sid, state="new", phase="add files, then press Build")
    return sid


def meta(sid):
    m = rj(sdir(sid, "meta.json"))
    if not m: raise KeyError(sid)
    return m


def _state(sid, **kw):
    with _slock:
        p = sdir(sid, "state.json"); s = rj(p, {}) or {}; s.update(kw); s["updated"] = now(); wj(p, s); return s


def log(sid, msg):
    with open(sdir(sid, "log.txt"), "a", encoding="utf-8") as f: f.write(time.strftime("%H:%M:%S ") + msg + "\n")


def list_sets():
    if not os.path.isdir(root()): return []
    out = []
    for sid in sorted(os.listdir(root()), reverse=True):
        try:
            m = meta(sid); c = rj(sdir(sid, "concepts.json"), []) or []
            out.append(dict(id=sid, name=m["name"], created=m["created"], files=len(files(sid)), state=rj(sdir(sid, "state.json"), {}),
                            concepts=len(c), approved=sum(1 for x in c if x["status"] == "approved")))
        except Exception: continue
    return out


def files(sid):
    d = sdir(sid, "files")
    return [dict(name=n, kb=round(os.path.getsize(os.path.join(d, n)) / 1024, 1)) for n in sorted(os.listdir(d))] if os.path.isdir(d) else []


def add_file(sid, name, blob):
    name = os.path.basename(name or "").strip()
    if not NAME.match(name) or not name.lower().endswith(EXT): return "Use CSV, Excel (.xlsx), text, markdown, JSON, PDF, Word (.docx) or HTML files."
    if len(blob) > MAX_FILE: return "That file is over 25 MB."
    if len(files(sid)) >= MAX_FILES: return f"A set holds at most {MAX_FILES} files."
    open(sdir(sid, "files", name), "wb").write(blob); _invalidate(sid); return None


def remove_file(sid, name):
    p = sdir(sid, "files", os.path.basename(name))
    if os.path.exists(p): os.remove(p); _invalidate(sid)


def set_notes(sid, text):
    p = sdir(sid, "files", NOTES)
    if text and text.strip(): open(p, "w", encoding="utf-8").write(text.strip()[:200000])
    elif os.path.exists(p): os.remove(p)
    _invalidate(sid)


def _invalidate(sid):
    p = sdir(sid, "chunks.json")
    if os.path.exists(p): os.remove(p)


def update(sid, name=None, settings=None, agents=None):
    """agents: [{id?, name, provider, model, base_url, api_key?}]; a blank api_key keeps the stored one."""
    m = meta(sid)
    if name is not None and name.strip(): m["name"] = name.strip()[:80]
    if settings:
        for k, v in settings.items():
            if k not in DEFAULTS: continue
            if k == "level" and v not in LEVELS: continue
            if isinstance(DEFAULTS[k], int):
                try: v = int(v)
                except (TypeError, ValueError): continue
                v = max(1, min(v, {"per_chunk": 15, "chapter_size": 40, "chunk_chars": 20000}[k]))
            m["settings"][k] = v
        if "chunk_chars" in settings: _invalidate(sid)
    if agents is not None:
        old = _keys(sid); keys = {}; out = []
        for a in agents[:8]:
            prov = a.get("provider") if a.get("provider") in PROVIDERS else "anthropic"
            aid = a.get("id") if re.match(r"^a[0-9a-f]{8}$", str(a.get("id", ""))) else "a" + uuid.uuid4().hex[:8]
            P = PROVIDERS[prov]
            row = dict(id=aid, name=(a.get("name") or P["label"]).strip()[:40], provider=prov, model=(a.get("model") or P["model"]).strip()[:80],
                       base_url=((a.get("base_url") or P["base_url"] or "").strip()[:200] if prov == "custom" else P["base_url"]))
            k = (a.get("api_key") or "").strip()
            if k: keys[aid] = k
            elif aid in old: keys[aid] = old[aid]
            out.append(row)
        _save_keys(sid, keys); m["agents"] = out
        if m["settings"].get("decider") not in [a["id"] for a in out]: m["settings"]["decider"] = out[0]["id"] if out else ""
    wj(sdir(sid, "meta.json"), m)
    return public(sid)


def _agent_key(sid, a, keys):
    k = keys.get(a["id"])
    env = PROVIDERS[a["provider"]]["env"]
    return k or (os.environ.get(env) if env else None), ("typed" if k else "server" if env and os.environ.get(env) else None)


def team(sid):
    """The agents for a set and who does which job. A set with its own agents (made before the Agent assignment page)
    keeps them; otherwise the agents come from the Agent assignment page and its saved keys."""
    m = meta(sid)
    if m["agents"]:
        keys = _keys(sid); rows = []
        for a in m["agents"]:
            k, src = _agent_key(sid, a, keys); rows.append((a, k, src))
        return dict(own=True, rows=rows, proposers=[a["id"] for a in m["agents"]], accuracy="auto", improvement="auto",
                    decider=m["settings"].get("decider") or m["agents"][0]["id"])
    from . import vault as V
    A = V.assignment(); rows = []
    for x in A["agents"]:
        P = V.AIS[x["ai"]]; k = V.get(x["ai"])
        rows.append((dict(id=x["id"], name=x["name"], provider="anthropic" if x["ai"] == "claude" else x["ai"], model=x["model"],
                          base_url=P["base_url"] if P["api"] == "openai" else None),
                     k, ("saved" if V.saved(x["ai"]) else "server") if k else None))
    f = A["files"]
    return dict(own=False, rows=rows, proposers=f["proposers"], accuracy=f["accuracy"], improvement=f["improvement"], decider=f["decider"])


def public_agents(sid):
    t = team(sid); out = []
    for a, k, src in t["rows"]:
        out.append({**a, "key_set": bool(k), "key_from": src, "decider": a["id"] == t["decider"], "proposer": a["id"] in t["proposers"],
                    "from_page": not t["own"]})
    return out


def public(sid):
    m = meta(sid)
    c = rj(sdir(sid, "concepts.json"), []) or []
    ch = rj(sdir(sid, "chunks.json"))
    st = rj(sdir(sid, "state.json"), {}) or {}
    if st.get("state") == "working" and sid not in _jobs: st = _state(sid, state="stopped", phase="stopped when the server restarted; press Build to carry on")
    lg = open(sdir(sid, "log.txt"), encoding="utf-8").read()[-12000:] if os.path.exists(sdir(sid, "log.txt")) else ""
    return dict(id=sid, name=m["name"], created=m["created"], settings=m["settings"], agents=public_agents(sid), team=(lambda t: dict(own=t["own"], accuracy=t["accuracy"], improvement=t["improvement"]))(team(sid)), files=files(sid),
                notes=open(sdir(sid, "files", NOTES), encoding="utf-8").read() if os.path.exists(sdir(sid, "files", NOTES)) else "",
                chunks=len(ch) if ch else None, state=st, usage=rj(sdir(sid, "usage.json"), {}) or {}, concepts=c, log=lg,
                built=m.get("built", []))


def delete(sid):
    import shutil
    stop(sid); shutil.rmtree(sdir(sid), ignore_errors=True)


# ---------- reading files ----------
def _rows_text(rows, label):
    rows = [[str(c).strip() if c is not None else "" for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows: return ""
    head = rows[0]; body = rows[1:] if len(rows) > 1 and all(head) else rows
    if body is rows: head = [f"column {i + 1}" for i in range(max(len(r) for r in rows))]
    out = []
    for i, r in enumerate(body, 1):
        cells = [f"{head[j] if j < len(head) else 'column ' + str(j + 1)}: {v}" for j, v in enumerate(r) if v]
        if cells: out.append(f"{label} row {i}: " + "; ".join(cells))
    return "\n".join(out)


def read_file(path):
    n = path.lower()
    if n.endswith((".csv", ".tsv")):
        raw = open(path, "rb").read().decode("utf-8-sig", errors="replace")
        return _rows_text(list(csv.reader(io.StringIO(raw), delimiter="\t" if n.endswith(".tsv") else ",")), os.path.basename(path) + ",")
    if n.endswith(".xlsx"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True); parts = []
        for ws in wb.worksheets:
            t = _rows_text(ws.iter_rows(values_only=True), f"Sheet {ws.title},")
            if t: parts.append(t)
        return "\n\n".join(parts)
    if n.endswith(".pdf"):
        import pypdf
        rd = pypdf.PdfReader(path)
        return "\n\n".join(f"[page {i + 1}]\n" + (p.extract_text() or "") for i, p in enumerate(rd.pages[:400]))
    if n.endswith(".docx"):
        import docx
        d = docx.Document(path); parts = [p.text for p in d.paragraphs if p.text.strip()]
        for t in d.tables: parts.append(_rows_text([[c.text for c in row.cells] for row in t.rows], "Table"))
        return "\n".join(parts)
    raw = open(path, "rb").read().decode("utf-8", errors="replace")
    if n.endswith((".html", ".htm")):
        raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
        raw = html.unescape(re.sub(r"(?s)<br\s*/?>|</p>|</li>|</h\d>|</tr>", "\n", raw)); raw = re.sub(r"<[^>]+>", " ", raw)
    if n.endswith(".json"):
        try: raw = json.dumps(json.loads(raw), indent=1, ensure_ascii=False)
        except ValueError: pass
    return re.sub(r"[ \t]+", " ", raw)


def chunk_all(sid):
    """Split every file into chunks of about chunk_chars, on line boundaries. Cached until files or chunk size change."""
    p = sdir(sid, "chunks.json"); ch = rj(p)
    if ch: return ch
    size = meta(sid)["settings"]["chunk_chars"]; out = []; total = 0
    names = sorted(x["name"] for x in files(sid))
    if NOTES in names: names.remove(NOTES); names.insert(0, NOTES)
    for name in names:
        try: text = read_file(sdir(sid, "files", name))
        except Exception as e:
            log(sid, f"Couldn't read {name}: {type(e).__name__}"); continue
        text = text.strip()
        if not text: log(sid, f"{name} has no text the server can read (a scanned PDF needs text first)."); continue
        total += len(text)
        if total > MAX_CHARS: log(sid, f"Stopped reading at {name}: the set is over {MAX_CHARS:,} characters."); break
        buf = []; n = 0; part = 1
        for line in text.split("\n"):
            while len(line) > size: buf.append(line[:size]); line = line[size:]; n = size
            if n + len(line) > size and buf:
                out.append(dict(id=f"c{len(out) + 1}", file=name, part=part, text="\n".join(buf).strip())); buf = []; n = 0; part += 1
            buf.append(line); n += len(line) + 1
        if "".join(buf).strip(): out.append(dict(id=f"c{len(out) + 1}", file=name, part=part, text="\n".join(buf).strip()))
    wj(p, out); return out


# ---------- checks the server enforces ----------
def _norm(s): return re.sub(r"\s+", " ", re.sub(r"[‘’`´]", "'", re.sub(r"[“”]", '"', str(s)))).strip().lower()
CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b"); SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
SECRETISH = re.compile(r"(?i)\b(password|passcode|pin code|api key|secret key|routing number|account number)\b")


def quote_in(chunk_text, quote):
    q = _norm(quote).strip(" .\"'")
    return len(q) >= 8 and q in _norm(chunk_text)


def screen(stmt):
    if CARD.search(stmt) or SSN.search(stmt): return "looks like a card, account or ID number"
    if SECRETISH.search(stmt): return "mentions a password or account detail"
    return None


# ---------- agents ----------
S = R.S_obj; s_ = R.S_str; ss = R.S_strs
PROPOSE = S(dict(concepts={"type": "array", "items": S(dict(term=s_, forms=ss, rivals=ss, meaning=s_, statements=ss, evidence=ss, why=s_))}))
ACCURACY = S(dict(passed={"type": "boolean"}, term_ok={"type": "boolean"}, statements={"type": "array", "items": S(dict(
    n={"type": "integer"}, ok={"type": "boolean"}, reason=s_))}, note=s_))
IMPROVE = S(dict(passed={"type": "boolean"}, statements={"type": "array", "items": S(dict(n={"type": "integer"}, ok={"type": "boolean"},
    rewrite=s_, reason=s_))}, meaning_rewrite=s_, note=s_))
DECIDE = S(dict(keep={"type": "boolean"}, term=s_, forms=ss, rivals=ss, meaning=s_, statements={"type": "array", "items": S(dict(
    text=s_, from_candidate=s_, from_statement={"type": "integer"}))}, reason=s_))
FILES = dict(propose="source_proposer.md", accuracy="source_accuracy.md", improvement="source_improvement.md", decide="source_decider.md")


class Agent(R.Role):
    def __init__(self, a, key, job, usage, logf):
        P = PROVIDERS[a["provider"]]
        self.role = f"{a['name']} ({job})"; self.usage = usage; self.log = logf; self._client = None
        self.cfg = dict(role=self.role, provider=P["api"], model=a["model"], key=key, base_url=a.get("base_url") or P["base_url"] or "",
                        effort="medium", price=R.KNOWN_PRICES.get(a["model"]))
        self.system = open(os.path.join(PROMPTS, "sources_common.md")).read() + "\n\n" + open(os.path.join(PROMPTS, FILES[job])).read()


def _pass(d): return bool(d.get("passed", d.get("pass")))


class Build:
    def __init__(self, sid):
        self.sid = sid; self.m = meta(sid); self.s = self.m["settings"]; t = team(sid)
        self.agents = [(a, k) for a, k, _ in t["rows"] if k or (a["provider"] == "custom" and a.get("base_url"))]
        ids = [a["id"] for a, _ in self.agents]
        self.proposers = [i for i, x in enumerate(ids) if x in t["proposers"]] or list(range(len(ids)))
        self.fixed = {j: (ids.index(t[j]) if t[j] in ids else None) for j in ("accuracy", "improvement")}
        self.decider_id = t["decider"]
        self.usage = R.Usage(sdir(sid, "usage.json")); self.work = rj(sdir(sid, "work.json"), {}) or {}; self.wlock = threading.Lock()
        self.stop = threading.Event()

    def agent(self, a, job):
        return Agent(a[0], a[1], job, self.usage, lambda m: log(self.sid, m))

    def cached(self, key, fn):
        with self.wlock:
            if key in self.work: return self.work[key]
        if self.stop.is_set(): raise InterruptedError
        v = fn()
        with self.wlock:
            self.work[key] = v; wj(sdir(self.sid, "work.json"), self.work)
        return v

    def others(self, i):
        """Reviewers for a proposal by agent i: accuracy and improvement go to other agents whenever there are enough."""
        n = len(self.agents)
        if n == 1: return 0, 0
        acc = self.fixed["accuracy"] if self.fixed["accuracy"] not in (None, i) else (i + 1) % n     # never its own writer
        imp = self.fixed["improvement"] if self.fixed["improvement"] not in (None, i) else \
            next((j for j in ((i + 2) % n, (i + 1) % n) if j != i and (j != acc or n < 3)), acc)
        return acc, imp

    def run(self):
        sid = self.sid
        if not self.agents: raise RuntimeError("Add a key on the Keys page first, so the agents can read your files.")
        _state(sid, state="working", phase="reading files", progress=0)
        chunks = chunk_all(sid)
        if not chunks: raise RuntimeError("None of the files had text the server could read.")
        names = ", ".join(f"{a['name']} ({a['model']})" for a, _ in (self.agents[i] for i in self.proposers))
        log(sid, f"Build started: {len(chunks)} chunks from {len(files(sid))} files; proposing: {names}.")
        lvl = self.s["level"]; per = self.s["per_chunk"]; notes = ""
        np = sdir(sid, "files", NOTES)
        if os.path.exists(np): notes = open(np, encoding="utf-8").read()[:6000]
        ex = ThreadPoolExecutor(max_workers=4)

        # 1. propose: every agent reads every chunk
        jobs = [(c, i) for c in chunks for i in self.proposers]
        done = [0]

        def prop(c, i):
            a = self.agents[i]
            task = dict(reading_level=lvl, most_concepts=per, file=c["file"], chunk_id=c["id"], part=c["part"], chunk=c["text"],
                        business_details_typed_by_owner=notes if c["file"] != NOTES else "")
            r = self.cached(f"p|{c['id']}|{a[0]['id']}|{a[0]['model']}|{lvl}|{per}", lambda: self.agent(a, "propose").call(task, PROPOSE, max_tokens=12000))
            done[0] += 1; _state(sid, phase=f"proposing: {done[0]} of {len(jobs)} chunk readings", progress=round(40 * done[0] / len(jobs)))
            return c, i, r
        cands = []
        for c, i, r in ex.map(lambda x: prop(*x), jobs):
            for k, x in enumerate((r or {}).get("concepts", [])[:per]):
                ev = list(x.get("evidence") or []); stm = []
                for j, t in enumerate(x.get("statements") or []):
                    q = ev[j] if j < len(ev) else ""
                    why = None if quote_in(c["text"], q) else "its quote isn't in the source"
                    why = why or screen(t)
                    stm.append(dict(text=str(t).strip(), quote=q, dropped=why))
                cands.append(dict(id=f"{c['id']}-{self.agents[i][0]['id']}-{k + 1}", chunk=c["id"], file=c["file"], by=i,
                                  term=str(x.get("term", "")).strip(), forms=x.get("forms") or [], rivals=x.get("rivals") or [],
                                  meaning=str(x.get("meaning", "")).strip(), why=x.get("why", ""), statements=stm))
        dropped = sum(1 for c in cands for s in c["statements"] if s["dropped"])
        shown = set()
        for c in cands:
            for s_ in c["statements"]:
                if s_["dropped"] and len(shown) < 8 and s_["text"] not in shown:
                    shown.add(s_["text"]); log(sid, f"Dropped \"{'a statement with a private number' if screen(s_['text']) else s_['text'][:90]}\" ({c['file']}): {s_['dropped']}.")
        cands = [c for c in cands if c["term"] and sum(1 for s in c["statements"] if not s["dropped"]) >= 2]
        log(sid, f"Proposed {len(cands)} concepts with at least two backed statements; {dropped} statements dropped by the server's quote and privacy checks.")

        # 2. review: accuracy and improvement, by other agents where possible
        chunk_of = {c["id"]: c for c in chunks}; done[0] = 0

        def rev(c):
            ai, ii = self.others(c["by"])
            keep = [s for s in c["statements"] if not s["dropped"]]
            brief = dict(term=c["term"], forms=c["forms"], rivals=c["rivals"], meaning=c["meaning"],
                         statements=[dict(n=j + 1, text=s["text"], quote=s["quote"]) for j, s in enumerate(keep)])
            acc = self.cached(f"a|{c['id']}|{self.agents[ai][0]['id']}", lambda: self.agent(self.agents[ai], "accuracy").call(
                dict(concept=brief, source_chunk=chunk_of[c["chunk"]]["text"], file=c["file"]), ACCURACY, max_tokens=6000))
            imp = self.cached(f"i|{c['id']}|{self.agents[ii][0]['id']}|{lvl}", lambda: self.agent(self.agents[ii], "improvement").call(
                dict(concept=brief, reading_level=lvl), IMPROVE, max_tokens=6000))
            done[0] += 1; _state(sid, phase=f"reviewing: {done[0]} of {len(cands)} concepts", progress=40 + round(40 * done[0] / max(1, len(cands))))
            av = {v.get("n"): v for v in acc.get("statements", [])}; iv = {v.get("n"): v for v in imp.get("statements", [])}
            for j, s in enumerate(keep, 1):
                a_ = av.get(j, {}); i_ = iv.get(j, {})
                s["accuracy"] = dict(ok=bool(a_.get("ok")), reason=a_.get("reason", ""), by=self.agents[ai][0]["name"])
                s["improvement"] = dict(ok=bool(i_.get("ok", True)), rewrite=(i_.get("rewrite") or "").strip(), reason=i_.get("reason", ""), by=self.agents[ii][0]["name"])
            c["review"] = dict(accuracy=_pass(acc) and acc.get("term_ok", True), improvement=_pass(imp), accuracy_note=acc.get("note", ""),
                               improvement_note=imp.get("note", ""), meaning_rewrite=(imp.get("meaning_rewrite") or "").strip(),
                               accuracy_by=self.agents[ai][0]["name"], improvement_by=self.agents[ii][0]["name"])
            return c
        cands = list(ex.map(rev, cands))
        passed = [c for c in cands if c["review"]["accuracy"] and sum(1 for s in c["statements"] if s.get("accuracy", {}).get("ok")) >= 2]
        log(sid, f"Reviews done: {len(passed)} of {len(cands)} concepts passed the accuracy check.")

        # 3. group versions of the same concept and decide
        topics = []
        for c in passed:
            keys_ = {D.slug(c["term"])} | {D.slug(f) for f in c["forms"] if f}
            t = next((t for t in topics if t["keys"] & keys_), None)
            if t: t["cands"].append(c); t["keys"] |= keys_
            else: topics.append(dict(keys=keys_, cands=[c]))
        dec = next((x for x in self.agents if x[0]["id"] == self.decider_id), self.agents[self.proposers[0]]); done[0] = 0
        old = {c["id"]: c for c in rj(sdir(sid, "concepts.json"), []) or []}

        def decide(t):
            cs = t["cands"]
            if len(cs) == 1:
                c = cs[0]; stm = [dict(text=s["improvement"]["rewrite"] or s["text"], quote=s["quote"], file=c["file"])
                                  for s in c["statements"] if s.get("accuracy", {}).get("ok")][:5]
                out = dict(term=c["term"], forms=c["forms"], rivals=c["rivals"], meaning=c["review"]["meaning_rewrite"] or c["meaning"],
                           statements=stm, reason="Only one version was proposed; passed statements kept, with the improvement rewrites.")
            else:
                brief = [dict(candidate=c["id"], proposed_by=self.agents[c["by"]][0]["name"], term=c["term"], forms=c["forms"], rivals=c["rivals"],
                              meaning=c["meaning"], meaning_rewrite=c["review"]["meaning_rewrite"],
                              statements=[dict(n=j + 1, text=s["text"], accuracy_ok=s["accuracy"]["ok"], accuracy_reason=s["accuracy"]["reason"],
                                               improvement_rewrite=s["improvement"]["rewrite"])
                                          for j, s in enumerate([s for s in c["statements"] if not s["dropped"]])]) for c in cs]
                d = self.cached(f"d|{'+'.join(sorted(c['id'] for c in cs))}|{dec[0]['id']}", lambda: self.agent(dec, "decide").call(
                    dict(reading_level=lvl, candidates=brief), DECIDE, max_tokens=6000))
                if not d.get("keep", True): return dict(dropped=True, term=cs[0]["term"], reason=d.get("reason", ""))
                by = {c["id"]: [s for s in c["statements"] if not s["dropped"]] for c in cs}; stm = []
                for x in d.get("statements") or []:
                    src = by.get(x.get("from_candidate"), []); n = x.get("from_statement") or 0
                    s = src[n - 1] if 0 < n <= len(src) else None
                    if s is None or not s.get("accuracy", {}).get("ok"): continue      # the decider may not bring in an unchecked fact
                    stm.append(dict(text=str(x.get("text") or s["text"]).strip(), quote=s["quote"], file=next(c["file"] for c in cs if c["id"] == x.get("from_candidate"))))
                out = dict(term=d.get("term") or cs[0]["term"], forms=d.get("forms") or [], rivals=d.get("rivals") or [], meaning=d.get("meaning") or cs[0]["meaning"],
                           statements=stm[:5], reason=d.get("reason", ""))
            seen_t = set(); uniq = []
            for x in out["statements"]:                                                # no repeats, even if a decider sends one
                k = re.sub(r"[^a-z0-9 ]", "", _norm(x["text"]))
                if x["text"] and k not in seen_t: seen_t.add(k); uniq.append(x)
            out["statements"] = uniq
            done[0] += 1; _state(sid, phase=f"deciding: {done[0]} of {len(topics)} concepts", progress=80 + round(18 * done[0] / max(1, len(topics))))
            cid = "k" + hashlib.sha256("|".join(sorted(c["id"] for c in cs)).encode()).hexdigest()[:10]
            prev = old.get(cid)
            if prev and prev["status"] != "proposed": return prev                         # keep the owner's earlier decision and edits
            out.update(id=cid, status="proposed", versions=len(cs), proposed_by=sorted({self.agents[c["by"]][0]["name"] for c in cs}),
                       reviewed_by=sorted({c["review"]["accuracy_by"] for c in cs} | {c["review"]["improvement_by"] for c in cs}),
                       decided_by=dec[0]["name"] if len(cs) > 1 else None, files=sorted({c["file"] for c in cs}))
            if len([s for s in out["statements"] if s["text"]]) < 2: return dict(dropped=True, term=out["term"], reason="fewer than two checked statements left")
            return out
        res = list(ex.map(decide, topics)); ex.shutdown()
        final = [x for x in res if not x.get("dropped")]
        for x in res:
            if x.get("dropped"): log(sid, f"Left out \"{x['term']}\": {x['reason'][:200]}")
        terms = {D.slug(x["term"]) for x in final}
        for x in final:   # rivals must be terms the model will also learn, or plain look-alikes; never the concept itself
            x["rivals"] = [r for r in dict.fromkeys(x["rivals"]) if D.slug(r) != D.slug(x["term"]) and D.slug(r) not in {D.slug(f) for f in x["forms"]}]
            x["forms"] = [f for f in dict.fromkeys([x["term"]] + list(x["forms"])) if f]
            x["problems"] = D.check(D.normalize(dict(title="check", concepts=[_concept(x)])))
        wj(sdir(sid, "concepts.json"), final)
        cost = sum(v.get("dollars", 0) for v in self.usage.rows.values())
        log(sid, f"Ready for your review: {len(final)} concepts from {len(topics)} topics. API cost so far about ${cost:.2f}." + (f" ({len(terms)} distinct terms)" if len(terms) != len(final) else ""))
        _state(sid, state="review", phase="ready for your review: approve, edit or reject each concept, then build the chapters", progress=100)


def _concept(x):
    return dict(id=D.slug(x["term"]), term=x["term"], forms=x.get("forms") or [x["term"]], rivals=x.get("rivals") or [],
                meaning=x.get("meaning", ""), statements=[s["text"] for s in x["statements"] if s.get("text")])


def start(sid):
    with _lock:
        if sid in _jobs: return False
        b = Build(sid)
        if not b.agents: raise RuntimeError("Add a key on the Keys page first, so the agents can read your files.")
        if not files(sid): raise RuntimeError("Add a file or type some business details first.")
        _jobs[sid] = b

    def go():
        try: b.run()
        except InterruptedError: _state(sid, state="stopped", phase="stopped; press Build to carry on where it left off"); log(sid, "Stopped.")
        except Exception as e:
            msg = str(e) if isinstance(e, (RuntimeError, R.RoleError)) else type(e).__name__
            _state(sid, state="error", phase=msg[:300]); log(sid, "Stopped with a problem: " + msg[:300])
        finally:
            with _lock: _jobs.pop(sid, None)
    threading.Thread(target=go, daemon=True).start()
    return True


def stop(sid):
    b = _jobs.get(sid)
    if b: b.stop.set(); return True
    return False


def estimate(sid):
    """Rough cost before starting: every agent reads every chunk, then about two reviews per proposed concept and a few decisions."""
    m = meta(sid); n = len(chunk_all(sid)); t = team(sid)
    ag = [a for a, k, _ in t["rows"] if k and a["id"] in t["proposers"]] or [a for a, k, _ in t["rows"] if k]
    per = m["settings"]["per_chunk"]; a = max(1, len(ag))
    props = n * a; reviews = props * per * 2 // 2; decides = n * per // 2
    calls = props + reviews + decides
    dollars = 0.0; known = bool(ag)
    for x in ag:
        p = R.KNOWN_PRICES.get(x["model"])
        if not p: known = False; continue
        dollars += (calls / a) * (3500 * p[0] + 1500 * p[1]) / 1e6
    return dict(chunks=n, agents=len(ag), calls=calls, dollars=round(dollars, 2) if known else None,
                note="A rough upper guess at about 3,500 tokens in and 1,500 out per call. Prices are filled in for Claude models only.")


# ---------- owner review and chapters ----------
def set_concept(sid, cid, body):
    p = sdir(sid, "concepts.json"); cs = rj(p, []) or []
    for x in cs:
        if x["id"] != cid: continue
        if body.get("status") in ("approved", "rejected", "proposed"): x["status"] = body["status"]
        for k in ("term", "meaning"):
            if isinstance(body.get(k), str) and body[k].strip(): x[k] = body[k].strip()[:200]
        for k in ("forms", "rivals"):
            if isinstance(body.get(k), list): x[k] = [str(v).strip()[:80] for v in body[k] if str(v).strip()][:12]
        if isinstance(body.get("statements"), list):
            old = {s["text"]: s for s in x["statements"]}
            x["statements"] = [old.get(t) or dict(text=str(t).strip()[:400], quote="", file="", edited_by_owner=True)
                               for t in body["statements"] if str(t).strip()][:8]
        x["problems"] = D.check(D.normalize(dict(title="check", concepts=[_concept(x)])))
        wj(p, cs); return x
    raise KeyError(cid)


def set_all(sid, status, only_from="proposed"):
    p = sdir(sid, "concepts.json"); cs = rj(p, []) or []; n = 0
    for x in cs:
        if x["status"] == only_from and (status != "approved" or not D.blocking(x.get("problems", []))): x["status"] = status; n += 1
    wj(p, cs); return n


def build_chapters(sid):
    m = meta(sid); cs = [x for x in rj(sdir(sid, "concepts.json"), []) or [] if x["status"] == "approved"]
    if not cs: raise RuntimeError("Approve at least one concept first.")
    size = m["settings"]["chapter_size"]; base = D.slug(m["name"])[:30] or "material"
    order = {c["name"]: i for i, c in enumerate(files(sid))}
    cs.sort(key=lambda x: min([order.get(f, 99) for f in x.get("files", [])] or [99]))
    groups = [cs[i:i + size] for i in range(0, len(cs), size)]; names = []; RU.ensure()
    for gi, g in enumerate(groups, 1):
        concepts = []; seen = set()
        for x in g:
            c = _concept(x)
            while c["id"] in seen: c["id"] += "-2"
            seen.add(c["id"]); concepts.append(c)
        ch = D.normalize(dict(title=m["name"] + (f" {gi}" if len(groups) > 1 else ""), level=m["settings"]["level"], concepts=concepts))
        n = f"{base}-{gi:02d}.json"; RU.write_json(os.path.join(RU.data_dir(), n), ch); names.append(dict(name=n, concepts=len(concepts), problems=D.blocking(D.check(ch))[:6]))
    m["built"] = [dict(at=now(), files=[x["name"] for x in names])] + m.get("built", [])[:9]
    wj(sdir(sid, "meta.json"), m); log(sid, "Chapter files written to Training data: " + ", ".join(x["name"] for x in names))
    return names
