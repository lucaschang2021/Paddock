"""Build the bundled city directory from GeoNames dump files (CC BY 4.0).

Download cities1000.zip, alternateNamesV2.zip, admin1CodesASCII.txt and
countryInfo.txt from https://download.geonames.org/export/dump/ and pass their
paths in that order, followed by the output .sqlite path.
"""
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from zipfile import ZipFile


def rows(archive, filename):
    with ZipFile(archive) as zipped, zipped.open(filename) as stream:
        for line in stream:
            yield line.decode("utf-8").rstrip("\r\n").split("\t")


def key(name):
    if len(name) > 2 and name.endswith("市"):
        name = name[:-1]
    return "".join(c for c in unicodedata.normalize("NFD", name.lower())
                   if not unicodedata.combining(c))


def build(cities_zip, aliases_zip, admin_file, country_file, output):
    countries = {}
    for line in Path(country_file).read_text("utf-8").splitlines():
        if line and not line.startswith("#"):
            code, iso3, _, _, name, *_ = line.split("\t")
            if code not in {"AN", "CS"}:  # retired ISO codes
                countries[code] = (code, iso3, name)
    admin = dict(line.split("\t")[:2] for line in Path(admin_file).read_text("utf-8").splitlines())
    cities = {r[0]: r for r in rows(cities_zip, "cities1000.txt") if r[8] in countries}
    aliases = {}
    for row in rows(aliases_zip, "alternateNamesV2.txt"):
        _, city, lang, name, preferred, short, colloquial, historic, *_ = row
        if city not in cities or lang not in {"en", "zh", "zh-CN", "zh-Hans"} or historic or colloquial:
            continue
        group = "en" if lang == "en" else "zh"
        score = (lang in {"zh-CN", "zh-Hans"}, bool(preferred), not short, -len(name))
        if (city, group) not in aliases or score > aliases[city, group][0]:
            aliases[city, group] = (score, name)

    records = []
    global_counts, country_counts = Counter(), Counter()
    for city, r in cities.items():
        country = r[8]
        names = (r[1], aliases.get((city, "en"), (None, r[2]))[1],
                 aliases.get((city, "zh"), (None, ""))[1])
        keys = {key(name) for name in names if name}
        global_counts.update(keys)
        country_counts.update((country, k) for k in keys)
        records.append((int(city), country, *names, admin.get(country + "." + r[10], ""),
                        int(r[14] or 0)))

    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(".building")
    with sqlite3.connect(temp) as db:
        db.executescript("""
            DROP TABLE IF EXISTS country;
            DROP TABLE IF EXISTS city;
            CREATE TABLE country(code TEXT PRIMARY KEY, iso3 TEXT, english TEXT);
            CREATE TABLE city(id INTEGER PRIMARY KEY, country TEXT, local TEXT, english TEXT,
                              chinese TEXT, subdivision TEXT, population INTEGER,
                              country_mask INTEGER, global_mask INTEGER);
        """)
        db.executemany("INSERT INTO country VALUES (?,?,?)", sorted(countries.values()))
        for record in records:
            names = [key(name) for name in record[2:5]]
            country_mask = sum(1 << i for i, k in enumerate(names) if country_counts[record[1], k] == 1)
            global_mask = sum(1 << i for i, k in enumerate(names) if global_counts[k] == 1)
            db.execute("INSERT INTO city VALUES (?,?,?,?,?,?,?,?,?)", (*record, country_mask, global_mask))
        db.execute("CREATE INDEX by_country ON city(country, population DESC, id)")
    db.close()
    temp.replace(target)
    print(f"{len(countries)} countries and territories, {len(records)} populated places")


if __name__ == "__main__":
    build(*sys.argv[1:])
