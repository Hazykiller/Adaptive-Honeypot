"""Local HTTP decoy. Emit one JSON event per handled request."""
import argparse
import json
import sys
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from time import monotonic


class DecoyServer(HTTPServer):
    def __init__(self, port=8080, *, output=None, clock=monotonic):
        super().__init__(("127.0.0.1", port), Handler)
        self.output = output if output is not None else sys.stdout
        self.clock = clock
        self.recent = deque(maxlen=5)

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        return connection, address


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # The default access log includes the raw request target.

    def respond(self):
        server = self.server
        now = server.clock()
        server.recent.append(now)
        busy = len(server.recent) == 5 and now - server.recent[0] < 60
        status = 429 if busy else 404
        event = {"time": datetime.now(timezone.utc).isoformat(),
                 "method": self.command, "status": status}
        print(json.dumps(event), file=server.output, flush=True)
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_HEAD = do_POST = respond


def parse_port(value):
    try:
        port = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("port must be an integer") from None
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 0 and 65535")
    return port


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=parse_port, default=8080,
                        help="localhost port (default: 8080; use 0 for a free port)")
    args = parser.parse_args(argv)
    try:
        server = DecoyServer(args.port)
    except OSError as error:
        parser.exit(1, f"Cannot listen on 127.0.0.1:{args.port}: {error.strerror or error}. "
                       "Use --port to choose another port.\n")

    with server as server:
        print(f"Listening on http://127.0.0.1:{server.server_port}", file=sys.stderr, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
