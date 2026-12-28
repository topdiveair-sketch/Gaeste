#!/usr/bin/env python3
"""Independent, fail-closed newspaper backup using public primary sources.

No LLM, API key, paid service or date-only rollover. An existing editorial
edition for today takes priority. Unverifiable Heurigen are omitted and
explicitly marked; critical calendar and route sources still fail closed.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
VIENNA = ZoneInfo("Europe/Vienna")
MONTHS = "Jänner Februar März April Mai Juni Juli August September Oktober November Dezember".split()
MONTH_NUMBERS = {name.casefold(): i + 1 for i, name in enumerate(MONTHS)}
MONTH_NUMBERS.update({"januar": 1, "mär": 3, "mrz": 3})
WEEKDAYS = "Montag Dienstag Mittwoch Donnerstag Freitag Samstag Sonntag".split()
SOURCES = {
    "aggsbach": "https://www.aggsbach.gv.at/system/web/veranstaltung.aspx",
    "spitz": "https://www.spitz-wachau.at/system/web/veranstaltung.aspx",
    "kropf": "https://www.weinbau-kropf.at/",
    "denk": "https://heurigenkalender.niederoesterreich.at/163245/heuriger-weingartlerei-denk-petra",
    "trail": "https://www.donau.com/touren/welterbesteig-wachau-umleitung-03-weissenkirchen-spitz",
    "cycle": "https://www.donau.com/touren/donauradweg-etappe-5-nordufer-emmersdorf-krems",
}


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if not self.hidden:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def text(html):
    parser = Text()
    parser.feed(html)
    return " ".join("".join(parser.parts).split())


def class_html(html, name):
    pattern = r'<(span|div)\b[^>]*\bclass=["\'][^"\']*\b' + re.escape(name) + r'\b[^"\']*["\'][^>]*>(.*?)</\1>'
    match = re.search(pattern, html, re.S | re.I)
    return match.group(2) if match else ""


def link(html, base):
    match = re.search(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.S | re.I)
    if not match:
        raise ValueError("Missing event link")
    url = urljoin(base, unescape(match.group(1)))
    if urlparse(url).scheme != "https" or urlparse(url).netloc != urlparse(base).netloc:
        raise ValueError("Unexpected event link origin")
    return text(match.group(2)), url


def calendar_events(html, place, base, today):
    """Two observed RIS layouts; dates are parsed from the event row itself."""
    if "gefundene Veranstaltungen" not in html:
        raise ValueError(f"Calendar layout changed: {place}")
    found, result = 0, []
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', html, re.S | re.I):
        cells = re.findall(r'<td\b[^>]*>(.*?)</td>', row, re.S | re.I)
        if len(cells) < 2:
            continue
        heading = class_html(row, "va_list_bez")
        if heading:
            day = text(class_html(row, "va_list_day"))
            month = text(class_html(row, "va_list_month")).casefold()
            year = text(class_html(row, "va_list_year"))
            # Do not silently interpret a complex series as a single day.
            if len(re.findall(r'class=["\']va_list_day["\']', row)) != 1:
                continue
            when = date(int(year), MONTH_NUMBERS[month], int(day))
            title, url = link(heading, base)
            hours = text(class_html(row, "va_list_time"))
            venue = text(class_html(row, "va_list_veranstaltungsort")).removeprefix("Veranstaltungsort").strip()
        else:
            raw_date = text(cells[0])
            if not re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', raw_date):
                continue
            when = datetime.strptime(raw_date, "%d.%m.%Y").date()
            title, url = link(cells[1], base)
            hours, venue = "", text(cells[2]) if len(cells) > 2 else ""
        found += 1
        if not today <= when <= today + timedelta(days=7):
            continue
        if re.search(r'abgesagt|entfällt|entfaellt', text(row), re.I):
            continue
        result.append({"date": when.strftime("%d.%m.%Y") + (", " + hours if hours else ""),
                       "place": place, "title": title, "note": venue or "Uhrzeit und Veranstaltungsort bitte auf der Gemeindeseite prüfen.", "url": url})
    # A formerly populated table with no recognized dates is an extraction error.
    if not found and not re.search(r'keine Veranstaltungen|keine Einträge', text(html), re.I):
        raise ValueError(f"No dated calendar rows recognized: {place}")
    return result


def month_number(value):
    key = value.strip(". ").casefold()
    matches = {v for k, v in MONTH_NUMBERS.items() if k.startswith(key)}
    if len(matches) != 1:
        raise ValueError("Ambiguous month: " + value)
    return matches.pop()


def kropf_heurigen(html, today):
    visible = text(html)
    at = visible.find("Heurigen")
    section = visible[at:at + 500] if at >= 0 else ""
    match = re.search(r'(\d{1,2})\.\s*([A-Za-zÄÖÜäöü]+)\.?\s+bis\s+(\d{1,2})\.\s*([A-Za-zÄÖÜäöü]+)\.?\s+(\d{4})', section)
    if not match:
        raise ValueError("Kropf opening period not recognized")
    d1, m1, d2, m2, year = match.groups()
    end = date(int(year), month_number(m2), int(d2))
    start = date(end.year - (month_number(m1) > end.month), month_number(m1), int(d1))
    hours = re.search(r'täglich\s+ab\s+(\d{1,2}(?::\d{2})?)\s+Uhr', section, re.I)
    rest = re.search(r'(Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag)\s+Ruhetag', section, re.I)
    if not hours or not rest:
        raise ValueError("Kropf daily/rest-day hours not recognized")
    if not start <= today <= end or WEEKDAYS[today.weekday()].casefold() == rest.group(1).casefold():
        return []
    return [{"name": "Weinterrasse Kropf", "place": "Weißenkirchen", "period": f"{start:%d.%m.%Y}–{end:%d.%m.%Y}",
             "hours": f"Ab {hours.group(1)} Uhr; {rest.group(1)} Ruhetag. Kurzfristige Änderungen möglich.",
             "url": SOURCES["kropf"], "phone": "+43 664 4705577"}]


def denk_heurigen(html, today):
    # Read all visible schedule entries, rather than only the first JSON-LD period.
    entries = re.findall(r'<a\b[^>]*class=["\']date["\'][^>]*>(.*?)</a>', html, re.S)
    if not entries:
        raise ValueError("Denk schedule layout changed")
    result = []
    pattern = r'(\d{1,2})\.\s*(?:([A-Za-zÄÖÜäöü]+)\.?\s*)?[-–]\s*(\d{1,2})\.\s*([A-Za-zÄÖÜäöü]+)\.?\s+(\d{4}),\s*täglich:\s*(\d{1,2}:\d{2})\s*Uhr'
    for entry in entries:
        match = re.fullmatch(pattern, text(entry))
        if not match:
            raise ValueError("Denk opening period not recognized")
        d1, m1, d2, m2, year, hours = match.groups()
        end = date(int(year), month_number(m2), int(d2))
        start_month = month_number(m1) if m1 else end.month
        start = date(end.year - (start_month > end.month), start_month, int(d1))
        if start <= today <= end:
            result.append({"name": "Weingartlerei Denk Petra", "place": "Wösendorf", "period": f"{start:%d.%m.%Y}–{end:%d.%m.%Y}",
                           "hours": f"Täglich ab {hours} Uhr laut Heurigenkalender; kurzfristige Änderungen möglich.",
                           "url": SOURCES["denk"], "phone": "+43 660 1492957"})
    return result


def outdoor(sources):
    trail = text(sources["trail"])
    cycle = text(sources["cycle"])
    if "Welterbesteig" not in trail or "Donauradweg" not in cycle:
        raise ValueError("Route source layout changed")
    warning = "Der aktuelle Wegstatus ist nicht eindeutig aus der Quelle ableitbar. Eine frühere Sperre gilt dadurch nicht als aufgehoben; örtliche Hinweise beachten."
    if re.search(r'Atzberg.*?bis auf Weiteres.*?gesperrt', trail, re.I):
        warning = "Die offizielle Tourenseite meldet Etappe 3 zwischen St. Michael und Spitz am Atzberg weiterhin als gesperrt. Beschilderte Umleitung über Wösendorf und St. Michael beachten."
    cycle_warning = "Der aktuelle Sperrstatus in Weißenkirchen ist nicht eindeutig bestätigt. Vor der Fahrt offizielle Hinweise und Beschilderung prüfen."
    if "27. Oktober 2026" in cycle and "Totalsperre" in cycle:
        cycle_warning = "Die offizielle Tourenseite nennt eine ab 27. Oktober 2026 vorgesehene Totalsperre in Weißenkirchen. Tatsächlicher Beginn und Ende sind dort nicht bestätigt; Beschilderung beachten."
    return [{"title": "Welterbesteig Etappe 3", "text": warning, "links": [{"label": "Offizielle Wegmeldung", "url": SOURCES["trail"]}]},
            {"title": "Donauradweg Weißenkirchen", "text": cycle_warning, "links": [{"label": "Offizielle Tourenseite", "url": SOURCES["cycle"]}]},
            {"title": "Bus, Bahn, Fähren und B3", "text": "Die automatische Ausgabe bestätigt keine einzelnen Abfahrten oder die aktuelle Betriebslage von B3, Fähren und Schifffahrt. Bitte vor dem Aufbruch beim Betreiber prüfen.",
             "links": [{"label": "VOR Fahrplanauskunft", "url": "https://www.vor.at/"}, {"label": "Wachaubahn", "url": "https://www.wachaubahn.at/fahrplan-advent"}]}]


def build(sources, now):
    today = now.astimezone(VIENNA).date()
    events = calendar_events(sources["aggsbach"], "Aggsbach Markt", SOURCES["aggsbach"], today)
    events += calendar_events(sources["spitz"], "Spitz", SOURCES["spitz"], today)
    events.sort(key=lambda item: (datetime.strptime(item["date"][:10], "%d.%m.%Y"), item["place"], item["date"]))
    heurigen, unavailable_heurigen = [], []
    for key, name, parse in (("kropf", "Weinterrasse Kropf", kropf_heurigen),
                              ("denk", "Weingartlerei Denk Petra", denk_heurigen)):
        try:
            if key not in sources:
                raise ValueError("Source unavailable")
            heurigen.extend(parse(sources[key], today))
        except (ValueError, KeyError) as exc:
            print(f"Warning: {name}: {exc}")
            unavailable_heurigen.append({"name": name, "url": SOURCES[key]})
    routes = outdoor(sources)
    todays = [item for item in events if item["date"].startswith(today.strftime("%d.%m.%Y"))]
    important = [{"title": item["title"], "text": f'{item["place"]} · {item["date"]}. {item["note"]}', "source": item["url"], "sourceLabel": "Gemeindekalender"} for item in todays[:3]]
    important.insert(0, {"title": "Hinweis zum Welterbesteig", "text": routes[0]["text"], "source": SOURCES["trail"], "sourceLabel": "Donau Niederösterreich"})
    if unavailable_heurigen:
        important.extend({"title": item["name"] + " – Öffnungszeiten ungeprüft",
                          "text": "Die Quelle war nicht erreichbar oder ihre Öffnungszeiten nicht eindeutig auswertbar. Kein Öffnungsstatus bestätigt; bitte direkt nachfragen.",
                          "source": item["url"], "sourceLabel": "Originalquelle"}
                         for item in unavailable_heurigen)
    return {"editionDate": today.isoformat(), "editionLabel": f"{WEEKDAYS[today.weekday()]}, {today.day}. {MONTHS[today.month - 1]} {today.year}",
            "intro": "Grüß euch, ich bin Pia! Hier ist die automatisch geprüfte Tagesausgabe: Termine aus Aggsbach Markt und Spitz, Heurigenzeiten soweit eindeutig bestätigt sowie offizielle Wegehinweise.",
            "important": important, "outdoor": routes, "events": events, "heurigen": heurigen, "openingSoon": [],
            "piaTip": "Prüft vor dem Aufbruch die verlinkte Originalmeldung und plant im Dezember genug Zeit bis zum Einbruch der Dunkelheit ein.",
            "goodToKnow": ["Automatische Quellenprüfung am " + today.strftime("%d.%m.%Y") + "; keine telefonische Bestätigung. Liste nicht vollständig.",
                          "Erfasst werden die Gemeindekalender Aggsbach und Spitz, die Betriebe Kropf und Denk sowie zwei Tourenseiten von Donau Niederösterreich. Weitere Orte und neue Heurigenbetriebe sind damit nicht vollständig abgedeckt.",
                          "Die automatische Prüfung ergänzt die redaktionelle Recherche. Abgelaufene Termine und bestätigte Ruhetage werden ausgesondert; Wetter wird live geladen."]
                         + (["Nicht bestätigte Öffnungszeiten: " + ", ".join(item["name"] for item in unavailable_heurigen) + ". Diese Betriebe werden nicht als geöffnet angezeigt."] if unavailable_heurigen else []),
            "unverifiedHeurigen": unavailable_heurigen,
            "updateMethod": "official-source-backup", "sourceCheckedAt": now.isoformat()}


def fetch_source(item):
    key, url = item
    error = None
    for _ in range(2):
        try:
            request = Request(url, headers={"User-Agent": "Zuhause-am-Bach-Gaestezeitung/1.0", "Cache-Control": "no-cache"})
            with urlopen(request, timeout=25) as response:
                if response.status != 200 or "html" not in response.headers.get("Content-Type", ""):
                    raise ValueError("Unexpected source response")
                return key, response.read(2_000_000).decode("utf-8-sig")
        except Exception as exc:
            error = exc
    raise RuntimeError(f"Source unavailable: {key}: {error}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fetch and validate without modifying any file")
    parser.add_argument("--output", type=Path, default=ROOT / "tratsch-und-glatsch.json")
    args = parser.parse_args()
    now = datetime.now(VIENNA)
    # Optional Heurigen failures must not suppress the rest of the new edition.
    # Critical sources retain the existing fail-closed behavior.
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {key: pool.submit(fetch_source, (key, url)) for key, url in SOURCES.items()}
        sources = {}
        for key, future in futures.items():
            try:
                source_key, html = future.result()
                sources[source_key] = html
            except Exception as exc:
                if key not in ("kropf", "denk"):
                    raise
                print(f"Warning: optional source {key} unavailable: {exc}")
    edition = build(sources, now)
    print(json.dumps({"date": edition["editionDate"], "events": len(edition["events"]), "heurigen": len(edition["heurigen"]), "sources": len(sources)}, ensure_ascii=False))
    if args.check:
        return
    if args.output.exists():
        existing = json.loads(args.output.read_text(encoding="utf-8"))
        if existing.get("editionDate") == edition["editionDate"]:
            print("Today's edition preserved; source check succeeded.")
            return
        if existing.get("editionDate", "") > edition["editionDate"]:
            raise ValueError("Refusing to overwrite a newer edition")
    temporary = args.output.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(edition, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print("Verified edition written: " + edition["editionDate"])


if __name__ == "__main__":
    main()
