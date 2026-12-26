"""Start only this package's optional local SDK service with an empty disposable case."""
from http.client import HTTPConnection
from importlib.util import find_spec
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest


@unittest.skipUnless(find_spec("maltego"), "optional maltego-transforms dependency")
class Discovery(unittest.TestCase):
    def test_seed_and_transform_discovery(self):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]

        def get(route):
            client = HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                client.request("GET", route, headers={"Accept": "application/json"})
                response = client.getresponse()
                self.assertEqual(response.status, 200, route)
                return json.loads(response.read())
            finally:
                client.close()

        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as logs:
            db = Path(tmp) / "empty.sqlite3"
            args = [sys.executable, "-m", "maltego_research", "--db", str(db),
                    "sdk", "SMOKE", "--question", "Compare two synthetic trials", "--port", str(port)]
            process = subprocess.Popen(args, stdout=logs, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 30
                while process.poll() is None and time.monotonic() < deadline:
                    try:
                        seed = get("/seed")
                        break
                    except ConnectionRefusedError:
                        time.sleep(.15)
                else:
                    logs.seek(0)
                    self.fail("SDK startup failed: " + logs.read().decode(errors="replace")[-2000:])
                app = seed["TransformApplications"][0]
                self.assertEqual(app["V3URL"].rstrip("/"), f"http://127.0.0.1:{port}")
                definitions = json.dumps(get("/transforms"))
                self.assertIn("Capture selection [Research]", definitions)
                self.assertIn("Show approved review [Research]", definitions)
                self.assertFalse(db.exists(), "Discovery must not create or populate a case.")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
