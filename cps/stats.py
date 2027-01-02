# -*- coding: utf-8 -*-

# Library statistics (Carrel spec 12).
#
# Headless metric functions: each returns plain data, none of them formats,
# and none of them knows about HTML. Everything is read straight from
# metadata.db through short-lived mode=ro connections (spec 7), so this can
# never write to the library.
#
# Rows that have a page of their own carry an entity "id", a "category", or a
# "query" in Calibre's search grammar; the template turns those into links.
# A query is only attached where it finds exactly the books the row counts.
#
# Calibre stores timestamps in UTC, with or without the offset written out.
# Anything about when a book arrived converts to local time first.
#
# Which axes get a chart and which get a one-line readout is decided by the
# data, not by symmetry: see spec 12.1.

import calendar
import datetime
import sqlite3
from collections import Counter, defaultdict

from cquarry.helpers import unpipe_author
from flask import Blueprint, abort
from flask_babel import get_locale
from flask_babel import gettext as _

from . import isoLanguages, lcc, logger
from .library_cache import LibraryCache
from .render_template import render_title_template
from .usermanagement import login_required_if_no_ano

statistics = Blueprint("statistics", __name__)
log = logger.create()

TOP_N = 12
CALENDAR_YEARS = 3  # newest first; older years stay out of the page
STRIP_START = 1900  # the timeline is yearly from here, by century before
PAGES_A_DAY = 50  # the steady reader the unread pile is measured against
LEAF_MM = 0.1  # thickness of one leaf (two pages) of ordinary book paper

# Page counts of books still in the library: Calibre can leave a deleted book's
# row behind, and no search would find it.
_PAGES = "books_pages_link WHERE pages > 0 AND book IN (SELECT id FROM books)"

# A book's publication year. Calibre writes year 101 for "no date".
_YEAR = "CAST(strftime('%Y', pubdate) AS INTEGER)"


def _rows(sql, **params):
    # Own short-lived mode=ro connection (not the ORM session): the rebuild
    # may run on a stale-while-revalidate background thread, and both the
    # ORM's session and a sqlite3 connection are thread-bound (the
    # library_cache docstring). One connection per query matches the old
    # per-execute pattern's cost profile.
    from cquarry.helpers import db_uri_ro

    from .library_cache import library_path

    con = sqlite3.connect(db_uri_ro(library_path()), uri=True)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def _totals():
    one = lambda sql: _rows(sql)[0][0]  # noqa: E731
    return {
        "books": one("SELECT count(*) FROM books"),
        "authors": one("SELECT count(*) FROM authors"),
        "series": one("SELECT count(*) FROM series"),
        "tags": one("SELECT count(*) FROM tags"),
        "publishers": one("SELECT count(*) FROM publishers"),
        "formats": one("SELECT count(DISTINCT format) FROM data"),
        "pages": one("SELECT total(pages) FROM %s" % _PAGES),
        "bytes": one("SELECT total(uncompressed_size) FROM data"),
    }


def _search_value(value):
    """value as an exact-match search term, or None if it cannot be quoted."""
    return None if '"' in value or "\\" in value else '"=%s"' % value


def _level(value, maximum):
    """0 for nothing, else the gold step 1-5 for value as a share of maximum."""
    if not value or not maximum:
        return 0
    share = value / maximum
    return 1 + sum(share > cut for cut in (0.12, 0.30, 0.55, 0.80))


def _ordinal(n):
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10)
    return "%d%s" % (n, suffix or "th")


# --- publication --------------------------------------------------------------


def _timeline():
    """Books by publication date: yearly from 1900, by century before it."""
    counts = dict(
        _rows(
            "SELECT %s y, count(*) FROM books WHERE y > 101 GROUP BY y ORDER BY y"
            % _YEAR
        )
    )
    if not counts:
        return {"years": [], "centuries": [], "oldest": [], "early": 0}
    centuries = Counter()
    for year, n in counts.items():
        if year < STRIP_START:
            centuries[(year - 1) // 100 + 1] += n
    last = max(counts)
    years = [
        {
            "label": str(year),
            "value": counts.get(year, 0),
            "query": "pubdate:>=%d and pubdate:<%d" % (year, year + 1),
        }
        for year in range(STRIP_START, last + 1)
    ]
    oldest = _rows(
        "SELECT id, title, %s y FROM books WHERE y > 101"
        " ORDER BY pubdate, sort LIMIT 8" % _YEAR
    )
    return {
        "years": years,
        "centuries": [
            {
                "label": "%s century" % _ordinal(c),
                "value": n,
                "query": "pubdate:>=%d and pubdate:<%d"
                % (max((c - 1) * 100 + 1, 102), min(c * 100 + 1, STRIP_START)),
            }
            for c, n in sorted(centuries.items())
        ],
        "oldest": [{"book": b, "label": t, "value": y} for b, t, y in oldest],
        "early": sum(centuries.values()),
    }


def _genre_decades():
    """Each large genre's spread over publication decades, as shares."""
    bounds = [(102, 1900, "before 1900"), (1900, 1950, "1900-49")]
    last = _rows("SELECT max(%s) FROM books" % _YEAR)[0][0] or 0
    bounds += [(d, d + 10, "%ds" % d) for d in range(1950, max(last, 1950) + 1, 10)]

    genres = defaultdict(dict)
    for name, book, year in _rows(
        "SELECT t.name, b.id, %s FROM tags t"
        " JOIN books_tags_link l ON l.tag = t.id JOIN books b ON b.id = l.book" % _YEAR
    ):
        genres[".".join(name.split(".")[:2])][book] = year

    rows = []
    for name, books in sorted(genres.items(), key=lambda g: (-len(g[1]), g[0]))[:TOP_N]:
        cells = []
        for low, high, label in bounds:
            n = sum(1 for year in books.values() if year and low <= year < high)
            cells.append({"label": label, "value": n})
        dated = sum(c["value"] for c in cells) or 1
        top = max(c["value"] for c in cells)
        for cell, (low, high, _label) in zip(cells, bounds):
            cell["pct"] = round(cell["value"] * 100.0 / dated, 1)
            cell["level"] = _level(cell["value"], top)
            cell["query"] = 'tags:"=.%s" and pubdate:>=%d and pubdate:<%d' % (
                name,
                low,
                high,
            )
        rows.append(
            {"label": name, "category": name, "value": len(books), "cells": cells}
        )
    return {"columns": [b[2] for b in bounds], "rows": rows}


# --- ranked ledgers -----------------------------------------------------------


def _formats():
    rows = _rows(
        "SELECT format, count(*) c, total(uncompressed_size) FROM data"
        " GROUP BY format ORDER BY c DESC, format"
    )
    return [{"label": f, "id": f, "value": n, "bytes": b} for f, n, b in rows]


def _genre_spine():
    """Top-level tag families, counted over books not tags."""
    rows = _rows(
        "SELECT substr(t.name, 1, CASE WHEN instr(t.name, '.') = 0"
        " THEN length(t.name) ELSE instr(t.name, '.') - 1 END) AS fam,"
        " count(DISTINCT l.book) c"
        " FROM tags t JOIN books_tags_link l ON l.tag = t.id"
        " GROUP BY fam ORDER BY c DESC"
    )
    return [{"label": f, "category": f, "value": n} for f, n in rows]


def _top(table, link, col, label_col="name"):
    rows = _rows(
        "SELECT x.id, x.%s, count(DISTINCT l.book) c FROM %s x"
        " JOIN %s l ON l.%s = x.id GROUP BY x.id ORDER BY c DESC, x.%s LIMIT :n"
        % (label_col, table, link, col, label_col),
        n=TOP_N,
    )
    return [{"id": i, "label": unpipe_author(v), "value": n} for i, v, n in rows]


def _call_numbers():
    """The library shelved by LCC class, A to Z, and its largest subclasses."""
    classes, subclasses = Counter(), Counter()
    for (value,) in _rows("SELECT val FROM identifiers WHERE type = 'lcc'"):
        parts = lcc.split(value)
        if parts:
            classes[parts[0]] += 1
            subclasses[parts[1]] += 1
    if not classes:
        return None
    return {
        "total": sum(classes.values()),
        "classes": [
            {
                "code": code,
                "label": name,
                "value": classes[code],
                "query": 'identifiers:"lcc:~^%s"' % code,
            }
            for code, name in lcc.CLASSES.items()
        ],
        "subclasses": [
            {
                "code": code,
                "label": lcc.SUBCLASSES.get(code, ""),
                "value": n,
                "query": 'identifiers:"lcc:~^%s([^A-Z]|$)"' % code,
            }
            for code, n in sorted(subclasses.items(), key=lambda s: (-s[1], s[0]))[
                :TOP_N
            ]
        ],
    }


def _page_lengths():
    pages = [p for (p,) in _rows("SELECT pages FROM %s ORDER BY pages" % _PAGES)]
    if not pages:
        return None
    bounds = [(1, 100, "under 100")]
    bounds += [(n, n + 100, "%d-%d" % (n, n + 99)) for n in range(100, 1000, 100)]
    bounds += [(1000, 2000, "1000-1999"), (2000, None, "2000 and up")]
    bins = []
    for low, high, label in bounds:
        bins.append(
            {
                "label": label,
                "value": sum(1 for p in pages if p >= low and (not high or p < high)),
                "query": "pages:>=%d" % low + (" and pages:<%d" % high if high else ""),
            }
        )
    return {
        "counted": len(pages),
        "median": pages[len(pages) // 2],
        "bins": bins,
        "shelf_metres": round(sum(pages) / 2 * LEAF_MM / 1000),
    }


def _languages():
    rows = _rows(
        "SELECT l.id, l.lang_code, count(DISTINCT k.book) c FROM languages l"
        " JOIN books_languages_link k ON k.lang_code = l.id"
        " GROUP BY l.id ORDER BY c DESC, l.lang_code"
    )
    return [{"label": code, "value": n} for _id, code, n in rows]


def _identifiers():
    rows = _rows(
        "SELECT type, count(DISTINCT book) c FROM identifiers"
        " GROUP BY type ORDER BY c DESC, type LIMIT 4"
    )
    return [{"label": t, "value": n} for t, n in rows]


# --- arrivals, in local time --------------------------------------------------


def _week_hours():
    """Arrivals by weekday and hour, with the hour totals above the grid."""
    counts = {
        (int(d), int(h)): n
        for d, h, n in _rows(
            "SELECT strftime('%w', timestamp, 'localtime') d,"
            " strftime('%H', timestamp, 'localtime') h, count(*)"
            " FROM books WHERE timestamp IS NOT NULL GROUP BY d, h"
        )
        if d is not None and h is not None
    }
    top = max(counts.values(), default=0)
    days = []
    for day in (1, 2, 3, 4, 5, 6, 0):
        cells = [
            {"value": n, "level": _level(n, top)}
            for n in (counts.get((day, h), 0) for h in range(24))
        ]
        days.append(
            {
                "label": calendar.day_name[(day - 1) % 7],
                "value": sum(c["value"] for c in cells),
                "cells": cells,
            }
        )
    hours = [
        {"label": "%02d" % h, "value": sum(d["cells"][h]["value"] for d in days)}
        for h in range(24)
    ]
    return hours, days


def _acquisition():
    rows = _rows(
        "SELECT date(timestamp, 'localtime') d, count(*) FROM books"
        " WHERE timestamp IS NOT NULL GROUP BY d ORDER BY d"
    )
    return [{"label": str(d), "value": n} for d, n in rows if d and d > "0102"]


def _calendar(days):
    """One grid of weeks per year, newest first, from _acquisition() rows.

    Busy days outnumber a quiet one a hundredfold, so a share of the maximum
    would leave most of the year on the lowest step. The five steps split the
    active days into fifths instead, and the legend states their ranges.
    """
    counts = {d["label"]: d["value"] for d in days}
    ranked = sorted(counts.values())
    if not ranked:
        return None
    cuts = sorted({ranked[len(ranked) * k // 5] for k in range(1, 5)})
    starts = [1] + [c for c in cuts if c > 1]
    legend = [
        {"level": i + 1, "low": low, "high": high}
        for i, (low, high) in enumerate(
            zip(starts, [c - 1 for c in starts[1:]] + [ranked[-1]])
        )
    ]
    years = []
    for year in sorted({int(d[:4]) for d in counts}, reverse=True)[:CALENDAR_YEARS]:
        first = datetime.date(year, 1, 1)
        offset = first.weekday()
        cells, months = [], []
        for n in range(366 if calendar.isleap(year) else 365):
            day = first + datetime.timedelta(days=n)
            value = counts.get(day.isoformat(), 0)
            cells.append(
                {
                    "label": "%s, %d %s"
                    % (
                        calendar.day_name[day.weekday()],
                        day.day,
                        calendar.month_name[day.month],
                    ),
                    "value": value,
                    "level": sum(value >= low for low in starts),
                }
            )
            if day.day == 1:
                months.append(
                    {
                        "label": calendar.month_abbr[day.month],
                        "week": (n + offset) // 7 + 1,
                        "value": 0,
                    }
                )
            months[-1]["value"] += value
        years.append(
            {
                "label": str(year),
                "value": sum(c["value"] for c in cells),
                "active": sum(1 for c in cells if c["value"]),
                "offset": offset,
                "cells": cells,
                "months": months,
            }
        )
    return {"years": years, "legend": legend}


# --- custom columns -----------------------------------------------------------


def _custom_column(label):
    """{book id: value} for a custom column, or {} when there is none."""
    # Own handle, opened and closed in the build: a stale-while-revalidate
    # background rebuild runs off the request thread, and a sqlite3
    # connection may not cross threads (the library_cache docstring).
    from cquarry.db import CalibreDB

    from .library_cache import library_path

    try:
        quarry_db = CalibreDB(library_path())
        try:
            return dict(quarry_db.load_custom_column(label))
        finally:
            quarry_db.close()
    except Exception as ex:
        # Missing column (ValueError) and unreadable library both mean the
        # metric simply has no data.
        log.info("custom column %s unreadable: %s", label, ex)
        return {}


def _custom_column_breakdown(label):
    """[(value, count)] for an enumeration/text custom column, or []."""

    def _flat():
        # Multi-valued columns carry list[str] per book (cquarry 1.16): a
        # book counts once per value it holds, like the link-table join
        # this replaced counted DISTINCT books per value.
        for value in _custom_column(label).values():
            if value is None:
                continue
            if isinstance(value, list):
                yield from (v for v in value if v is not None)
            else:
                yield value

    rows = []
    for value, count in Counter(_flat()).most_common():
        row = {"label": str(value), "value": count}
        term = _search_value(str(value))
        if term:
            row["query"] = "#%s:%s" % (label, term)
        rows.append(row)
    return rows


def _translators():
    rows = _custom_column_breakdown("translators")
    books = sum(1 for v in _custom_column("translators").values() if v)
    return {"books": books, "people": len(rows), "rows": rows[:TOP_N]}


def _reading():
    """How long the unread pile would take, by two different clocks."""
    status = _custom_column("reading_status")
    done = {book for book, value in status.items() if value == "Read"}
    if not done:
        return None
    pages = dict(_rows("SELECT book, pages FROM %s" % _PAGES))
    books = [b for (b,) in _rows("SELECT id FROM books")]
    unread = [b for b in books if b not in done]
    unread_pages = sum(pages.get(b, 0) for b in unread)
    out = {
        "read": len(done),
        "read_pages": sum(pages.get(b, 0) for b in done),
        "unread": len(unread),
        "unread_pages": unread_pages,
        "pages_a_day": PAGES_A_DAY,
        "steady_years": round(unread_pages / PAGES_A_DAY / 365.25),
        "dated": 0,
        "since": None,
        "a_year": None,
        "pace_years": None,
    }
    dates = sorted(str(v)[:10] for v in _custom_column("date_read").values() if v)
    dates = [d for d in dates if d > "0102"]  # Calibre's undefined date
    if dates:
        out["dated"], out["since"] = len(dates), dates[0][:4]
        span = (
            datetime.date.today() - datetime.date.fromisoformat(dates[0])
        ).days / 365.25
        # Under a year of finish dates is too little to call a pace.
        if span >= 1:
            a_year = len(dates) / span
            out["a_year"] = round(a_year, 1)
            out["pace_years"] = round(len(unread) / a_year)
    return out


# --- series and records -------------------------------------------------------


def _series_gaps():
    """Series holding three or more books and missing exactly one number."""
    from .series_info import _build

    held = [(i, s) for i, s in _build().items() if s["held"] >= 2]
    near = [
        {"id": i, "label": s["name"], "value": s["held"], "missing": s["gaps"][0]}
        for i, s in held
        if s["held"] >= 3 and len(s["gaps"]) == 1
    ]
    near.sort(key=lambda r: (-r["value"], r["label"]))
    return {
        "series": len(held),
        "with_gaps": sum(1 for _i, s in held if s["gaps"]),
        "near": len(near),
        "rows": near[:TOP_N],
    }


def _records():
    """The library's extremes. Each row names a book, or an entity to open."""

    def book(label, unit, sql):
        rows = _rows(sql)
        if rows and rows[0][2]:
            out.append(
                {
                    "label": label,
                    "book": rows[0][0],
                    "title": rows[0][1],
                    "value": rows[0][2],
                    "unit": unit,
                }
            )

    out = []
    book(
        "Longest book",
        "pages",
        "SELECT b.id, b.title, p.pages FROM books b"
        " JOIN books_pages_link p ON p.book = b.id ORDER BY p.pages DESC LIMIT 1",
    )
    book(
        "Largest file",
        "bytes",
        "SELECT b.id, b.title, d.uncompressed_size FROM books b"
        " JOIN data d ON d.book = b.id ORDER BY d.uncompressed_size DESC LIMIT 1",
    )
    book(
        "Oldest work",
        "year",
        "SELECT id, title, %s y FROM books WHERE y > 101 ORDER BY pubdate LIMIT 1"
        % _YEAR,
    )
    book(
        "Longest title",
        "characters",
        "SELECT id, title, length(title) n FROM books ORDER BY n DESC LIMIT 1",
    )
    book(
        "Most authors",
        "authors",
        "SELECT b.id, b.title, count(*) n FROM books b"
        " JOIN books_authors_link l ON l.book = b.id"
        " GROUP BY b.id ORDER BY n DESC, b.sort LIMIT 1",
    )
    return out


def _ratings():
    rated = _rows("SELECT count(DISTINCT book) FROM books_ratings_link")[0][0]
    return rated


def _rebuild():
    totals = _totals()
    books = totals["books"] or 1
    hours, weekdays = _week_hours()
    peak = max(hours, key=lambda h: h["value"])
    acq = _acquisition()
    rated = _ratings()

    data = {
        "totals": totals,
        "timeline": _timeline(),
        "genre_decades": _genre_decades(),
        "call_numbers": _call_numbers(),
        "page_lengths": _page_lengths(),
        "calendar": _calendar(acq),
        "reading": _reading(),
        "series_gaps": _series_gaps(),
        "translators": _translators(),
        "records": _records(),
        "charts": {
            "formats": _formats(),
            "genres": _genre_spine(),
            "authors": _top("authors", "books_authors_link", "author"),
            "series": _top("series", "books_series_link", "series"),
            "publishers": _top("publishers", "books_publishers_link", "publisher"),
            "hours": hours,
            "weekdays": weekdays,
        },
        "peak_hour": peak,
        "acquisition": {
            "days": len(acq),
            "first": acq[0]["label"] if acq else None,
            "last": acq[-1]["label"] if acq else None,
            "busiest": max(acq, key=lambda d: d["value"]) if acq else None,
        },
        # Degenerate axes: a chart of these would be one slice (spec 12.1)
        "readouts": {
            "rated": {"n": rated, "pct": round(rated * 100.0 / books, 1)},
            "status": _custom_column_breakdown("reading_status")[:4],
            "source": _custom_column_breakdown("source")[:4],
            "languages": _languages(),
            "identifiers": _identifiers(),
        },
    }
    log.info("Statistics rebuilt: %d books", totals["books"])
    return data


_cache = LibraryCache(_rebuild)


def collect():
    """Everything the statistics surfaces need, cached on the library's
    mtime and identity UUID like every LibraryCache consumer."""
    return _cache.get()


# --- surfaces ---------------------------------------------------------------
# The metric functions above stay pure (spec 12.3): they return plain data and
# know nothing about HTML. Everything below is only routing and injection.


@statistics.route("/statistics")
@login_required_if_no_ano
def show_statistics():
    try:
        data = collect()
    except Exception as ex:
        # The page exists; the library behind it does not answer. 503 says
        # that, where an unguarded getmtime here used to raise a 500.
        log.error("Statistics unavailable: %s", ex)
        abort(503)
    return render_title_template(
        "statistics.html",
        stats=data,
        language_names=isoLanguages.get_language_names(get_locale()) or {},
        title=_("Statistics"),
        page="statistics",
    )


@statistics.app_context_processor
def inject_masthead():
    """The compact readout strip the front page carries."""
    try:
        data = collect()
    except Exception as ex:
        log.error("Statistics unavailable: %s", ex)
        return {"lib_stats": None}
    return {"lib_stats": data}
