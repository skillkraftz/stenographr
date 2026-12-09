"""A fake dashbeam for the phone tests: POST /api/memo appends the request body (one JSON per line) to $1 and answers
{"ok": true} (task tag: plus task_id); POST /api/tasks/<id>/comment appends {"task": <id>, ...body} to $1.comments and
answers {"ok": true, "comment_id": N}. While the file $1.down exists every POST is answered 503 (and counted in $1.attempts, one
line each). While $1.weird exists the answer is `[]` (valid JSON, not an object). Every request's Idempotency-Key header
is appended to $1.keys (one line each). Needs Host 127.0.0.1/localhost like the real one. Prints its port on the first line."""
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

log = sys.argv[1]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if os.path.exists(log + ".down"):
            with open(log + ".attempts", "a") as f:
                f.write(self.path + "\n")
            self.send_response(503); self.send_header("Content-Length", "0"); self.end_headers(); return
        with open(log + ".keys", "a") as f:
            f.write((self.headers.get("Idempotency-Key") or "-") + "\n")
        if os.path.exists(log + ".weird"):
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"[]"); return
        m = re.fullmatch(r"/api/tasks/([0-9]+)/comment", self.path)
        ok = (self.path == "/api/memo" or m) and self.headers.get("Content-Type", "").startswith("application/json") \
            and self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")
        if not ok:
            self.send_response(400); self.end_headers(); return
        if m:
            with open(log + ".comments", "a") as f:
                f.write(json.dumps({"task": int(m.group(1)), **json.loads(body)}) + "\n")
            ans = {"ok": True, "comment_id": 40 + int(m.group(1))}
        else:
            with open(log, "a") as f:
                f.write(body.decode() + "\n")
            ans = {"ok": True}
        if not m and json.loads(body).get("tag") == "task":
            ans["task_id"] = 7
        out = json.dumps(ans).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)


s = HTTPServer(("127.0.0.1", 0), H)
print(s.server_address[1], flush=True)
s.serve_forever()
