# custom modules
from searcher import Searcher, SOURCES, tokens
from variables import CRAWLER_TIMESPAN_SEC, HOST, HTTP_PORT

# standard modules
from argparse import ArgumentParser
from functools import partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from urllib.parse import parse_qs, unquote, urlsplit
import json


class SearchHandler(BaseHTTPRequestHandler):
    def __init__(self, *args, searcher, **kwargs):
        self.searcher = searcher
        super().__init__(*args, **kwargs)

    def send(self, data, content_type="application/json"):
        data = data.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_request(self, code="-", size="-"):
        # Do not log queries or local document names.
        self.log_message("%s %s", self.command, code)

    def do_GET(self):
        url = urlsplit(self.path)
        path = unquote(url.path)
        index = self.searcher.snapshot
        images = index.images

        if path == "/search":
            params = parse_qs(url.query)
            request = params.get("request_content", [""])[0].strip()
            mode = params.get("mode", ["any"])[0]
            if not 0 < len(request) <= 256 or not tokens(request) or mode not in ("any", "all"):
                return self.send_error(400, "Invalid query")
            self.send(self.searcher.search(request, mode))
        elif path == "/status":
            self.send(json.dumps({"documents": len(images), "skipped": index.skipped,
                                  "demo": self.searcher.directory == SOURCES}))
        elif path in ("/documents", "/documents/"):
            self.send(json.dumps(list(images), ensure_ascii=False))
        elif path.startswith("/documents/") and path[1:] in images:
            # Serve only the indexed text, never arbitrary local files or active HTML.
            image = images[path[1:]]
            title = escape(image.title)
            paragraphs = "".join("<p>" + escape(line) + "</p>" for line in image.text.splitlines())
            self.send('<!doctype html><meta charset="utf-8"><meta name="viewport" '
                      'content="width=device-width, initial-scale=1">'
                      f"<title>{title}</title><main><h1>{title}</h1>{paragraphs}</main>", "text/html")
        else:
            self.send_error(404)


def runCrawler(searcher, stop):
    while not stop.wait(CRAWLER_TIMESPAN_SEC):
        try:
            searcher.refresh()
        except OSError as error:
            print("Could not refresh the index:", error)


def main():
    parser = ArgumentParser(description="Index a folder of local UTF-8 HTML documents")
    parser.add_argument("--port", type=int, default=HTTP_PORT)
    folders = parser.add_mutually_exclusive_group()
    folders.add_argument("--documents", help="Use an existing folder instead of microserver/documents")
    folders.add_argument("--demo", action="store_true", help="Use the bundled RU/IT training files")
    args = parser.parse_args()
    searcher = Searcher(SOURCES if args.demo else args.documents)
    if args.documents and not searcher.directory.is_dir():
        parser.error("The selected documents folder does not exist.")
    if not args.documents:
        searcher.directory.mkdir(exist_ok=True)

    stop = Event()
    with ThreadingHTTPServer((HOST, args.port), partial(SearchHandler, searcher=searcher)) as server:
        thread = Thread(target=runCrawler, args=(searcher, stop), daemon=True)
        thread.start()
        print(f"Microserver: http://{HOST}:{args.port} | {len(searcher.snapshot[0])} documents", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            thread.join(timeout=2)


if __name__ == "__main__":
    main()
