"""Downloads the books in list.csv from a Project Gutenberg mirror into books/."""
import csv, re, time, unicodedata, urllib.request, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

CATALOG_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv"
MIRRORS = ["https://gutenberg.pglaf.org/cache/epub/{0}/pg{0}.epub",
           "https://aleph.gutenberg.org/cache/epub/{0}/pg{0}.epub"]
BATCH = 500     # new books per run
TOPICS = ["science fiction", "detective", "adventure", "gothic", "children", "fantasy"]
PAUSE = 2       # seconds between downloads, to be polite
# Outdoor and homestead skills, by Gutenberg book number. They go on the Survival shelf.
SURVIVAL = [34607, 24579, 28255, 44215, 29558, 14759, 17093, 34773, 13510, 30983,
            7123, 9550, 46052, 24583, 54138, 55705, 73671]

def plain(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())

def short(title):
    key = plain(re.split(r"[:;\r\n]", title)[0])
    return re.sub(r"^(the|a|an) | complete$", "", key)

def download(url, path):
    request = urllib.request.Request(url, headers={"User-Agent": "PharosLibrary/1.0"})
    part = path.with_suffix(".part")
    with urllib.request.urlopen(request, timeout=30) as response:
        part.write_bytes(response.read())
    part.replace(path)

def titles_on_disk():
    """Titles you already have, whatever the files are called (Calibre names included)."""
    found = set()
    for path in Path("books").rglob("*.epub"):
        try:
            with zipfile.ZipFile(path) as z:
                opf = ET.fromstring(z.read("META-INF/container.xml")).find(".//{*}rootfile").get("full-path")
                title = ET.fromstring(z.read(opf)).find(".//{http://purl.org/dc/elements/1.1/}title")
                found.add(short(title.text))
        except Exception:
            print(f"Warning: {path} is not a working EPUB. Delete it.")
    return found

def main():
    Path("books").mkdir(exist_ok=True)
    catalog = Path("pg_catalog.csv")
    if not catalog.exists():
        print("Getting the Gutenberg catalog...")
        download(CATALOG_URL, catalog)

    print("Reading the catalog...")
    index, extras, total, by_number = {}, [], 0, {}
    with catalog.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            total += 1
            by_number[row["Text#"]] = row
            if row["Type"] == "Text" and row["Language"] == "en":
                index.setdefault(short(row["Title"]), []).append(row)
                shelves = (row.get("Bookshelves", "") + " " + row.get("Subjects", "")).lower()
                if any(topic in shelves for topic in TOPICS):
                    extras.append(row)

    print(f"Catalog has {total} entries.")
    if total < 50000:
        print("It looks incomplete. Delete pg_catalog.csv and run this again.")
        if total < 1:
            return

    added, missing, failures = 0, [], 0
    def wanted():
        """Survival books, then your list, then more books that match TOPICS."""
        listed = set()
        for number in SURVIVAL:
            row = by_number.get(str(number))
            if row:
                listed.add(row["Text#"])
                title = " ".join(row["Title"].split())
                slug = plain(re.split(r"[:;\r\n]", row["Title"])[0]).replace(" ", "-")[:60]
                yield title, f"survival/{slug}-{number}.epub", row
        with open("list.csv", encoding="utf-8-sig", newline="") as f:
            for want in csv.DictReader(f):
                title, author = (want["Title"] or "").strip(), (want["Author"] or "").strip()
                if not title or not author:
                    continue
                surname = (plain(author).split() or [""])[-1]
                match = next((r for r in index.get(short(title), [])
                              if surname in plain(r["Authors"]).split()
                              or author in ("Unknown", "Various")), None)
                if match:
                    listed.add(match["Text#"])
                else:
                    missing.append(title)
                    continue
                yield title, plain(title).replace(" ", "-") + ".epub", match
        for row in extras:
            if row["Text#"] not in listed:
                title = " ".join(row["Title"].split())
                slug = plain(re.split(r"[:;\r\n]", row["Title"])[0]).replace(" ", "-")[:60]
                yield title, f"{slug}-{row['Text#']}.epub", row

    have = titles_on_disk()
    for title, name, match in wanted():
        if added >= BATCH:
            break
        path = Path("books") / name
        if path.exists() or short(title) in have:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {title}...")
        for mirror in MIRRORS:
            try:
                download(mirror.format(int(match["Text#"])), path)
                if not zipfile.is_zipfile(path):
                    path.unlink()
                    raise ValueError("not an EPUB")
                added, failures = added + 1, 0
                print(f"  Added (#{match['Text#']})")
                break
            except Exception as error:
                print(f"  Failed: {error}")
        else:
            missing.append(title)
            failures += 1
            if failures >= 3:
                print("\nThree books in a row failed, so I stopped. Check your connection.")
                break
        time.sleep(PAUSE)

    print(f"\n{added} new book(s).")
    if missing:
        print("Get these by hand:", "; ".join(missing))

if __name__ == "__main__":
    main()
