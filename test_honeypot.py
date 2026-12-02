import io
import json
from contextlib import redirect_stderr
from queue import Queue
import subprocess
import sys
import threading
import unittest
from http.client import HTTPConnection
from honeypot import DecoyServer, main


class DecoyTests(unittest.TestCase):
    def test_repeated_requests_and_recovery(self):
        output = io.StringIO()
        now = [0]
        with DecoyServer(0, output=output, clock=lambda: now[0]) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                for method, expected in zip(["GET", "HEAD", "POST", "GET", "GET", "GET"],
                                            [404, 404, 404, 404, 429, 404]):
                    conn = HTTPConnection(*server.server_address, timeout=3)
                    try:
                        conn.request(method, "/test?secret=private", headers={"Cookie": "private"})
                        reply = conn.getresponse()
                        self.assertEqual(reply.status, expected)
                        self.assertEqual(reply.read(), b"")
                    finally:
                        conn.close()
                    if expected == 429:
                        now[0] = 60
            finally:
                server.shutdown()
                worker.join()
        events = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(events), 6)
        self.assertTrue(all(set(event) == {"method", "status", "time"} for event in events))
        self.assertNotIn("private", output.getvalue())


    def test_cli_uses_selected_port_and_reports_conflicts(self):
        with DecoyServer(0) as occupied:
            result = subprocess.run(
                [sys.executable, "honeypot.py", "--port", str(occupied.server_port)],
                capture_output=True, text=True, timeout=5, check=False,
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Use --port", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

        with subprocess.Popen(
            [sys.executable, "honeypot.py", "--port", "0"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        ) as process:
            try:
                startup = Queue()
                reader = threading.Thread(target=lambda: startup.put(process.stderr.readline()), daemon=True)
                reader.start()
                announcement = startup.get(timeout=5)
                self.assertRegex(announcement, r"^Listening on http://127\.0\.0\.1:[1-9]\d*\n$")
                port = int(announcement.rsplit(":", 1)[1])
                conn = HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    conn.request("GET", "/")
                    self.assertEqual(conn.getresponse().status, 404)
                finally:
                    conn.close()
            finally:
                process.terminate()
                process.communicate(timeout=5)

    def test_cli_rejects_out_of_range_port(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
            main(["--port", "65536"])
        self.assertEqual(error.exception.code, 2)
