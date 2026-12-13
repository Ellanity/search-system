# custom modules
from language_definer import DefinerAlphabetMethod, DefinerNGrammsMethod
from summarizer import LuhnSummarizer, SummarizerClassicSummary
from variables import (WORKING_DIRECTORY, DOCUMENTS_DIRECTORY_URL, LANGUAGES_TO_DEFINE,
                       DOCUMENTS_FOR_DEFINER_DIRECTORY_URL, DOCUMENTS_FOR_DEFINER_SOURCES_DIRECTORY_URL)

# standard modules
from collections import Counter, defaultdict
from heapq import nlargest
from typing import NamedTuple
from dataclasses import dataclass
from html.parser import HTMLParser
from math import log, sqrt
from pathlib import Path
import json
import re
import unicodedata


SOURCES = Path(WORKING_DIRECTORY, DOCUMENTS_FOR_DEFINER_DIRECTORY_URL,
               DOCUMENTS_FOR_DEFINER_SOURCES_DIRECTORY_URL)
MAX_DOCUMENT_SIZE = 4 * 1024 * 1024


def tokens(text):
    text = unicodedata.normalize("NFC", text).casefold().replace("ё", "е")
    return re.findall(r"[^\W_]+", text)


class HTMLDocument(HTMLParser):
    """Keep visible text only. Do not fetch or render embedded resources."""
    hidden = {"script", "style", "noscript", "template", "svg"}
    blocks = {"p", "div", "section", "li", "br", "hr", "h1", "h2", "h3", "h4", "tr"}

    def __init__(self, path):
        super().__init__()
        self.title = []
        self.lines = []
        self.in_title = False
        self.skip = 0
        with path.open("rb") as source:
            data = source.read(MAX_DOCUMENT_SIZE + 1)
        if len(data) > MAX_DOCUMENT_SIZE:
            raise ValueError("Document too large")
        self.feed(data.decode("utf-8-sig"))
        self.close()
        self.title = " ".join("".join(self.title).split()) or path.stem
        self.text = "\n".join(" ".join(line.split()) for line in
                              "".join(self.lines).splitlines() if line.strip())

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.skip += 1
        elif tag == "title":
            self.in_title = True
        elif tag in self.blocks or tag in {"th", "td"}:
            self.lines.append("\n" if tag in self.blocks else " ")

    def handle_endtag(self, tag):
        if tag in self.hidden and self.skip:
            self.skip -= 1
        elif tag == "title":
            self.in_title = False
        elif tag in self.blocks:
            self.lines.append("\n")

    def handle_data(self, data):
        if not self.skip:
            (self.title if self.in_title else self.lines).append(data)


@dataclass(frozen=True)
class SearchImage:
    title: str
    text: str
    counts: Counter
    language_defined: dict
    summaries: dict
    sentences: list
    positions: dict


class Index(NamedTuple):
    images: dict
    vectors: dict
    idf: dict
    skipped: int
    documentsByWord: dict
    keywords: dict


def ngrams(text):
    return DefinerNGrammsMethod.createNGramsProfileForText(" ".join(tokens(text)), limit=300)


def languageProfiles():
    profiles = {}
    for language in LANGUAGES_TO_DEFINE:
        for path in sorted((SOURCES / language).glob("*.html")):
            try:
                profile = ngrams(HTMLDocument(path).text)
            except (OSError, ValueError):
                continue
            if profile:
                ranks = {term: rank for rank, term in enumerate(profile)}
                profiles[path] = (language, ranks)
    return profiles


def languageOf(text, profiles):
    profile = ngrams(text)
    distances = {}
    for language, sample in profiles.values():
        distance = DefinerNGrammsMethod.profileDistance(profile, sample)
        distances[language] = min(distance, distances.get(language, distance))
    nearest = ""
    if profile and distances:
        best = min(distances.values())
        if best < len(profile) ** 2 and list(distances.values()).count(best) == 1:
            nearest = min(distances, key=distances.get)
    return {"by_ngramms_method": nearest,
            "by_alphabet_method": DefinerAlphabetMethod.define(text),
            "by_neural_network_method": ""}


def makeImage(path, profiles):
    doc = HTMLDocument(path)
    counts = Counter(tokens(doc.title))
    paragraphs = [re.split(r"(?<=[.!?])\s+", line) for line in doc.text.splitlines()]
    # Store the sentence number once per term, not once per occurrence.
    sentences = [line for paragraph in paragraphs for line in paragraph]
    positions = defaultdict(list)
    for index, sentence in enumerate(sentences):
        words = tokens(sentence)
        counts.update(words)
        for word in set(words):
            positions[word].append(index)
    substantive = [[sentence for sentence in line if len(sentence.split()) >= 4]
                   for line in paragraphs]
    classic = SummarizerClassicSummary.sentenceExtraction(
        [line for line in substantive if line] or paragraphs)
    luhn = LuhnSummarizer()(doc.text, target_sentences_count=3)
    summaries = {
        "summarizer_classic_summary": [s[:450] for s in classic[:3]],
        "summarizer_ml_summary_result": [luhn[:1200]] if luhn else []
    }
    return SearchImage(doc.title[:250], doc.text, counts, languageOf(doc.text, profiles),
                       summaries, sentences, dict(positions))


def vector(counts, idf):
    weights = {term: (1 + log(count)) * idf.get(term, 1)
               for term, count in counts.items()}
    norm = sqrt(sum(w * w for w in weights.values()))
    return {term: weight / norm for term, weight in weights.items()}


def fragment(image, terms):
    # Choose the earliest sentence with maximum coverage. For a one-term
    # query only the first occurrence matters, even in very long documents.
    if len(terms) == 1:
        indices = image.positions.get(next(iter(terms)))
        if not indices:
            return image.text[:240].strip()
        best = image.sentences[indices[0]]
    else:
        coverage = Counter(index for term in terms for index in image.positions.get(term, ()))
        if not coverage:
            return image.text[:240].strip()
        best = image.sentences[min(coverage, key=lambda index: (-coverage[index], index))]
    first = next((m.start() for m in re.finditer(r"[^\W_]+", best)
                  if terms.intersection(tokens(m.group()))), 0)
    start = max(0, first - 64)
    return ("…" if start else "") + best[start:start + 240] + ("…" if len(best) > start + 240 else "")


class Searcher:
    """One writer, many readers. An incomplete crawl never replaces a live index."""

    def __init__(self, directory=None):
        self.directory = Path(directory or Path(WORKING_DIRECTORY, DOCUMENTS_DIRECTORY_URL)).resolve()
        self.profiles = languageProfiles()
        self.signatures = None
        self.snapshot = Index({}, {}, {}, 0, {}, {})
        self.refresh()

    def refresh(self):
        # Skip links outside the collection; never modify the research database.
        signatures = {}
        for path in self.directory.rglob("*"):
            if path.suffix.lower() not in {".html", ".htm"} or not path.is_file():
                continue
            if not path.resolve().is_relative_to(self.directory):
                continue
            stat = path.stat()
            signatures[path] = (stat.st_size, stat.st_mtime_ns)
        if signatures == self.signatures and not self.snapshot.skipped:
            return
        old_images = self.snapshot[0]
        images = {}
        skipped = 0
        for path, signature in sorted(signatures.items()):
            name = "documents/" + path.relative_to(self.directory).as_posix()
            if self.signatures and self.signatures.get(path) == signature and name in old_images:
                images[name] = old_images[name]
                continue
            try:
                images[name] = makeImage(path, self.profiles)
            except (ValueError, OSError):
                skipped += 1
        # Smoothed document frequency also works with a single document.
        postings = defaultdict(set)
        for name, image in images.items():
            for term in image.counts:
                postings[term].add(name)
        idf = {term: 1 + log((len(images) + 1) / (len(names) + 1))
               for term, names in postings.items()}
        vectors = {name: vector(image.counts, idf) for name, image in images.items()}
        keywords = {name: nlargest(8, (term for term in weights if len(term) > 3), key=weights.get)
                    for name, weights in vectors.items()}
        self.snapshot = Index(images, vectors, idf, skipped, dict(postings), keywords)
        self.signatures = signatures

    def search(self, request_content, mode="any"):
        index = self.snapshot
        query = vector(Counter(tokens(request_content)), index.idf)
        if not query:
            return "[]"
        postings = [index.documentsByWord.get(term, set()) for term in query]
        if mode == "all":
            candidates = set.intersection(*sorted(postings, key=len))
        else:
            candidates = set.union(*postings)
        results = []
        for name in candidates:
            weights = index.vectors[name]
            matched = query.keys() & weights.keys()
            image = index.images[name]
            score = sum(weight * weights.get(term, 0) for term, weight in query.items())
            keywords = index.keywords[name]
            results.append({
                "document": name, "title": image.title, "similarity": min(1, score),
                "snippet": fragment(image, matched),
                "weights": {term: weights.get(term, 0) for term in query},
                "language_defined": image.language_defined,
                "summarizers": {**image.summaries, "summarizer_keywords_summary_result": keywords}
            })
        results.sort(key=lambda doc: (-doc["similarity"], doc["document"]))
        return json.dumps(results, ensure_ascii=False)
