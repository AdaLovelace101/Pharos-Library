"""Reads every EPUB in books/ and builds the finished website in _site/."""
import json, posixpath, shutil, zipfile
from pathlib import Path
from urllib.parse import unquote
import xml.etree.ElementTree as ET

DC = "{http://purl.org/dc/elements/1.1/}"
OUT = Path("_site")
shutil.rmtree(OUT, ignore_errors=True)
(OUT / "books").mkdir(parents=True)
(OUT / "covers").mkdir()

def read(path, number):
    with zipfile.ZipFile(path) as z:
        opf = ET.fromstring(z.read("META-INF/container.xml")).find(".//{*}rootfile").get("full-path")
        root = ET.fromstring(z.read(opf))
        get = lambda t: [e.text.strip() for e in root.iter(DC + t) if e.text]
        book = {"id": path.stem, "title": (get("title") or [path.stem])[0],
                "author": ", ".join(get("creator")) or "Unknown",
                "subjects": get("subject"), "rights": (get("rights") or ["Rights not checked"])[0],
                "file": f"books/{path.name}", "cover": ""}
        items = root.findall(".//{*}manifest/{*}item")
        wanted = next((m.get("content") for m in root.findall(".//{*}meta") if m.get("name") == "cover"), None)
        for item in items:
            if "cover-image" in item.get("properties", "") or item.get("id") == wanted:
                ext = {"image/jpeg": ".jpg", "image/png": ".png"}.get(item.get("media-type"))
                if ext:
                    name = posixpath.normpath(posixpath.join(posixpath.dirname(opf), unquote(item.get("href"))))
                    book["cover"] = f"covers/{number}{ext}"
                    (OUT / book["cover"]).write_bytes(z.read(name))
                    break
        return book

books = []
for number, path in enumerate(sorted(Path("books").glob("*.epub"))):
    try:
        books.append(read(path, number))
        shutil.copy(path, OUT / "books" / path.name)
    except Exception as error:
        print(f"Skipped {path}: {error}")

books.sort(key=lambda b: b["title"].lower())
(OUT / "books.json").write_text(json.dumps(books))
for page in ("index.html", "read.html"):
    shutil.copy(page, OUT / page)
print(f"Built site with {len(books)} books")
