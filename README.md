# Search-system

*The system of information vector search in the local network for HTML documents. With metrics, language definition and summarization.*

### Description of the structure

The system consists of two parts, a microserver and a sub-client. Both are simple HTTP servers in Python. Each microserver indexes its own folder. The sub-client requests all configured microservers and combines their results into a ranked list.

### Quick start

With Python 3.10 or newer, run the following command from the root of the project:

```
python -B start.py --demo --open
```

This starts the two servers and opens http://127.0.0.1:13000/site/ in your browser. Stop both with Ctrl+C. No models, services or additional Python packages are required for this mode. If a port is busy, choose another pair with `--micro-port 3001 --port 13001`.

> [!TIP]
> Try `протокол TCP`, then select «Все слова в одном документе». The supplied collection gives seven results with any word and three with both. Open **TCP** to read its text or expand «Сводка и совпадения» to see the terms, summaries and language estimates. Try `rete neurale` with both words to find **Rete neurale artificiale**.

`--demo` reads the 20 Russian and Italian training articles already included in this repository. They demonstrate the search, not accuracy against an independent test set. The examples on the website are only shown in this mode.

### Start microserver

For your own collection, use `python -B start.py --documents "path/to/folder" --open`. Alternatively, put UTF-8 `.html` and `.htm` files into `microserver/documents` and run `python -B start.py --open`. The folder is local and ignored by Git. Empty folders are valid. No example documents are added to a user's index.

You can also start the two processes separately, in different terminals:

```
cd microserver
python -B main.py
```

The microserver reads subdirectories, skips invalid UTF-8 and files larger than 4 MiB, and checks for additions, changes (size or modification timestamp) and removals every 10 seconds. The search continues on the last complete snapshot until a new one is ready. The normal server builds this index in memory, leaving the old crawler's SQLite database and dictionaries untouched. It is intended for small research collections that fit into memory.

A document is represented by a normalized vector. For each term we use `TF = 1 + ln(count)`, `IDF = 1 + ln((N + 1) / (df + 1))`. The cosine uses the **whole document**, not just the dimensions present in the request. Therefore two documents matching a one-word query can receive different scores. Tokens are case-insensitive words or numbers; Russian ё is folded into е. No stemming or phrase matching is assumed.

Microserver endpoints:

1. `GET /status` returns the number of indexed and skipped files.
2. `GET /documents` returns a list of indexed paths. Use the URL-encoded path to read a document. The reader shows its text, not scripts or other embedded resources.
3. `GET /search?request_content=TCP&mode=any` returns a JSON list. Use `mode=all` to require every term. The query must have 1–256 characters and at least one word or number.

### Start subclient

```
cd subclient
python -B main.py
```

Open http://127.0.0.1:13000/site/. The web interface works without external scripts or fonts. Voice input, if supported, is optional; the browser may send audio to its speech recognition service **only when you invoke it**. You can type instead.

By default the launcher connects one local node. To experiment with multiple nodes, run a second microserver on another port and point a separately started sub-client to both:

```
python -B microserver/main.py --port 3000 --demo
python -B microserver/main.py --port 3001 --documents "path/to/another/folder"
python -B subclient/main.py --micro-port 3000 --micro-port 3001
```

For a fixed list of servers, edit `SERVERS` in `subclient/variables.py` and run the sub-client without port overrides. The sub-client uses the same `/search` and `/status` conventions. Each result includes the source server. Scores are local to that server's corpus; repeated documents on different nodes remain separate results. A missing server is shown in the interface and in `X-Available-Servers` / `X-Total-Servers`. No matches give `200 []`; no responding node gives `503`. Malformed searches give `400`.

> [!WARNING]
> Both servers listen on loopback by default. There is no access control or encryption. Only index files you intend to make readable by local users. Do not expose the research servers to the Internet.

### How the search is accelerated

The microserver builds an inverted index of documents by word, plus a per-document list of sentences by word. A search intersects or combines only the relevant posting lists and scores the candidates using the original vector formula. For a snippet, the first sentence covering the greatest number of different query terms wins. This trades extra memory for less work per request. No search responses are cached.

The website displays the first 20 results at once and appends further pages on demand. Summaries are inserted only when opened. Language filters and metrics still use **all** results, not just the cards on screen. The small diagram shows the top 32 cosine scores relative to the best match. Use `/` to focus the search field and «Оценка» on a narrow screen to jump to the metrics.

### Metrics

Mark the relevant documents in the visible ranking. Unmarked documents count as non-relevant. Enter the total number of relevant items **in the whole test collection for the current filter**, if known. Recall, F1, average precision, R-precision and the 11-point interpolated precision curve require this number. P@10 divides by ten even for a shorter result list. The labels are not inferred from cosine scores.

For example, mark only the first of three results and enter two relevant documents in the collection. Precision is 1/3, recall is 1/2, and F1 is 0.4. This is an example of judging results, not a quality claim for the corpus.

### Tests

```
python -B -m unittest -v test_search
```

The tests use temporary files and the bundled articles. They start the actual HTTP processes on local ports and check ranking, encoding, changes to the corpus, two-node search and unavailable servers.

### Benchmark

```
python -B benchmark.py
```

The first run uses the 20 supplied articles and the second creates 240 temporary HTML files. The output reports index construction separately from the median of nine passes over six searches, including JSON serialization. Each pass uses the same built index. It does not time the network or the browser. Compare hit counts and the hash of the complete ordered responses (including snippets and scores) before comparing times. The test data is not a general accuracy benchmark.

### Research methods

The default runtime reuses the n-gram and alphabet methods, sentence extraction and Luhn summarization described below, with a simple sentence splitter. Keywords are the highest-weight terms of at least four characters. The original database crawler, neural model and spaCy keyword method remain research components, not dependencies of the local search. They require their own training data and environment (Keras, NumPy, Matplotlib or spaCy, spaCy-KE and language models as applicable). The neural field is empty when no model runs. The estimates compare **Russian and Italian only**, not general language identification.

The illustration below shows the original interface described in the research report.

![Original subclient interface](docs/img/image_2023-12-20_00-29-15.png)

## About language detection methods

Correct file changes are required to train the system. `microserver/variables.py` (when adding languages, use the same order for all variables associated with this process - `ALLOWED_DICTIONARY`, `LANGUAGES_TO_DEFINE`, `LANGUAGES_ALPHABETS`). It is also possible to configure recognition methods using variables in this file.

In addition to changing variables, training also requires a test sample of documents, which must be placed in the `documents_for_language_definer/documents_sources/*lang*/*source_doc_name*.html directory`. Each text should be in its own language directory, it is recommended to use the same number of texts of the same size for all languages.

#### N-gramm method 

For all languages of each document in the `documents_for_language_definer/documents_sources/*lang*/` directories, document profiles are built that store n-grams in descending order of frequency of their appearance for and are stored in the `documents_for_language_definer/documents_profiles/ ngrams/*lang*/` directory. The maximum length of the n-gram is specified in the microserver settings. After all the product profiles have been built, the system starts accepting requests for language detection. For each text received at the input to the determinant, an n-gram profile is built, and after that the distance between the constructed profile and all saved document profiles is found.

The distance between the statistics is calculated as follows: all n-grams are sorted in descending order of frequency of their occurrence, then for each n-gram the difference of its positions in the sorted list of n-grams of the test and the tested documents is calculated. The distance between the statistics is defined as the sum of the position differences of each n-gram. If the n-gram is missing from the category (language) profile, then it is assigned the maximum value of the N-gram position mismatch estimate.

#### Alphabetical method

The alphabetic method is based on determining the most frequently encountered characters in a document and comparing all alphabets available to the system. The language of the alphabet, which is closest to the alphabet of the text and is considered the language of the text.

#### Neural network method

To implement this method, third–party libraries for the python language were used - the `tensorflow` library and its `keras` wrapper. The `numpy` library was also used to process and prepare data for network training. The constructed neural network is an LSTM network. The quality of the neural network is determined by the accuracy criterion, `“accuracy”`, in the test sample this value reached up to 90% at three epochs of learning. 

Before training the neural network, data is processed and prepared. Each text for the required languages is tokenized and divided into sequences of the required length. After that, there is training. After training, the system accepts requests for language definitions using the neural network method. Each input text is also tokenized and divided into sequences of the required length.

## About summarizers 

The research crawler stores the result of each summarizer in the document search image.

#### Sentence Extraction method

This method is an extractive text abstracting method and relates to machine learning.  In this approach, statistical heuristics are used to identify the most important sentences of the text. Formulas for determining the weights of proposals are described in the theoretical part of the report. Sentence extraction is an inexpensive approach compared to more science–intensive deeper approaches that require additional knowledge bases such as ontologies or linguistic knowledge. 

#### Keywords Extraction method 

Today, when large linguistic corpora are available, the meaning of `tf-idf`, which arose in the search for information, can be successfully used to identify the keywords of the text.

Enclosures were used in the form of the `spacy` library and its modules, when adding any language to the system, it is necessary to add the corresponding module for the space module. The system was tested on the modules `“ru_core_news_lg”`, `“it_core_news_lg"`. Please note that the system will not work with languages that do not have the `“lang_core_news_lg"` module.

#### Modified Luna method

[Original source](https://courses.ischool.berkeley.edu/i256/f06/papers/luhn58.pdf)

The modification, unlike the sentence extraction method, consists in splitting the sentence into chunks, and calculating their weights. Depending on the weights of these chunks, the weight of the entire offer also changes. In this case, the provisions of the sentence in the text are not taken into account, but its contents, the tokens that are included in it, are taken into account. 

# Conclusion 

If you want to develop the system or use it, please contact us by mail <eldarpoplauski111@gmail.com>
