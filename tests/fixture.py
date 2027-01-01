# -*- coding: utf-8 -*-

# Calibre metadata.db fixture for the smallscope tests. The table schema is
# dumped from a real Calibre library (tests/calibre_schema.sql; tables only,
# no triggers, custom_column tables excluded) so the fork's ORM always finds
# the columns it expects. On top of that: an enumeration reading-status
# column (cc2, like the real library), a bool column (cc5) for the
# upstream-path regression test, and virtual libraries including a vl:
# cross-reference.

import os
import sqlite3

_SCHEMA_SQL = os.path.join(os.path.dirname(__file__), "calibre_schema.sql")

CUSTOM_COLUMNS_SCHEMA = """
CREATE TABLE custom_columns (id INTEGER PRIMARY KEY, label TEXT, name TEXT,
    datatype TEXT, mark_for_delete BOOL DEFAULT 0, editable BOOL DEFAULT 1,
    display TEXT DEFAULT '{}', is_multiple BOOL DEFAULT 0, normalized BOOL);
-- cc2: normalized enumeration (value table + link table), like the real library
CREATE TABLE custom_column_2 (id INTEGER PRIMARY KEY, value TEXT, link TEXT DEFAULT '');
CREATE TABLE books_custom_column_2_link (book INT, value INT);
-- cc5: bool column (direct book/value rows)
CREATE TABLE custom_column_5 (id INTEGER PRIMARY KEY, book INT, value BOOL);
-- cc6 on: one column per remaining datatype, in Calibre's storage shapes
CREATE TABLE custom_column_6 (id INTEGER PRIMARY KEY, value TEXT, link TEXT DEFAULT '');
CREATE TABLE books_custom_column_6_link (id INTEGER PRIMARY KEY, book INT, value INT);
CREATE TABLE custom_column_7 (id INTEGER PRIMARY KEY, book INT, value TIMESTAMP);
CREATE TABLE custom_column_9 (id INTEGER PRIMARY KEY, value INT, link TEXT DEFAULT '');
CREATE TABLE books_custom_column_9_link (id INTEGER PRIMARY KEY, book INT, value INT);
CREATE TABLE custom_column_10 (id INTEGER PRIMARY KEY, value TEXT, link TEXT DEFAULT '');
CREATE TABLE books_custom_column_10_link (id INTEGER PRIMARY KEY, book INT, value INT, extra REAL);
CREATE TABLE custom_column_11 (id INTEGER PRIMARY KEY, book INT, value TEXT);
CREATE TABLE custom_column_12 (id INTEGER PRIMARY KEY, book INT, value INT);
"""

# (id, label, name, datatype, is_multiple, normalized, display)
DETAIL_COLUMNS = [
    (6, "translators", "Translators", "text", 1, 1, {}),
    (7, "date_read", "Date read", "datetime", 0, 0, {}),
    (
        8,
        "lcc",
        "LCC",
        "composite",
        0,
        0,
        {"composite_template": "{identifiers:select(lcc)}"},
    ),
    (9, "stars", "Stars", "rating", 0, 1, {}),
    (10, "cycle", "Cycle", "series", 0, 1, {}),
    (11, "notes", "Notes", "comments", 0, 0, {}),
    (12, "rereads", "Rereads", "int", 0, 0, {}),
    (
        13,
        "shouted",
        "Shouted",
        "composite",
        0,
        0,
        {"composite_template": "{title:uppercase()}"},
    ),
    (14, "byline", "Byline", "composite", 0, 0, {"composite_template": "by {authors}"}),
]

BOOKS = [
    # (id, title, enum status or None)
    (1, "Ancillary Justice", "Read"),
    (2, "Ancillary Sword", "Reading"),
    (3, "Dune", None),  # no row -> displays as To Read
    (4, "Gardens of the Moon", "DNF"),
]


def build_fixture(path, extra_wings=None):
    import json

    con = sqlite3.connect(path)
    with open(_SCHEMA_SQL, encoding="utf-8") as fh:
        con.executescript(fh.read())
    con.executescript(CUSTOM_COLUMNS_SCHEMA)
    cur = con.cursor()
    cur.executemany(
        "INSERT INTO authors (id,name,sort) VALUES (?,?,?)",
        [
            (1, "Ann Leckie", "Leckie, Ann"),
            (2, "Frank Herbert", "Herbert, Frank"),
            (3, "Steven Erikson", "Erikson, Steven"),
        ],
    )
    for book_id, title, _status in BOOKS:
        cur.execute(
            "INSERT INTO books (id,title,sort,author_sort,timestamp,pubdate,"
            "has_cover,last_modified,series_index,path,uuid) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                book_id,
                title,
                title,
                "x",
                "2024-01-0%d" % book_id,
                "2013-10-01",
                0,
                "2024-01-0%d" % book_id,
                1.0,
                "a/b (%d)" % book_id,
                "u%d" % book_id,
            ),
        )
    cur.executemany(
        "INSERT INTO books_authors_link (book,author) VALUES (?,?)",
        [(1, 1), (2, 1), (3, 2), (4, 3)],
    )
    # Native page counts: book 1 known, book 2 unknown — the detail page
    # renders only what the library actually knows.
    cur.execute(
        "INSERT INTO books_pages_link (book, pages, algorithm) VALUES (1, 441, 'demo')"
    )
    cur.executemany(
        "INSERT INTO tags (id,name) VALUES (?,?)",
        [
            (1, "Fic.SciFi"),
            (2, "Fic.SciFi.Space"),
            (3, "Award.Hugo"),
            (4, "Fic.Fantasy.Epic"),
        ],
    )
    cur.executemany(
        "INSERT INTO books_tags_link (book,tag) VALUES (?,?)",
        [(1, 2), (1, 3), (2, 2), (3, 1), (4, 4)],
    )
    # Series so the palette index and series browse have something real to
    # exercise; without one, whole code paths look covered but never run.
    # Two of them, because the /<data>/<sort_param>/<id> shape bug can only be
    # detected against an entity whose id is not 1: with a single series every
    # link "works" by landing on the fallback.
    cur.executemany(
        "INSERT INTO series (id,name,sort) VALUES (?,?,?)",
        [
            (1, "The Broken Earth", "Broken Earth, The"),
            (2, "Dune Chronicles", "Dune Chronicles"),
        ],
    )
    cur.executemany(
        "INSERT INTO books_series_link (book,series) VALUES (?,?)",
        [(1, 1), (2, 1), (3, 2)],
    )
    cur.execute("INSERT INTO languages (id,lang_code) VALUES (1,'eng')")
    cur.executemany(
        "INSERT INTO books_languages_link (book,lang_code) VALUES (?,1)",
        [(1,), (2,), (3,), (4,)],
    )
    cur.executemany(
        "INSERT INTO data (book,format,name,uncompressed_size) VALUES (?,?,?,100)",
        [
            (1, "EPUB", "x"),
            (2, "EPUB", "x"),
            (3, "EPUB", "x"),
            (3, "MP3", "x"),
            (4, "EPUB", "x"),
        ],
    )
    cur.executemany(
        "INSERT INTO comments (book,text) VALUES (?,?)",
        [(b, "text") for b in (1, 2, 3, 4)],
    )
    cur.execute("INSERT INTO library_id (uuid) VALUES ('smallscope-test-uuid')")
    cur.execute(
        "INSERT INTO annotations (book, format, user_type, user, timestamp,"
        " annot_id, annot_type, annot_data) VALUES (?,?,?,?,?,?,?,?)",
        (
            1,
            "EPUB",
            "local",
            "reader",
            1767225600,
            "a1",
            "highlight",
            json.dumps({"text": "mind is not a vessel"}),
        ),
    )
    cur.executemany(
        "INSERT INTO last_read_positions (book, format, user, device, cfi,"
        " epoch, pos_frac) VALUES (?,?,?,?,?,?,?)",
        [
            (1, "EPUB", "reader", "kobo", "epubcfi(/6/4)", 100, 0.42),
            (1, "EPUB", "reader", "phone", "epubcfi(/6/9)", 200, 0.90),
        ],
    )

    wings = {
        "SciFi": 'tags:"Fic.SciFi"',  # hierarchical: books 1, 2, 3
        "Hugo": "tags:Award.Hugo",  # book 1
        "NotHugo": 'not vl:"Hugo"',  # books 2, 3, 4 (vl: cross-ref)
        "Empty": 'tags:"Nothing.Here"',  # no books
        # Hidden in Calibre's own UI (virt_libs_hidden): stays out
        # of the sidebar while its route keeps resolving.
        "Secret": "tags:Award.Hugo",
    }
    wings.update(extra_wings or {})
    import json

    cur.execute(
        "INSERT INTO preferences (key,val) VALUES ('virtual_libraries', ?)",
        (json.dumps(wings),),
    )
    cur.execute(
        "INSERT INTO preferences (key,val) VALUES ('virt_libs_order', ?)",
        (json.dumps({"SciFi": 0, "Hugo": 1}),),
    )
    cur.execute(
        "INSERT INTO preferences (key,val) VALUES ('virt_libs_hidden', ?)",
        (json.dumps(["Secret"]),),
    )
    cur.execute(
        "INSERT INTO preferences (key,val) VALUES ('saved_searches', ?)",
        (
            json.dumps(
                {
                    "Hugo Winners": "tags:Award.Hugo",
                    "Space": 'tags:"Fic.SciFi.Space"',
                    "Nothing": 'tags:"Nothing.Here"',
                }
            ),
        ),
    )

    cur.executemany(
        "INSERT INTO custom_columns (id,label,name,datatype,is_multiple,normalized) "
        "VALUES (?,?,?,?,0,?)",
        [
            (2, "reading_status", "Status", "enumeration", 1),
            (5, "readbool", "Read (bool)", "bool", 0),
        ],
    )
    values = sorted({status for _i, _t, status in BOOKS if status})
    for n, value in enumerate(values, start=1):
        cur.execute("INSERT INTO custom_column_2 (id,value) VALUES (?,?)", (n, value))
    for book_id, _title, status in BOOKS:
        if status:
            cur.execute(
                "INSERT INTO books_custom_column_2_link (book,value) "
                "SELECT ?, id FROM custom_column_2 WHERE value = ?",
                (book_id, status),
            )
    cur.execute("INSERT INTO custom_column_5 (book,value) VALUES (1,1)")
    cur.executemany(
        "INSERT INTO custom_columns "
        "(id,label,name,datatype,is_multiple,normalized,display) "
        "VALUES (?,?,?,?,?,?,?)",
        [(*column[:6], json.dumps(column[6])) for column in DETAIL_COLUMNS],
    )
    # Book 1 fills every column; book 2 holds the empty shapes: Calibre's
    # undefined date, an unset rating, and a real zero.
    cur.executescript("""
        INSERT INTO custom_column_6 (id,value) VALUES (1,'Doe, Jane'),(2,'Ken Liu');
        INSERT INTO books_custom_column_6_link (book,value) VALUES (1,1),(1,2);
        INSERT INTO custom_column_7 (book,value)
            VALUES (1,'2026-01-16'),(2,'0101-01-01 00:00:00+00:00');
        INSERT INTO custom_column_9 (id,value) VALUES (1,8),(2,0);
        INSERT INTO books_custom_column_9_link (book,value) VALUES (1,1),(2,2);
        INSERT INTO custom_column_10 (id,value) VALUES (1,'Radch');
        INSERT INTO books_custom_column_10_link (book,value,extra) VALUES (1,1,2.0);
        INSERT INTO custom_column_11 (book,value)
            VALUES (1,'<p>kept</p><script>alert(1)</script>');
        INSERT INTO custom_column_12 (book,value) VALUES (1,3),(2,0);
        INSERT INTO identifiers (book,type,val) VALUES (1,'lcc','PS3612 .E3353');
    """)
    con.commit()
    con.close()
