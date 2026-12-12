# custom modules
from language_definer import DefinerAlphabetMethod, DefinerNGrammsMethod
from summarizer import LuhnSummarizer, SummarizerClassicSummary
from variables import (WORKING_DIRECTORY, DOCUMENTS_DIRECTORY_URL, LANGUAGES_TO_DEFINE,
                       DOCUMENTS_FOR_DEFINER_DIRECTORY_URL, DOCUMENTS_FOR_DEFINER_SOURCES_DIRECTORY_URL)

# standard modules
from collections import Counter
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


def ngrams(text):
    return DefinerNGrammsMethod.createNGramsProfileForText(" ".join(tokens(text)))[:300]


def languageProfiles():
    profiles = {}
    for language in LANGUAGES_TO_DEFINE:
        for path in sorted((SOURCES / language).glob("*.html")):
            try:
                profile = ngrams(HTMLDocument(path).text)
            except (OSError, ValueError):
                continue
            if profile:
                profiles[path] = (language, profile)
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
    counts = Counter(tokens(doc.title + " " + doc.text))
    paragraphs = [re.split(r"(?<=[.!?])\s+", line) for line in doc.text.splitlines()]
    substantive = [[sentence for sentence in line if len(sentence.split()) >= 4]
                   for line in paragraphs]
    classic = SummarizerClassicSummary.sentenceExtraction(
        [line for line in substantive if line] or paragraphs)
    luhn = LuhnSummarizer()(doc.text, target_sentences_count=3)
    summaries = {
        "summarizer_classic_summary": [s[:450] for s in classic[:3]],
        "summarizer_ml_summary_result": [luhn[:1200]] if luhn else []
    }
    return SearchImage(doc.title[:250], doc.text, counts, languageOf(doc.text, profiles), summaries)


def vector(counts, idf):
    weights = {term: (1 + log(count)) * idf.get(term, 1)
               for term, count in counts.items()}
    norm = sqrt(sum(w * w for w in weights.values()))
    return {term: weight / norm for term, weight in weights.items()}


def fragment(text, terms):
    # Show the sentence with the greatest coverage of distinct query terms.
    best = ""
    coverage = 0
    for sentence in re.split(r"(?<=[.!?])\s+|\n", text):
        found = terms.intersection(tokens(sentence))
        if len(found) > coverage:
            coverage = len(found)
            best = sentence
            if coverage == len(terms):
                break
    if not best:
        return text[:240].strip()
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
        self.snapshot = ({}, {}, {}, 0)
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
        if signatures == self.signatures:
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
        frequencies = Counter(term for image in images.values() for term in image.counts)
        idf = {term: 1 + log((len(images) + 1) / (count + 1))
               for term, count in frequencies.items()}
        vectors = {name: vector(image.counts, idf) for name, image in images.items()}
        self.snapshot = images, vectors, idf, skipped
        self.signatures = signatures if not skipped else None

    def search(self, request_content, mode="any"):
        images, vectors, idf, _ = self.snapshot
        query = vector(Counter(tokens(request_content)), idf)
        results = []
        for name, weights in vectors.items():
            matched = query.keys() & weights.keys()
            if not matched or (mode == "all" and len(matched) != len(query)):
                continue
            image = images[name]
            score = sum(weight * weights.get(term, 0) for term, weight in query.items())
            keywords = [term for term in sorted(weights, key=weights.get, reverse=True)
                        if len(term) > 3][:8]
            results.append({
                "document": name, "title": image.title, "similarity": min(1, score),
                "snippet": fragment(image.text, matched),
                "weights": {term: weights.get(term, 0) for term in query},
                "language_defined": image.language_defined,
                "summarizers": {**image.summaries, "summarizer_keywords_summary_result": keywords}
            })
        results.sort(key=lambda doc: (-doc["similarity"], doc["document"]))
        return json.dumps(results, ensure_ascii=False)
