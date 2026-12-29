"""Finds free LibriVox recordings for the books in books/ and saves the matches to audio.json.

Run it after fetch_books.py, and again whenever you add or rename books:  py fetch_audio.py
"""
import json, re, time, urllib.error, urllib.request, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from fetch_books import plain, short

API = "https://librivox.org/api/feed/audiobooks?format=json&extended=1&limit={}&offset={}"
PAGE = 200
DC = "{http://purl.org/dc/elements/1.1/}"

def key(title):
    return short(re.sub(r"\(.*?\)|\[.*?\]", "", title or "").strip())

def my_books():
    """(path, title key, words in the author's name) for every EPUB."""
    for path in sorted(Path("books").rglob("*.epub")):
        try:
            with zipfile.ZipFile(path) as z:
                opf = ET.fromstring(z.read("META-INF/container.xml")).find(".//{*}rootfile").get("full-path")
                root = ET.fromstring(z.read(opf))
            title = root.find(f".//{DC}title").text
            authors = " ".join(e.text or "" for e in root.iter(DC + "creator"))
            yield path.as_posix(), key(title), set(plain(authors).split())
        except Exception:
            print(f"Skipped {path}: not a working EPUB")

def page(offset):
    request = urllib.request.Request(API.format(PAGE, offset), headers={"User-Agent": "PharosLibrary/1.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.load(response).get("books", [])
        except urllib.error.HTTPError as error:
            if error.code == 404:      # past the last recording
                return []
            if attempt == 2:
                raise
        except Exception:
            if attempt == 2:
                raise
        time.sleep(10)

def match(mine, recordings, found):
    by_title = {}
    for path, title, words in mine:
        by_title.setdefault(title, []).append((path, words))
    for book in recordings:
        ia = re.search(r"archive\.org/details/([\w.\-]+)", book.get("url_iarchive") or "")
        if not ia or book.get("language") != "English":
            continue
        surnames = {(plain(a.get("last_name") or "").split() or [""])[-1] for a in book.get("authors") or []}
        for path, words in by_title.get(key(book.get("title")), []):
            if surnames & words:
                found.setdefault(path, ia.group(1))   # keep the first recording

def main():
    mine = list(my_books())
    if not mine:
        print("No EPUBs found in books/.")
        return
    print(f"Looking for recordings of {len(mine)} books. This takes several minutes.")
    found, offset = {}, 0
    try:
        while True:
            recordings = page(offset)
            if not recordings:
                break
            match(mine, recordings, found)
            offset += PAGE
            print(f"  checked {offset} recordings, {len(found)} of your books matched")
            time.sleep(1)                             # be polite to LibriVox
    except Exception as error:
        print(f"Stopped early: {error}. Keeping what was found; run again for the rest.")
        old = Path("audio.json")
        if old.exists():
            found = {**json.loads(old.read_text(encoding="utf-8")), **found}
    Path("audio.json").write_text(json.dumps(found, indent=1, sort_keys=True), encoding="utf-8")
    print(f"Saved audio.json with {len(found)} audiobooks.")

if __name__ == "__main__":
    main()
