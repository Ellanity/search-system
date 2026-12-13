"use strict";

const get = id => document.getElementById(id);
const languages = {ru: "Русский", it: "Итальянский", other: "Язык не определён"};
const store = {documents: [], visible: [], marked: new Set(), totals: new Map(), request: null};
const PAGE_SIZE = 20;
const percent = value => value === null ? "—" : (value * 100).toFixed(1).replace(".", ",") + " %";

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

function notice(message = "") {
    get("notice").hidden = !message;
    get("notice").textContent = message;
}

function updateStatus(response, count) {
    const available = Number(response.headers.get("X-Available-Servers"));
    const total = Number(response.headers.get("X-Total-Servers"));
    const online = response.ok && available === total;
    get("status").classList.toggle("online", online);
    if (count !== undefined) store.count = count;
    const size = !available || store.count === undefined ? "" : "Документов: " + store.count + " · ";
    get("status").textContent = available ? size + "Узлы: " + available + "/" + total : "Нет связи с индексом";
    return online;
}

async function checkIndex() {
    try {
        const response = await fetch("/status");
        const result = await response.json();
        const online = updateStatus(response, result.documents);
        get("examples").hidden = !result.demo;
        if (!response.ok) throw new Error();
        if (result.skipped) notice("Пропущено файлов: " + result.skipped + ". Проверьте размер и кодировку UTF-8.");
        else if (!online) notice("Часть узлов недоступна. Результаты могут быть неполными.");
        else if (!result.documents) notice("Положите HTML-файлы в microserver/documents и через 10 секунд повторите поиск.");
        else notice();
    } catch {
        get("status").classList.remove("online");
        get("status").textContent = "Нет связи с индексом";
        notice("Запустите микросервер и нажмите на индикатор вверху, чтобы проверить связь.");
    }
}

function documentLanguage(doc) {
    const methods = doc.language_defined || {};
    const ngrams = methods.by_ngramms_method;
    const alphabet = methods.by_alphabet_method;
    return ngrams && alphabet === ngrams && languages[ngrams] ? ngrams : "other";
}

function excerpt(text, matches) {
    const node = element("p");
    const words = new Set(matches);
    let offset = 0;
    for (const match of text.matchAll(/[\p{L}\p{N}]+/gu)) {
        const word = match[0].normalize("NFC").toLowerCase().replaceAll("ё", "е");
        if (!words.has(word)) continue;
        node.append(text.slice(offset, match.index), element("mark", match[0]));
        offset = match.index + match[0].length;
    }
    node.append(text.slice(offset));
    return node;
}

function makeCard(doc, rank) {
    const card = element("article");
    const meta = element("div", undefined, "meta");
    const ordinal = element("span", String(rank).padStart(2, "0"), "rank");
    meta.append(ordinal, element("span", languages[documentLanguage(doc)] + "  ·  " + doc.server),
                element("span", "Косинус " + doc.similarity.toFixed(4).replace(".", ",")));

    const path = doc.document.replaceAll("\\", "/").split("/");
    const title = element("h3");
    const link = element("a", doc.title || path.at(-1));
    link.href = "http://" + doc.server + "/" + path.map(encodeURIComponent).join("/");
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    title.append(link);

    const matches = Object.keys(doc.weights || {}).filter(word => doc.weights[word] > 0);
    const summary = doc.summarizers || {};
    const methods = doc.language_defined || {};
    const details = element("details");
    details.append(element("summary", "Сводка и совпадения"));
    details.addEventListener("toggle", () => {
        if (!details.open || details.childElementCount > 1) return;
        const sections = [
            ["Источник", doc.document],
            ["Найдены слова", matches.join(", ")],
            ["Ключевые слова", (summary.summarizer_keywords_summary_result || []).join(", ")],
            ["Извлечение предложений", (summary.summarizer_classic_summary || []).join(" ")],
            ["Метод Луна", (summary.summarizer_ml_summary_result || []).join(" ")],
            ["N-граммы", languages[methods.by_ngramms_method]],
            ["Алфавит", languages[methods.by_alphabet_method]],
            ["Нейросеть", languages[methods.by_neural_network_method]]
        ];
        for (const [label, value] of sections) {
            if (!value) continue;
            const row = element("p");
            row.append(element("strong", label + ": "), value);
            details.append(row);
        }
    });
    const mark = element("input");
    mark.type = "checkbox";
    mark.setAttribute("aria-label", "Релевантен: " + link.textContent);
    mark.checked = store.marked.has(doc);
    mark.onchange = () => {
        if (mark.checked) store.marked.add(doc);
        else store.marked.delete(doc);
        metrics();
    };
    const label = element("label");
    label.append(mark, "Релевантен");
    const foot = element("div", undefined, "card-foot");
    foot.append(details, label);
    card.append(meta, title, excerpt(doc.snippet || "", matches), foot);
    return card;
}

// Evaluate the current ranking, never the similarity threshold.
function scores(judgments, total) {
    const hits = [];
    judgments.forEach((relevant, index) => {
        if (relevant) hits.push(index + 1);
    });
    const count = hits.length;
    const precision = count / judgments.length;
    const known = Number.isSafeInteger(total) && total > 0 && total >= count;
    const recall = known ? count / total : null;
    const points = hits.map((rank, i) => (i + 1) / rank);
    const curve = known ? Array.from({length: 11}, (_, step) =>
        points.reduce((best, value, i) => (i + 1) * 10 >= total * step ? Math.max(best, value) : best, 0)
    ) : [];
    return {
        count, precision, recall, curve,
        f1: known ? 2 * count / (judgments.length + total) : null,
        p10: hits.filter(rank => rank <= 10).length / 10,
        r: known ? hits.filter(rank => rank <= total).length / total : null,
        ap: known ? points.reduce((sum, p) => sum + p, 0) / total : null
    };
}

function metrics() {
    get("metrics").hidden = get("judge").hidden = !store.visible.length;
    if (!store.visible.length) return;
    const total = get("total").valueAsNumber;
    const result = scores(store.visible.map(doc => store.marked.has(doc)), total);
    const missing = result.recall === null;
    get("warning").hidden = !missing || !get("total").value;
    get("warning").textContent = "Укажите целое число не меньше " + Math.max(1, result.count) + ".";
    get("scores").replaceChildren();
    for (const [name, value] of [
        ["Отмечено", result.count + " из " + store.visible.length],
        ["Точность", percent(result.precision)], ["Ошибка", percent(1 - result.precision)],
        ["Полнота", percent(result.recall)], ["F1", percent(result.f1)],
        ["P@10", percent(result.p10)], ["R-точность", percent(result.r)],
        ["Средняя точность", percent(result.ap)]
    ]) get("scores").append(element("dt", name), element("dd", value));

    get("graph").hidden = missing;
    get("curve").setAttribute("points", result.curve.map((p, i) => (24 + i * 22.8) + "," + (104 - 96 * p)).join(" "));
}

function showMore() {
    const offset = get("content").childElementCount;
    const batch = store.visible.slice(offset, offset + PAGE_SIZE);
    get("content").append(...batch.map((doc, i) => makeCard(doc, offset + i + 1)));
    const remaining = store.visible.length - offset - batch.length;
    get("more").hidden = !remaining;
    get("more").textContent = "Показать ещё " + Math.min(PAGE_SIZE, remaining) + " из " + remaining;
}

function drawDistribution() {
    const bars = get("bars");
    bars.replaceChildren();
    const top = store.visible.slice(0, 32);
    if (!top.length) return;
    const peak = top[0].similarity || 1;
    get("distribution-title").textContent = top.length > 1 ? "Сходство по рангу · топ-" + top.length : "Совпадение слов";
    get("distribution").hidden = top.length < 2;
    const step = 280 / top.length;
    const labelled = top.length <= 5;
    bars.setAttribute("viewBox", labelled ? "0 0 280 59" : "0 0 280 42");
    top.forEach((doc, rank) => {
        const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
        const width = Math.min(38, step * .78);
        const height = Math.max(1, doc.similarity / peak * 40);
        rect.setAttribute("x", (rank + .5) * step - width / 2);
        rect.setAttribute("y", 41 - height);
        rect.setAttribute("width", width);
        rect.setAttribute("height", height);
        rect.setAttribute("rx", 2);
        bars.append(rect);
        if (labelled) {
            const text = document.createElementNS("http://www.w3.org/2000/svg", "text");
            text.textContent = doc.similarity.toFixed(4).replace(".", ",");
            text.setAttribute("x", (rank + .5) * step);
            text.setAttribute("y", 56);
            text.setAttribute("text-anchor", "middle");
            bars.append(text);
        }
    });
}

function render() {
    const language = get("language").value;
    store.visible = store.documents.filter(doc => !language || documentLanguage(doc) === language);
    get("filter").hidden = !store.documents.length;
    get("heading").textContent = store.visible.length ? "Найдено: " + store.visible.length :
        (language ? "Для этого языка нет результатов" : "Совпадений не найдено");
    get("content").replaceChildren();
    showMore();
    drawDistribution();
    get("total").value = store.totals.get(language) || "";
    metrics();
}

async function search() {
    const query = get("search_input").value.trim();
    if (!/[\p{L}\p{N}]/u.test(query)) return notice("Введите хотя бы одно слово или число.");
    if (store.request) store.request.abort();
    const controller = new AbortController();
    store.request = controller;
    store.marked.clear();
    store.totals.clear();
    get("guide").hidden = true;
    store.documents = [];
    get("language").value = "";
    render();
    get("heading").textContent = "Ищем…";
    notice();
    const params = new URLSearchParams({request_content: query, mode: get("all").checked ? "all" : "any"});
    try {
        const response = await fetch("/search?" + params, {signal: controller.signal});
        const data = await response.json();
        if (controller !== store.request) return;
        if (!updateStatus(response)) notice("Ответили не все узлы. Результаты могут быть неполными.");
        if (!response.ok) throw new Error();
        store.documents = data;
        render();
    } catch {
        if (controller !== store.request) return;
        get("heading").textContent = "Поиск недоступен";
        notice("Проверьте подключение к микросерверам и повторите запрос.");
    }
}

get("search_form").onsubmit = event => {
    event.preventDefault();
    search();
};
get("all").onchange = () => {
    if (get("search_input").value.trim()) search();
};
get("total").oninput = () => {
    store.totals.set(get("language").value, get("total").value);
    metrics();
};
get("more").onclick = () => {
    const offset = get("content").childElementCount;
    showMore();
    get("content").children[offset]?.querySelector("a")?.focus();
};
document.addEventListener("keydown", event => {
    if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey &&
        !event.target.matches("input,select,textarea")) {
        event.preventDefault();
        get("search_input").focus();
    }
});
get("language").onchange = render;
get("status").onclick = checkIndex;
for (const button of get("examples").querySelectorAll("button")) {
    button.onclick = () => {
        get("search_input").value = button.textContent;
        search();
    };
}

// Do not request microphone access on startup or restart it in a loop.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Recognition) {
    const voice = get("voice");
    voice.hidden = false;
    voice.onclick = () => {
        const recognition = new Recognition();
        recognition.lang = "ru-RU";
        recognition.onresult = event => {
            const phrase = event.results[0][0].transcript.trim();
            if (/^очист(и|ить|ь)[.!]?$/i.test(phrase)) {
                get("search_input").value = "";
                store.request?.abort();
                store.request = null;
                store.documents = [];
                render();
                get("guide").hidden = false;
                get("heading").textContent = "Как искать";
                return;
            }
            const total = phrase.match(/^(?:количество )?релевантных документов(?: в базе)?\s+(\d+)/i);
            if (total || /^(метрики|пересчитать|построить метрики)[.!]?$/i.test(phrase)) {
                if (total) get("total").value = total[1];
                metrics();
                get("metrics").scrollIntoView();
                return;
            }
            get("search_input").value = phrase.replace(/^(найди|найти|поиск|искать)\s+/i, "");
            search();
        };
        recognition.onerror = () => notice("Голосовой ввод недоступен. Введите запрос с клавиатуры.");
        recognition.onend = () => { voice.disabled = false; voice.setAttribute("aria-label", "Голосовой запрос"); };
        try {
            recognition.start();
            voice.setAttribute("aria-label", "Слушаю…");
            voice.disabled = true;
        } catch {
            recognition.onerror();
        }
    };
}
checkIndex();
