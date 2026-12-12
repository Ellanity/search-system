# custom modules
from variables import HOST, HTTP_PORT, SERVERS, SITE_FILES_DIRECTORY_URL, WORKING_DIRECTORY

# standard modules
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from http.client import HTTPConnection, HTTPException
import json
import math
import mimetypes
import re


class subclientApp:
    def __init__(self, servers):
        self.servers = servers

    @staticmethod
    def request(server, endpoint):
        host, port = server["host"], server["port"]
        connection = HTTPConnection(host, port, timeout=3)
        try:
            connection.request("GET", endpoint)
            response = connection.getresponse()
            if response.status != 200:
                return None
            data = json.loads(response.read())
            if endpoint == "/status":
                return {"documents": int(data["documents"]), "skipped": int(data["skipped"]),
                        "demo": bool(data.get("demo"))}
            if not isinstance(data, list):
                return None
            for document in data:
                if not isinstance(document["document"], str) or not math.isfinite(document["similarity"]):
                    return None
                document["server"] = f"{host}:{port}"
            return data
        except (OSError, HTTPException, TypeError, KeyError, ValueError):
            return None
        finally:
            connection.close()

    def collect(self, endpoint):
        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = pool.map(partial(self.request, endpoint=endpoint), self.servers.values())
            available = [result for result in responses if result is not None]
        return available

    def search(self, request, mode):
        endpoint = "/search?" + urlencode({"request_content": request, "mode": mode})
        available = self.collect(endpoint)
        documents = [document for result in available for document in result]
        documents.sort(key=lambda doc: (-doc["similarity"], doc["server"], doc["document"]))
        return documents, len(available)


class SearchHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, app, **kwargs):
        self.app = app
        super().__init__(*args, **kwargs)

    def send(self, data, content_type, code=200, available=None):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'")
        if available is not None:
            self.send_header("X-Available-Servers", str(available))
            self.send_header("X-Total-Servers", str(len(self.app.servers)))
        self.end_headers()
        self.wfile.write(data)

    def sendJSON(self, data, available):
        if not available:
            data = {"error": "No microservers available"}
        self.send(json.dumps(data, ensure_ascii=False).encode("utf-8"),
                  "application/json; charset=utf-8", 200 if available else 503, available)

    def log_request(self, code="-", size="-"):
        self.log_message("%s %s", self.command, code)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/search":
            params = parse_qs(url.query)
            request = params.get("request_content", [""])[0].strip()
            mode = params.get("mode", ["any"])[0]
            if len(request) > 256 or not re.search(r"[^\W_]", request) or mode not in ("any", "all"):
                return self.send_error(400, "Invalid query")
            return self.sendJSON(*self.app.search(request, mode))

        if url.path == "/status":
            results = self.app.collect("/status")
            status = {key: sum(r[key] for r in results) for key in ("documents", "skipped")}
            status["demo"] = any(r["demo"] for r in results)
            return self.sendJSON(status, len(results))

        if url.path in ("/", "/site"):
            self.send_response(302)
            self.send_header("Location", "/site/")
            self.end_headers()
            return

        # Restrict the public surface to the sub-client, not the project folder.
        files = {"/site/": "index.html", "/favicon.ico": "imgs/favicon.png"}
        for name in ("index.html", "index.js", "style.css", "imgs/search-icon.svg",
                     "imgs/favicon.png", "imgs/no-results.png"):
            files["/site/" + name] = name
        if url.path not in files:
            return self.send_error(404)
        file = Path(WORKING_DIRECTORY, SITE_FILES_DIRECTORY_URL, files[url.path])
        content_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if file.suffix == ".js":
            content_type = "application/javascript"
        self.send(file.read_bytes(), content_type)


def main():
    parser = ArgumentParser(description="Search local microservers")
    parser.add_argument("--port", type=int, default=HTTP_PORT)
    parser.add_argument("--micro-port", action="append", type=int,
                        help="Query this local port instead of SERVERS (repeat for multiple servers)")
    args = parser.parse_args()
    servers = SERVERS
    if args.micro_port:
        servers = {port: {"host": "127.0.0.1", "port": port} for port in args.micro_port}
    handler = partial(SearchHandler, app=subclientApp(servers))
    with ThreadingHTTPServer((HOST, args.port), handler) as server:
        print(f"Subclient: http://{HOST}:{args.port}/site/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
