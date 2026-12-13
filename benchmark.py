"""Compare index build, warm queries and result equivalence on two known collections."""
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent / "microserver"))
from searcher import Searcher, SOURCES


def makeCollection(root, size=240):
    for n in range(size):
        if n % 3:
            title = "Проект " + str(n)
            text = ("Проект сети. Кабель проложен под улицей. Состояние линии проверяется каждый день. "
                    "Сетевой адрес и передача данных фиксируются в журнале. ")
            note = "протокол TCP" if n % 5 == 0 else "проверка кабеля"
        else:
            title = "Rete " + str(n)
            text = ("Ogni giorno il server trasmette pacchetti alla rete locale. "
                    "Una copia dei dati viene conservata su disco. ")
            note = "rete neurale" if n % 4 == 0 else "protocollo TCP"
        body = text * (12 + n % 8) + f" {note}. Тест № {n}."
        (root / f"{n:03}.html").write_text(f"<title>{title}</title><p>{body}</p>", encoding="utf-8")


def benchmark(path):
    queries = [("протокол TCP", "any"), ("протокол TCP", "all"), ("rete neurale", "all"),
               ("TCP", "any"), ("данных", "any"), ("zzznomatch", "any")]
    start = perf_counter()
    engine = Searcher(path)
    elapsed = perf_counter() - start
    digest = sha256()
    counts = []
    for query, mode in queries:
        rows = json.loads(engine.search(query, mode))
        counts.append(len(rows))
        digest.update(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    # A pass includes the encoding of the same six complete result lists.
    times = []
    for _ in range(9):
        start = perf_counter()
        for query, mode in queries:
            engine.search(query, mode)
        times.append((perf_counter() - start) * 1000)
    print(f"{len(engine.snapshot[0])} documents: build={elapsed:.3f}s, "
          f"median/pass={median(times):.2f}ms, hits={counts}, hash={digest.hexdigest()[:16]}")


if __name__ == "__main__":
    benchmark(SOURCES)
    with TemporaryDirectory() as folder:
        makeCollection(Path(folder))
        benchmark(Path(folder))
