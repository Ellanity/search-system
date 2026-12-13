"""Regression checks for a local research collection, without user files."""
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from subprocess import Popen, DEVNULL
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.parse import urlencode, quote
import json
import socket
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "microserver"))
from searcher import Searcher, SOURCES


class IndexTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.searcher = Searcher(self.root)

    def search(self, query, mode="any"):
        return json.loads(self.searcher.search(query, mode))

    def test_edit_add_delete_and_single_document(self):
        self.assertEqual(self.search("TCP"), [])
        path = self.root / "note.html"
        path.write_text("<title>TCP</title>Протокол передачи", encoding="utf-8")
        self.searcher.refresh()
        self.assertGreater(self.search("протокол")[0]["similarity"], 0)
        path.write_text("Соединение установлено", encoding="utf-8")
        self.searcher.refresh()
        self.assertEqual(self.search("протокол"), [])
        self.assertEqual(len(self.search("соединение")), 1)
        path.unlink()
        self.searcher.refresh()
        self.assertEqual(self.search("соединение"), [])

    def test_full_vector_and_unicode(self):
        (self.root / "a.html").write_text("ёжик TCP TCP TCP", encoding="utf-8")
        (self.root / "b.htm").write_text("TCP rete computer tecnica", encoding="utf-8")
        self.searcher.refresh()
        first, second = self.search("TCP")
        self.assertGreater(first["similarity"], second["similarity"])
        self.assertEqual(len(self.search("ежик & tcp", "all")), 1)
        self.assertEqual(len(self.search("ежик & tcp", "any")), 2)
        self.assertEqual(self.search("!!!"), [])
        self.assertEqual(self.search("пример"), [])

    def test_sentence_coverage_and_stable_ties(self):
        body = ("Кабель для сети. TCP и кабель находятся в первом фрагменте. "
                "Кабель и TCP повторяются позже.")
        for name in ("b.html", "a.html"):
            (self.root / name).write_text(body, encoding="utf-8")
        self.searcher.refresh()
        first, second = self.search("TCP кабель", "all")
        self.assertEqual(first["document"], "documents/a.html")
        self.assertEqual(first["similarity"], second["similarity"])
        self.assertEqual(first["snippet"], "TCP и кабель находятся в первом фрагменте.")
        self.assertEqual(self.search("кабель")[0]["snippet"], "Кабель для сети.")
        self.assertEqual(self.search("TCP отсутствует", "all"), [])
        self.assertEqual(len(self.search("TCP TCP", "all")), 2)

    def test_recovery_reuses_unchanged_images(self):
        (self.root / "good.htm").write_text("Кабель", encoding="utf-8")
        broken = self.root / "recover.htm"
        broken.write_bytes(b"\xff")
        self.searcher.refresh()
        previous = self.searcher.snapshot
        self.assertEqual(previous.skipped, 1)
        broken.write_text("Сеть", encoding="utf-8")
        self.searcher.refresh()
        current = self.searcher.snapshot
        self.assertEqual(current.skipped, 0)
        self.assertIs(previous.images["documents/good.htm"], current.images["documents/good.htm"])
        self.assertEqual(len(self.search("кабель сеть")), 2)
        self.assertEqual(self.search("сеть")[0]["document"], "documents/recover.htm")

    def test_visible_text_only(self):
        (self.root / "page.html").write_text(
            "<script>invisible</script><style>other</style><p>Индексация &amp; поиск</p>", encoding="utf-8")
        (self.root / "broken.html").write_bytes(b"\xff")
        (self.root / "skip.txt").write_text("invisible", encoding="utf-8")
        self.searcher.refresh()
        self.assertEqual(self.search("invisible"), [])
        self.assertEqual(self.search("other"), [])
        self.assertEqual(self.searcher.snapshot[3], 1)
        self.assertIn("Индексация & поиск", self.search("поиск")[0]["snippet"])

    def test_bundled_corpus(self):
        searcher = Searcher(SOURCES)
        self.assertEqual(len(searcher.snapshot[0]), 20)
        for query, expected, lang in (("протокол TCP", "TCP", "ru"),
                                      ("rete neurale", "Rete neurale artificiale", "it")):
            first = json.loads(searcher.search(query, "all"))[0]
            self.assertEqual(first["title"], expected)
            self.assertEqual(first["language_defined"]["by_ngramms_method"], lang)
            self.assertEqual(first["language_defined"]["by_alphabet_method"], lang)
            self.assertTrue(all(first["summarizers"].values()))


def get(port, route):
    connection = HTTPConnection("127.0.0.1", port, timeout=6)
    try:
        connection.request("GET", route)
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def freePort():
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        return server.getsockname()[1]


@contextmanager
def service(name, *args, port=None):
    port = port or freePort()
    process = Popen([sys.executable, "-B", "main.py", "--port", str(port), *args],
                    cwd=ROOT / name, stdout=DEVNULL, stderr=DEVNULL)
    try:
        deadline = monotonic() + 20
        while True:
            if process.poll() is not None or monotonic() >= deadline:
                raise RuntimeError("Could not start " + name)
            try:
                get(port, "/site/" if name == "subclient" else "/status")
                break
            except (OSError, HTTPException):
                sleep(.1)
        yield port
    finally:
        process.terminate()
        process.wait()


class SiteTest(unittest.TestCase):
    def test_http_and_server_availability(self):
        with TemporaryDirectory() as directory:
            file = Path(directory) / "Проверка #1 & 2.html"
            file.write_text("<title>Проверка</title>Поиск &amp; связь 42", encoding="utf-8")
            offline = freePort()
            query = "/search?" + urlencode({"request_content": "поиск & связь 42", "mode": "all"})
            with service("microserver", "--documents", directory) as server:
                with service("subclient", "--micro-port", str(server), "--micro-port", str(offline)) as web:
                    self.assertEqual(get(web, "/site/")[0], 200)
                    self.assertEqual(get(web, "/search?request_content=")[0], 400)
                    code, headers, body = get(web, query)
                    self.assertEqual((code, headers["X-Available-Servers"], headers["X-Total-Servers"]),
                                     (200, "1", "2"))
                    hit, = json.loads(body)
                    self.assertEqual(hit["document"], "documents/" + file.name)
                    route = "/" + quote(hit["document"])
                    self.assertIn("Поиск &amp; связь 42", get(server, route)[2].decode())
                    self.assertEqual(json.loads(get(web, "/search?request_content=zzz")[2]), [])
                    with service("microserver", "--documents", directory, port=offline):
                        code, headers, body = get(web, query)
                        self.assertEqual(headers["X-Available-Servers"], "2")
                        self.assertEqual(len(json.loads(body)), 2)
            with service("subclient", "--micro-port", str(offline)) as web:
                self.assertEqual(get(web, query)[0], 503)


if __name__ == "__main__":
    unittest.main()
