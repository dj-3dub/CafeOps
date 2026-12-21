"""Serve the web UI and proxy /api/* to the deployed CafeOps API.

AWS Emulator serves HTTPS with a CA it generates on every start, which a browser
will not trust. Proxying through this same-origin server lets the browser talk
plain HTTP to localhost while the proxy verifies the emulator's certificate
against that CA (SSL_CERT_FILE). Against real AWS no CA is needed and the proxy
uses the system trust store.

Usage: python3 scripts/ui_server.py <api-base-url> [port]
"""

import http.server
import ssl
import sys
import urllib.error
import urllib.request
from functools import partial
from pathlib import Path

WEBUI = Path(__file__).resolve().parent.parent / "webui"
PREFIX = "/api"
# Hop-by-hop and length headers are recomputed by each side, so they are not copied.
SKIP_HEADERS = {"connection", "content-length", "host", "transfer-encoding", "keep-alive"}


class Handler(http.server.SimpleHTTPRequestHandler):
    upstream: str = ""
    tls = ssl.create_default_context()

    def _proxy(self) -> None:
        url = self.upstream + self.path[len(PREFIX) :]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in SKIP_HEADERS}
        req = urllib.request.Request(url, data=body, headers=headers, method=self.command)
        try:
            resp = urllib.request.urlopen(req, context=self.tls, timeout=30)
        except urllib.error.HTTPError as err:
            resp = err  # 4xx/5xx from the API: pass it through unchanged
        except OSError as err:
            self.send_error(502, f"upstream unreachable: {err}")
            return
        with resp:
            data = resp.read()
            self.send_response(resp.status)
            for k, v in resp.headers.items():
                if k.lower() not in SKIP_HEADERS:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def _route(self) -> None:
        if self.path == PREFIX or self.path.startswith(PREFIX + "/"):
            self._proxy()
        elif self.command in ("GET", "HEAD"):
            super().do_GET() if self.command == "GET" else super().do_HEAD()
        else:
            self.send_error(405)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _route


def main() -> None:
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: ui_server.py <api-base-url> [port]")
    Handler.upstream = sys.argv[1].rstrip("/")
    port = int(sys.argv[2]) if len(sys.argv) == 3 else 8080
    handler = partial(Handler, directory=str(WEBUI))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"Open http://localhost:{port}  (API {Handler.upstream} proxied at {PREFIX})")
        server.serve_forever()


if __name__ == "__main__":
    main()
