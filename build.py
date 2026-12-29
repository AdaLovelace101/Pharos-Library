"""Builds the website in _site/ from books/ (EPUB and PDF) plus catalog.csv."""
import csv, json, os, posixpath, re, shutil, zipfile
from pathlib import Path
from urllib.parse import quote, unquote
import xml.etree.ElementTree as ET

DC = "{http://purl.org/dc/elements/1.1/}"
OUT = Path("_site")
FIELDS = ["id", "type", "title", "author", "year", "shelf", "tags", "call_number", "description", "video"]

# Shelf name, Dewey-style class, words in a book's subjects that put it there (first match wins)
SHELVES = [
    ("Children's", "J", r"children|juvenile|fairy tales"),
    ("Science Fiction & Fantasy", "813.08", r"science fiction|fantasy"),
    ("Mystery & Detective", "808.83", r"detective|mystery|crime"),
    ("Adventure", "808.87", r"adventure|sea stories|western"),
    ("Poetry & Drama", "808.8", r"poetry|drama|plays"),
    ("History & Biography", "900", r"history --|biography|autobiographies"),
    ("Science & Nature", "500", r"natural history|science\b|evolution|physics"),
    ("Fiction", "823", r"fiction|stories|novel"),
]

def guess_shelf(subjects):
    text = " ".join(subjects).lower()
    return next((name for name, _, words in SHELVES if re.search(words, text)), "General")

def call_number(shelf, author):
    number = {name: n for name, n, _ in SHELVES}.get(shelf, {"Survival & Skills": "613.69", "Movies": "791.43"}.get(shelf, "000"))
    first = author.split(",")[0].split()
    return f"{number} {(first[-1] if first else 'UNK')[:3].upper()}"

def read_epub(path, book, number):
    with zipfile.ZipFile(path) as z:
        opf = ET.fromstring(z.read("META-INF/container.xml")).find(".//{*}rootfile").get("full-path")
        root = ET.fromstring(z.read(opf))
        get = lambda t: [e.text.strip() for e in root.iter(DC + t) if e.text and e.text.strip()]
        book["title"] = (get("title") or [path.stem])[0]
        book["author"] = ", ".join(get("creator")) or "Unknown"
        book["subjects"] = get("subject")
        book["description"] = re.sub(r"<[^>]+>", "", (get("description") or [""])[0])[:600]
        book["rights"] = (get("rights") or ["Rights not checked"])[0]
        wanted = next((m.get("content") for m in root.findall(".//{*}meta") if m.get("name") == "cover"), None)
        for item in root.findall(".//{*}manifest/{*}item"):
            if "cover-image" in item.get("properties", "") or item.get("id") == wanted:
                ext = {"image/jpeg": ".jpg", "image/png": ".png"}.get(item.get("media-type"))
                if ext:
                    name = posixpath.normpath(posixpath.join(posixpath.dirname(opf), unquote(item.get("href"))))
                    data = z.read(name)
                    book["cover"] = f"covers/{number}{ext}"
                    (OUT / book["cover"]).write_bytes(data)
                    break

def main():
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "covers").mkdir(parents=True)
    rows = []
    if Path("catalog.csv").exists():
        with open("catalog.csv", encoding="utf-8-sig", newline="") as f:
            rows = [{k: (r.get(k) or "").strip() for k in FIELDS} for r in csv.DictReader(f) if (r.get("id") or "").strip()]
    catalog = {r["id"]: r for r in rows}

    books, seen = [], set()
    files = sorted(p for p in Path("books").rglob("*") if p.suffix.lower() in (".epub", ".pdf"))
    for number, path in enumerate(files):
        key = path.stem
        if key in seen:
            key = path.with_suffix("").relative_to("books").as_posix()
        book = {"id": key, "type": "book", "format": path.suffix[1:].lower(), "title": path.stem.replace("-", " ").title(),
                "author": "Unknown", "subjects": [], "description": "", "rights": "Rights not checked",
                "cover": "", "file": quote(path.as_posix())}
        try:
            if book["format"] == "epub":
                read_epub(path, book, number)
        except Exception as error:
            print(f"Skipped {path}: {error}")
            continue
        target = OUT / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, target)
        seen.add(key)
        if "survival" in (part.lower() for part in path.parts[1:-1]):
            book["shelf"] = "Survival & Skills"
        else:
            book["shelf"] = guess_shelf(book["subjects"])
        books.append(book)

    for row in rows:    # movies live only in the catalog
        if row["type"] == "movie" and re.fullmatch(r"[\w.\-]+", row["video"]):
            books.append({"id": row["id"], "type": "movie", "title": row["id"], "author": "Unknown", "shelf": "Movies",
                          "subjects": [], "description": "", "rights": "Streamed from the Internet Archive",
                          "cover": f"https://archive.org/services/img/{row['video']}", "video": row["video"]})

    for book in books:  # anything filled in on the catalog wins over what was in the file
        row = catalog.get(book["id"], {})
        for field in ("title", "author", "year", "shelf", "description", "call_number"):
            if row.get(field):
                book[field] = row[field]
        tags = [t.strip() for t in row.get("tags", "").split(";") if t.strip()]
        book["tags"] = tags or list(dict.fromkeys(s.split(" -- ")[0] for s in book["subjects"]))
        book.setdefault("year", "")
        if not book.get("call_number"):
            book["call_number"] = call_number(book["shelf"], book["author"])

    books.sort(key=lambda b: b["title"].lower())
    (OUT / "books.json").write_text(json.dumps(books), encoding="utf-8")
    (OUT / "catalog.json").write_text(json.dumps(rows), encoding="utf-8")
    for page in ("index.html", "read.html", "watch.html", "librarian.html", "style.css", "pharos-logo.svg"):
        shutil.copy(page, OUT / page)
    if os.environ.get("GITHUB_ACTIONS"):   # the public site gets no Librarian's desk
        (OUT / "librarian.html").unlink()
        home = OUT / "index.html"
        link = r'\s*(&middot;)?\s*<a href="librarian\.html">[^<]*</a>'
        home.write_text(re.sub(link, "", home.read_text(encoding="utf-8")), encoding="utf-8")
    if Path("audio.json").exists():
        shutil.copy("audio.json", OUT / "audio.json")
    print(f"Built site with {sum(b['type'] == 'book' for b in books)} books and {sum(b['type'] == 'movie' for b in books)} movies")

if __name__ == "__main__":
    main()
