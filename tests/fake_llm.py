"""A stand-in OpenAI-compatible endpoint for testing the API roles without keys or cost. It answers each role with simple,
valid JSON built from the task, so the whole pipeline (build -> lessons -> sealed -> review -> grade) can be exercised.
usage: python tests/fake_llm.py 8499"""
import json, sys, re
from http.server import BaseHTTPRequestHandler, HTTPServer

def strip(stmt, words):
    t = stmt
    for w in sorted(words, key=len, reverse=True): t = re.sub(r"(?i)\b" + re.escape(w) + r"s?\b", "this", t)
    return t.rstrip(".")

def answer(task, schema):
    keys = set(schema.get("properties", {}))
    if "concepts" in keys and "title" in keys:      # builder
        return dict(title=task["topic"][:40], note="test chapter", concepts=[
            dict(id="mutualism", term="mutualism", forms=["mutualism"], rivals=["parasitism"], meaning="both living things are helped",
                 statements=["Mutualism is when two living things both help each other.", "Bees and flowers show mutualism."]),
            dict(id="parasitism", term="parasitism", forms=["parasitism"], rivals=["mutualism"], meaning="one is helped and the other is hurt",
                 statements=["Parasitism is when one living thing is helped and the other is hurt.", "A tick on a dog shows parasitism."])])
    if keys == {"teach", "lessons", "practice"}:
        c = task["concept"]; w = task["wordings_per_statement"]; words = c["forms"]
        teach = [[f"{strip(s, words)}. What is this called?", f"What word names it: {strip(s, words).lower()}?", f"Name it: {strip(s, words).lower()}."][:w] for s in c["statements"]]
        lessons = [[f"Scene {i + 1} about {c['meaning']}. What is it called?", f"Picture {i + 1}: {c['meaning']}. Which word fits?", f"Story {i + 1}: {c['meaning']}. Name it."][:w] for i in range(task["scenes_per_concept"])]
        return dict(teach=teach, lessons=lessons, practice=[f"Practice {i + 1}: {c['meaning']}. What is it?" for i in range(task["practice_per_concept"])])
    if keys == {"concepts"}:                        # sealed
        n = task["sets"]; k = task["questions_per_concept_per_set"]
        return dict(concepts=[dict(id=c["id"], sets=[[f"Sealed {j + 1}.{i + 1}: when {c['meaning']}, what is that?" for i in range(k)] for j in range(n)]) for c in task["concepts"]])
    if keys == {"verdicts"}:
        return dict(verdicts=[dict(n=x["n"], credit=len(x["reply"].split()) <= 3, why="short reply that names the idea") for x in task["replies"]])
    if keys == {"ok", "summary", "issues"}:
        return dict(ok=True, summary="Fits a small model: one idea per question, second-grade words.", issues=[])
    return {}

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msg = b["messages"][-1]["content"]; task = json.loads(msg.split("Task:\n", 1)[1].split("\n\nReturn JSON", 1)[0])
        schema = b["response_format"]["json_schema"]["schema"]
        out = json.dumps(dict(choices=[dict(message=dict(content=json.dumps(answer(task, schema))))], usage=dict(prompt_tokens=len(msg) // 4, completion_tokens=200)))
        self.send_response(200); self.send_header("content-type", "application/json"); self.end_headers(); self.wfile.write(out.encode())
    def log_message(self, *a): pass

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
