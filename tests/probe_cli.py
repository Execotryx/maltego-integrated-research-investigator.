"""Opt-in real Codex protocol check against a scripted loopback endpoint.

Run from the checkout with python -m tests.probe_cli /path/to/cognitive-research-skills.
Use a trusted checkout. Installs the plugin only in a temporary Codex profile.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from unittest.mock import patch

from maltego_research import codex, demo
from maltego_research.model import digest, schema
from maltego_research.output import table
from maltego_research.store import database


def run(checkout):
    binary = codex.executable()
    instructions = (checkout / ".agents/skills/research-investigator/SKILL.md").read_text(
        encoding="utf-8").split("---", 2)[-1].strip()
    method = (checkout / ".agents/skills/strong-inference/SKILL.md").read_text(
        encoding="utf-8").split("---", 2)[-1].strip()
    calls = []

    class Scripted(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            if self.path != "/v1/responses":
                self.send_error(404)
                return
            calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()

            def event(name, **values):
                data = json.dumps({"type": name, **values})
                self.wfile.write(f"event: {name}\ndata: {data}\n\n".encode())

            reply = json.dumps(demo.sample(snap))
            msg = {"id": "msg_1", "type": "message", "status": "completed", "role": "assistant",
                   "content": [{"type": "output_text", "text": reply, "annotations": []}]}
            event("response.created", response={"id": "resp_1", "status": "in_progress", "output": []})
            event("response.output_item.added", output_index=0, item={**msg, "status": "in_progress", "content": []})
            event("response.output_text.delta", item_id="msg_1", output_index=0, content_index=0, delta=reply)
            event("response.output_item.done", output_index=0, item=msg)
            event("response.completed", response={"id": "resp_1", "status": "completed", "output": [msg]})

    with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Scripted) as srv:
        root = Path(tmp)
        home = root / ".codex"
        home.mkdir()
        (home / "config.toml").write_text(
            'model_provider="fixture"\nproject_doc_max_bytes=0\n[model_providers.fixture]\n'
            f'name="Scripted local fixture"\nbase_url="http://127.0.0.1:{srv.server_port}/v1"\n'
            'wire_api="responses"\nrequires_openai_auth=false\nrequest_max_retries=0\nstream_max_retries=0\n',
            encoding="utf-8")
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "PATHEXT", "TEMP", "TMP")
               if k in os.environ}
        env.update(HOME=tmp, USERPROFILE=tmp, CODEX_HOME=str(home), LANG="C.UTF-8")
        with patch.dict(os.environ, env, clear=True), database(root / "test.sqlite3", create=True) as db:
            for args in (["marketplace", "add", str(checkout)], ["add", "cognitive-research@research-skills"]):
                subprocess.run([binary, "plugin", *args], cwd=root, check=True, timeout=30)
            snap = db.add("PROBE", demo.QUESTION, demo.GRAPH)
            worker = threading.Thread(target=srv.serve_forever, daemon=True)
            worker.start()
            try:
                token = codex.run_case(db, "PROBE", 60, "strong-inference")
            finally:
                srv.shutdown()
                worker.join()
            assert len(calls) == 1, len(calls)
            req = calls[0]
            text = "\n".join(chunk.get("text", "") for item in req["input"]
                             for chunk in item.get("content", []) if isinstance(chunk, dict))
            assert instructions and instructions in text, "Investigator instructions missing"
            assert method and method in text, "Explicit method instructions missing"
            assert digest(snap) in text and "Caching on and batching on" in text
            assert req["text"]["format"]["schema"] == schema(snap)
            proposal = db.inspect("PROBE")["proposals"][0]
            assert proposal["state"] == "pending" and proposal["body"] == demo.sample(snap)
            db.decide("PROBE", token, True, "scripted test")
            assert b"cited by" in table(*db.approved("PROBE"))
            print("PASS: real CLI, full investigator, evidence, schema, staged mock reply and CSV.")
            print(proposal["source"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    run(parser.parse_args().checkout.resolve())
