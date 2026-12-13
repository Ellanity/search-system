# Search System

Search a folder of HTML files, see why a document matched and measure how well the ranking answers your question. The interface is in Russian. The included collection contains 20 Russian and Italian articles.

[Руководство пользователя](docs/guide.ru.md) · [Index, HTTP API and evaluation](docs/technical.md) · [Original research report (RU, PDF)](docs/info.pdf)

## Quick start

Run this from the repository root with **Python 3.10+**. The local search uses only the standard library. No model download, database setup or package installation is needed.

```sh
python -B start.py --demo
```

Open [http://127.0.0.1:13000/site/](http://127.0.0.1:13000/site/). The launcher starts both the index and the web interface. Press **Ctrl+C** in the terminal to stop both. Add `--open` to open the page automatically.

1. Click **протокол TCP**. Seven documents contain at least one of these terms.
2. Select **Все слова в одном документе**. Three remain. Open **Сводка и совпадения** to inspect the matched words, or click **TCP** to read the indexed text.
3. Mark only **TCP** as **Релевантен** and enter `2` under **Всего релевантных в коллекции**. The example below gives 33.3% precision and 50% recall. These are illustrative judgments, not an accuracy claim.

![Three TCP results, matched words and a manual evaluation with F1 of 40%](docs/img/search-results.png)

## Search your own files

Stop the demo, then replace the example path with an existing folder:

```sh
python -B start.py --documents "../search-example"
```

The index reads UTF-8 `.html` and `.htm` files up to 4 MiB each, including subfolders. It checks for changes every 10 seconds. Run the search again after an update. Without either `--documents` or `--demo`, the launcher uses `microserver/documents/`. The [two-file example](docs/guide.ru.md#example) illustrates how a match can come from a title.

If a port is in use, choose two different free ports and open the address printed by the sub-client:

```sh
python -B start.py --demo --micro-port 3001 --port 13001
```

> [!WARNING]
> Keep the services on loopback. They have no authentication or encryption. Anyone who can reach the index can read the indexed text. Use only collections that fit in memory and are safe to share locally.

## For developers

The [microserver](microserver/main.py) builds an in-memory TF–IDF index. The [sub-client](subclient/main.py) combines results from one or more indexes. The [browser](subclient/site/index.js) handles language filtering and relevance judgments. See the [technical notes](docs/technical.md) for multiple nodes, response fields, ranking and failure modes.

```sh
python -B -m unittest -v test_search
python -B benchmark.py
```

The [tests](test_search.py) exercise the index and HTTP services. The [benchmark](benchmark.py) measures index construction and six searches on each of two collections, not browser latency.

## Research background

The [original report (DOCX)](docs/info.docx) and [original interface](docs/img/image_2023-12-20_00-29-15.png) document the earlier research prototype. Its database crawler, neural classifier and spaCy experiments are separate from the current launcher. Start with the guide above to run the application today.

## Contact

If you want to develop the system or use it, please contact us by mail <eldarpoplauski111@gmail.com>
