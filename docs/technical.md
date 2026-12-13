# Index, HTTP API and evaluation

[Quick start](../README.md) · [Руководство пользователя](guide.ru.md) · [Research report (RU)](info.pdf)

## One query, two services

```text
Browser  ->  sub-client :13000  ->  microserver :3000  ->  in-memory index
         <-  ranked JSON        <-  matching rows
Browser  ->  source microserver /documents/...          ->  text reader
```

[The launcher](../start.py) starts one microserver, waits for its `/status`, then starts the sub-client and checks `/site/`. The browser asks the sub-client for search results but opens each document on the original microserver. All services bind to `127.0.0.1` by default. Neither service authenticates readers.

### Two collections

Stop the launcher first. Create the [two-file example](guide.ru.md#example) or substitute another existing folder. Run the following commands in **three separate terminals** from the repository root:

```sh
python -B microserver/main.py --port 3000 --demo
python -B microserver/main.py --port 3001 --documents "../search-example"
python -B subclient/main.py --micro-port 3000 --micro-port 3001
```

Open [status](http://127.0.0.1:13000/status). With the example files and both nodes available, expect 22 documents and `X-Available-Servers: 2`. Stop the second node and retry. The first still serves its 20 articles. Stop it too and the sub-client returns HTTP 503, not a successful empty search.

Repeated `--micro-port` arguments replace the list in [subclient/variables.py](../subclient/variables.py). The [sub-client](../subclient/main.py) contacts nodes in a thread pool of up to eight workers, using a three-second socket timeout. Each node computes its own document frequencies. The merged list sorts by decreasing similarity, then by server and document path. Scores from different collections are not calibrated against one shared corpus. Identical files on different nodes appear separately.

## HTTP reference

Use GET. Send query values as URL-encoded UTF-8. The examples below assume the single-node demo from the README.

| Route | Where | Response |
| --- | --- | --- |
| [`/status`](http://127.0.0.1:13000/status) | Both | JSON: `documents`, `skipped`, `demo`. The sub-client sums counts for responding nodes. Its demo flag is true if any responding node uses the bundled collection. |
| [`/search?request_content=TCP&mode=any`](http://127.0.0.1:13000/search?request_content=TCP&mode=any) | Both | Ranked JSON array. The sub-client adds `server` to each row. |
| [`/documents`](http://127.0.0.1:3000/documents) | Microserver only | List of relative document paths. |
| [`/documents/ru/TCP_ru.html`](http://127.0.0.1:3000/documents/ru/TCP_ru.html) | Microserver only | Escaped title and extracted text in an HTML reader. Encode each path segment separately. Unknown paths return 404. |

The query must contain 1–256 characters after trimming and at least one word or number. Use `mode=any` (default) for a union or `mode=all` for an intersection. An invalid query or unknown mode returns 400. Check the status before parsing JSON: HTTP errors such as 400 can have an HTML body.

The sub-client includes `X-Available-Servers` and `X-Total-Servers` on aggregated search and status responses. A successful search can return **200** with a partial result set, even `[]`. If no node responds successfully, status and search return **503** with `{"error":"No microservers available"}`.

### Inspect a search result

Run this snippet in Python with the single-node demo running:

```python
import json
from urllib.parse import urlencode
from urllib.request import urlopen

params = urlencode({"request_content": "протокол TCP", "mode": "all"})
with urlopen("http://127.0.0.1:13000/search?" + params, timeout=10) as response:
    rows = json.load(response)
    print(len(rows), rows[0]["title"], rows[0]["document"])
# 3 TCP documents/ru/TCP_ru.html
```

Each row carries `title`, `document`, `similarity`, `snippet` and `weights` (the document's normalized weight for each query term, zero when absent). The `language_defined` object holds the independent language estimates. The `summarizers` object holds extracted sentences, Luhn output and keyword lists. See the [response builder](../microserver/searcher.py) for exact field names.

## How ranking works

1. **Read.** The [microserver](../microserver/main.py) recursively scans UTF-8 HTML files. The parser takes the title (or file stem if absent) and body text. It skips script, style, noscript, template and SVG content. It does not render CSS or fetch external resources.
2. **Index.** [Searcher](../microserver/searcher.py) normalizes text to Unicode NFC, case-folds it and maps `ё` to `е`. Tokens are alphanumeric runs. A posting list maps each term to documents. A second mapping stores the sentence numbers containing that term within each document.
3. **Select.** The server unions or intersects posting lists for the distinct query terms. Repeating a term can alter its weight but does not impose a minimum number of occurrences. There is no stemming or phrase constraint.
4. **Rank.** For a term appearing `c` times in a vector, `TF = 1 + ln(c)`. For a corpus of `N` documents with the term present in `df` documents, `IDF = 1 + ln((N + 1) / (df + 1))`. The query uses IDF 1 for unknown terms. The index normalizes each full TF–IDF vector to unit length. Similarity is the dot product with the normalized query. Non-query terms affect the document norm.
5. **Explain.** The snippet comes from the earliest sentence covering the most distinct matched terms. A title-only match can fall back to the start of the body without any highlighted words. Keywords are up to eight high-weight document terms of at least four characters.

The [refresh loop](../microserver/main.py) checks every 10 seconds. The [index](../microserver/searcher.py) compares size and modification time, reuses unchanged document representations and rebuilds corpus statistics for a changed collection. Readers keep using the previous snapshot until the next one is ready. Files over 4 MiB and files that fail to decode are skipped. Changing content without changing size or timestamp can leave a stale entry. Restarting rebuilds the index. The launcher does not update the legacy SQLite database.

## Evaluation in the browser

The [interface](../subclient/site/index.js) filters the returned array by language and displays batches of 20. The chart compares up to 32 scores relative to the best one. Neither limit truncates evaluation. Let `n` be the number of results after filtering, `h` the number marked relevant and `R` the known total relevant in the **entire collection under that filter**. All unmarked results count as non-relevant.

| Metric | Definition |
| --- | --- |
| Precision / error | `h / n` and `1 − h / n` |
| P@10 | Relevant items in the first ten divided by ten, even for shorter lists |
| Recall / F1 | `h / R` and `2h / (n + R)` |
| R-precision | Relevant items among the first R results divided by R |
| Average precision | Sum of precision at each relevant rank divided by R |

The last three rows and the precision–recall curve require an integer `R ≥ max(1, h)`. At each recall level from 0 to 1 in steps of 0.1 the curve shows the greatest precision attained at that recall or higher, or zero if no such point exists.

## Verification

Run from the repository root:

```sh
python -B -m unittest -v test_search
python -B benchmark.py
```

[Regression tests](../test_search.py) exercise Unicode, ranking, snippets, changes, invalid files, the bundled collection and HTTP availability. [The benchmark](../benchmark.py) runs the same six queries on 20 supplied articles and 240 generated temporary files. It reports build time separately from the median of nine warm passes, each including JSON serialization. Compare hit counts and ordered-response hashes before interpreting timings. Neither network nor browser time is included.

## Research components

The demo articles also provide language profiles. They are not an independent test set. The runtime compares Russian and Italian only. It ranks character n-grams against sample profiles and separately estimates a language from the alphabet. The UI assigns a language only if the two agree. The neural field is empty in this mode.

[Language methods](../microserver/language_definer.py) and [summarizers](../microserver/summarizer.py) also contain earlier experiments. The [crawler](../microserver/crawler.py), neural classifier and spaCy keyword extraction require separate environments and data. They are not started by the launcher. In [microserver/variables.py](../microserver/variables.py), keep `LANGUAGES_TO_DEFINE`, `LANGUAGES_ALPHABETS` and any language-specific dictionaries in the same order when reproducing those experiments. The [sample directory](../microserver/documents_for_language_definer/documents_sources) contains one folder per language. See the [original report](info.pdf) for the theoretical work and [original UI](img/image_2023-12-20_00-29-15.png) for the corresponding interface.
