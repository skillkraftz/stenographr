"""A fake dashbeam for the phone tests: POST /api/memo appends the request body (one JSON per line) to $1 and answers
{"ok": true} (task tag: plus task_id). Needs Host 127.0.0.1/localhost like the real one. Prints its port on the first line."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

log = sys.argv[1]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        ok = self.path == "/api/memo" and self.headers.get("Content-Type", "").startswith("application/json") \
            and self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")
        if not ok:
            self.send_response(400); self.end_headers(); return
        with open(log, "a") as f:
            f.write(body.decode() + "\n")
        ans = {"ok": True}
        if json.loads(body).get("tag") == "task":
            ans["task_id"] = 7
        out = json.dumps(ans).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)


s = HTTPServer(("127.0.0.1", 0), H)
print(s.server_address[1], flush=True)
s.serve_forever()
