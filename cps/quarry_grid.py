# -*- coding: utf-8 -*-

# The cquarry-backed grid (Carrel Phase 7).
#
# Wings, saved searches, and categories all resolve a book-id set through
# cquarry's search engine and then page it. Until now the paging half ran
# through the stock ORM `fill_indexpage`, which meant every Carrel surface
# still dragged the calibre-web query machinery along for one JOIN. This
# module finishes that swap: cquarry 1.10's `list_books()` pages the rows,
# and this file adapts them to the attribute surface `index.html` renders —
# `entry.Books.title`, `entry.Books.series[0].id`, `entry[2]` for the read
# badge, and a pagination shim with the Flask-SQLAlchemy shape. Clean-room
# against cquarry's row dicts (the fork is GPL, cquarry is MIT; only calls
# flow this direction).
#
# What the templates touch is deliberately the whole adapter surface. If a
# template grows a new attribute, grow the proxy here — never reintroduce
# the ORM on these pages.

import re
import types
from datetime import datetime

from flask import Blueprint

from cquarry.helpers import identifier_link, unpipe_author

from . import config, logger
from .library_cache import quarry

quarry_grid = Blueprint("quarry_grid", __name__)

# Templates flatten Calibre's legacy pipe separator through cquarry 1.25's
# promoted helper (the 0.6.43 consumer wave retired the inline .replace
# copies across the templates): {{ author.name|unpipe_author }}.
quarry_grid.app_template_filter("unpipe_author")(unpipe_author)
log = logger.create()

# The blueprint carries no routes; main() registers it and the harness
# mirrors that registration, so the module participates in both lists
# unchanged. (It once hosted the carrel_grid_entries template global,
# a None-returning parity stub removed with the Phase 7 scaffold.)


class _Proxy:
    __slots__ = ("_row",)

    def __init__(self, row):
        self._row = row


class _Author(_Proxy):
    @property
    def id(self):
        return self._row["id"]

    @property
    def name(self):
        return self._row["name"]


class _Series(_Proxy):
    @property
    def id(self):
        return self._row["id"]

    @property
    def name(self):
        return self._row["name"]


class _Rating(_Proxy):
    @property
    def rating(self):
        return self._row["rating"]


class _Data(_Proxy):
    # _row is the format name; the owning book id enables the lazy size
    # lookup (feed.xml's length attribute; index.html never asks).
    def __init__(self, fmt, book_id=None, size=None):
        super().__init__(fmt)
        self._book_id = book_id
        self._size = size

    @property
    def uncompressed_size(self):
        if self._size is not None:
            return self._size
        try:
            quarry_db = quarry()
            fmts = quarry_db.get_formats(self._book_id) or {}
            return (fmts.get(self._row) or {}).get("size_bytes")
        except Exception:
            return None

    @property
    def format(self):
        return self._row


_READER_FORMATS = frozenset(
    {"txt", "pdf", "epub", "kepub", "cbz", "cbt", "cbr", "djvu", "djv"}
)
_AUDIO_FORMATS = frozenset({"mp3", "mp4", "ogg", "opus", "wav", "flac", "m4a", "m4b"})


class _Books(_Proxy):
    def __init__(self, row, comments_map=None, formats_map=None, entity_ids=None):
        super().__init__(row)
        self._comments_map = comments_map or {}
        self._formats_map = formats_map or {}
        self._entity_ids = entity_ids or {}

    @property
    def id(self):
        return self._row["id"]

    @property
    def title(self):
        return self._row["title"]

    @property
    def series_index(self):
        return self._row["series_index"]

    @property
    def last_modified(self):
        # image.html's cache-buster filter calls .timestamp(); cquarry rows
        # carry Calibre's TEXT form, so parse once here.
        raw = self._row["last_modified"]
        try:
            return datetime.fromisoformat(raw)
        except (TypeError, ValueError):
            return datetime(1970, 1, 1)

    @property
    def authors(self):
        ids = _name_ids("authors")
        out = []
        for name in self._row["authors"] or []:
            out.append(_Author({"id": ids.get(name), "name": name}))
        return out

    @property
    def series(self):
        name = self._row["series"]
        if not name:
            return []
        sid = _name_ids("series").get(name)
        if sid is None:
            return []
        return [_Series({"id": sid, "name": name})]

    @property
    def ratings(self):
        rating = self._row["rating"]
        return [_Rating({"rating": rating})] if rating else []

    @property
    def data(self):
        return [
            _Data(
                fmt, self._row["id"], self._formats_map.get(fmt, {}).get("size_bytes")
            )
            for fmt in self._row["formats"] or []
        ]

    @property
    def uuid(self):
        return self._row["uuid"]

    @property
    def has_cover(self):
        return bool(self._row["has_cover"])

    @property
    def title_sort(self):
        return self._row["title_sort"]

    def _parsed(self, field):
        raw = self._row[field]
        try:
            return datetime.fromisoformat(raw)
        except (TypeError, ValueError):
            return datetime(101, 1, 1)

    @property
    def atom_timestamp(self):
        # OPDS updated stamps (feed.xml) — same format the ORM property used.
        return self.last_modified.strftime("%Y-%m-%dT%H:%M:%S+00:00")

    @property
    def pubdate(self):
        return self._parsed("pubdate")

    @property
    def publishers(self):
        name = self._row["publisher"]
        return [_Series({"id": None, "name": name})] if name else []

    @property
    def languages(self):
        return [
            _Series({"id": None, "name": code}) for code in self._row["languages"] or []
        ]

    @property
    def tags(self):
        return [_Series({"id": None, "name": name}) for name in self._row["tags"] or []]

    @property
    def comments(self):
        html = self._comments_map.get(self._row["id"]) if self._comments_map else None
        return [_Series({"name": html, "id": None})] if html else []

    def __getitem__(self, key):
        # custom_column_N access (feed.xml's cc block): the cquarry-backed
        # feeds pass cc=[]; a cc adapter was considered and waived, so this
        # stays empty by decision, not for lack of a follow-up.
        return []

    def get(self, key, default=None):
        return default


class GridEntry:
    """`entry.Books` + the `entry[2]` read-status the grid badge checks."""

    __slots__ = ("Books", "_read_status")

    def __init__(self, row, read_status=False, comments_map=None, formats_map=None):
        self.Books = _Books(row, comments_map=comments_map, formats_map=formats_map)
        self._read_status = read_status

    def __getitem__(self, idx):
        if idx == 2:
            return self._read_status
        raise IndexError(idx)


class GridPagination:
    """The slice of the Flask-SQLAlchemy Pagination shape index.html uses."""

    def __init__(self, page, per_page, total):
        self.page = page
        self.per_page = per_page
        self.total = total
        self.pages = max(1, -(-total // per_page)) if per_page else 1

    @property
    def next_offset(self):
        return self.page * self.per_page if self.has_next else None

    @property
    def previous_offset(self):
        return (self.page - 2) * self.per_page if self.has_prev else None

    @property
    def total_count(self):
        # the name the read/unread titles use for the total
        return self.total

    @property
    def has_prev(self):
        return self.page > 1

    @property
    def has_next(self):
        return self.page < self.pages

    def iter_pages(self, left_edge=2, left_current=2, right_current=2, right_edge=2):
        # Mirrors flask_sqlalchemy's default pagination arithmetic: the
        # edge ranges, a window around the current page, and None marking
        # each ellipsis gap (one None per contiguous gap, like Flask's).
        last = self.pages
        shown = set()
        for num in range(1, last + 1):
            if (
                num <= left_edge
                or num > last - right_edge
                or self.page - left_current <= num <= self.page + right_current
            ):
                shown.add(num)
        gap_open = False
        for num in range(1, last + 1):
            if num in shown:
                yield num
                gap_open = False
            elif not gap_open:
                yield None
                gap_open = True


_entity_caches = {}


def _name_ids(kind):
    """{name: entity id} for authors/series, cached per library generation.

    The cache clears with the same signal the grids rebuild on: the quarry
    handle's LibraryCache invalidates on mtime/UUID, and the entity maps are
    derived from it, so they are cached against the quarry object itself.
    """
    quarry_db = quarry()
    cache = _entity_caches.setdefault(kind, {"db": None, "map": None})
    if cache["db"] is not quarry_db:
        cache["db"] = quarry_db
        cache["map"] = {e["name"]: e["id"] for e in quarry_db.get_entities(kind)}
    return cache["map"]


# Entity kinds the browse grids resolve, mapped to the row field that
# carries the match value: an entity's books are the cached rows whose
# field contains the entity's name/value. Rows-side resolution needs no
# new cquarry API and no per-entity queries.
_ENTITY_ROW_FIELDS = {
    "authors": "authors",
    "series": "series",
    "publishers": "publisher",
    "tags": "tags",
    "languages": "languages",
    "formats": "formats",
    "ratings": "rating",
}


def _entity_name_map(kind):
    """{entity id: match value} for one kind, from get_entities()."""
    quarry_db = quarry()
    out = {}
    for e in quarry_db.get_entities(kind):
        # get_entities surfaces a rating's value as its name (text); every
        # other kind matches on the name as-is.
        value = int(e["name"]) if kind == "ratings" else e["name"]
        out[e["id"]] = value
    return out


def ids_for_entity(kind, entity_id):
    """Book ids linked to one entity, ascending. Unknown ids give []."""
    try:
        entity_id = int(entity_id)
    except (TypeError, ValueError):
        return []
    field = _ENTITY_ROW_FIELDS[kind]
    wanted = _entity_name_map(kind).get(entity_id)
    if wanted is None:
        return []
    out = []
    for row in quarry().get_all_books():
        have = row.get(field)
        if isinstance(have, list):
            if wanted in have:
                out.append(row["id"])
        elif have == wanted:
            out.append(row["id"])
    return sorted(out)


def entity_name(kind, entity_id):
    """The entity's raw display name/value, or None when the id is unknown.
    Ratings come back as the integer value; authors keep Calibre's raw
    pipe-escaped form (callers decide the display transform)."""
    try:
        entity_id = int(entity_id)
    except (TypeError, ValueError):
        return None
    return _entity_name_map(kind).get(entity_id)


def ids_with(field, value):
    """Book ids whose row field contains `value` (list fields: membership;
    scalar fields: equality), ascending."""
    out = []
    for row in quarry().get_all_books():
        have = row.get(field)
        if isinstance(have, list):
            if value in have:
                out.append(row["id"])
        elif have == value:
            out.append(row["id"])
    return sorted(out)


def read_ids(are_read):
    """Book ids for the read/unread grids: 'Read' in the library's
    reading_status enumeration (or its complement).

    Coupled to admin's read-column choice by convention, not by lookup:
    this reads the column labelled reading_status and its 'Read' value,
    which is what the instance is configured with (spec 5.2). Pointing
    config_read_column at a different column would need this lookup
    retaught, not just repointed.
    """
    status = _read_status_map()
    read = {i for i, v in status.items() if v == "Read"}
    if are_read:
        return sorted(read)
    return sorted(i for i in all_ids() if i not in read)


def ids_missing(kind):
    """Book ids with NO value for one kind (the 'None' browse variants:
    untagged, no publisher, no language, no formats, unrated)."""
    field = _ENTITY_ROW_FIELDS[kind]
    return sorted(row["id"] for row in quarry().get_all_books() if not row.get(field))


def all_ids():
    """Every book id, ascending."""
    return sorted(row["id"] for row in quarry().get_all_books())


def _read_status_map():
    try:
        return quarry().load_custom_column("reading_status") or {}
    except Exception as ex:
        log.info("read column unavailable: %s", ex)
        return {}


# The search page's sort-header tokens mapped onto list_books keys.
# authaz/authza are the ORM's exact shape: author_sort primary, series
# name then series index tie-breaking, one direction for all.
SEARCH_SORTS = {
    "stored": (("sort",), False),
    "abc": (("sort",), False),
    "zyx": (("sort",), True),
    "new": (("timestamp",), True),
    "old": (("timestamp",), False),
    "authaz": (("author_sort", "series", "series_index"), False),
    "authza": (("author_sort", "series", "series_index"), True),
    "pubnew": (("pubdate",), True),
    "pubold": (("pubdate",), False),
    "seriesasc": (("series_index",), False),
    "seriesdesc": (("series_index",), True),
}


def search_sort(sort_param):
    """(keys, descending) for a search-page sort token; unknown falls to
    the title-sort default."""
    return SEARCH_SORTS.get(sort_param, (("sort",), False))


# --- build_detail: the precomputed show_book / read_book surface (Phase 7) ---


class _DetailIdentifier:
    """Stands in for the ORM Identifiers object on the detail page.

    Since 0.6.43 the label/URL pair comes from cquarry's canonical
    IDENTIFIER_LINKS table (helpers.identifier_link): the ISBN button
    links to Open Library per Brandon's 2026-09-29 canonical call, where
    this file's private table said WorldCat, and the private table is
    retired. Types the canonical table does not know (kobo, douban, the
    long tail the library carries) keep their value visible but lose the
    button -- the same no-link answer Hermitage's canonical consumer
    gives, and never a button hrefing the raw value.
    """

    def __init__(self, id_type, val):
        self.type = id_type
        self.val = val
        self._link = identifier_link(id_type, val)

    def has_link(self):
        return self._link is not None

    def format_type(self):
        return self._link[0] if self._link else self.type

    def __str__(self):
        return self._link[1] if self._link else self.val


# The one template function Calibre's own identifier columns use. cquarry's
# scoped evaluator does not carry it and would render the whole mapping.
_IDENTIFIER_TEMPLATE = re.compile(r"\{identifiers:select\(\s*([^(){},]+?)\s*\)\}")
_TEMPLATE_FUNCTION = re.compile(r"\{[^{}]*:[^{}]*\(|^\s*(?:program|python):", re.I)


def _composite_text(quarry_db, row, column):
    """A composite column's text, or "" where its template is out of reach."""
    template = (column.get("display") or {}).get("composite_template") or ""
    selected = _IDENTIFIER_TEMPLATE.fullmatch(template.strip())
    if selected:
        return (row["identifiers"] or {}).get(selected[1], "")
    if _TEMPLATE_FUNCTION.search(template):
        return ""
    value = quarry_db.field(row["id"], "#" + column["label"])
    return ", ".join(value) if isinstance(value, list) else value


def _column_values(quarry_db, row, column):
    """One column's values for one book, in the shape detail.html loops over."""
    location = "#" + column["label"]
    datatype = column["datatype"]
    if datatype == "composite":
        value = _composite_text(quarry_db, row, column)
    else:
        value = quarry_db.field(row["id"], location)
    if datatype == "datetime":
        try:
            value = datetime.fromisoformat(value)
        except (TypeError, ValueError):
            return []
        if value.year <= 101:  # Calibre's undefined date
            return []
    if datatype == "rating" and value is not None:
        value *= 2  # field() answers in stars; the template halves Calibre's scale
    values = value if isinstance(value, list) else [value]
    extra = (
        quarry_db.field(row["id"], location + "_index")
        if datatype == "series"
        else None
    )
    return [
        types.SimpleNamespace(value=v, extra=extra)
        for v in values
        if v is not None and v != ""
    ]


def _custom_columns(quarry_db, row):
    """(columns, {custom_column_N: values}) for the detail page.

    Honours the two settings the ORM lookup honoured: the read column has its
    own badge, and config_columns_to_ignore hides columns by name.
    """
    ignore = config.config_columns_to_ignore
    columns, values = [], {}
    for column in sorted(
        quarry_db.get_custom_columns().values(), key=lambda c: c["id"]
    ):
        if column["mark_for_delete"] or column["id"] == config.config_read_column:
            continue
        if ignore and re.match(ignore, column["name"]):
            continue
        columns.append(
            types.SimpleNamespace(
                id=column["id"], name=column["name"], datatype=column["datatype"]
            )
        )
        values["custom_column_%d" % column["id"]] = _column_values(
            quarry_db, row, column
        )
    return columns, values


def build_detail(book_id):
    """Precompute everything detail.html needs, from cquarry calls.

    Returns a `types.SimpleNamespace` with the attribute surface
    detail.html renders (id, title, data, comments, languages with
    display names, ordered_authors with ids, identifiers with URLs and
    labels, publishers, tags, series, rating, pubdate datetime,
    reader_list, audio_entries, custom_columns with a custom_column_N per
    column), or None for unknown books. All data is
    precomputed here; the template just reads. read_status,
    read_status_label, and is_archived are placeholders: the routes own
    that truth (the enum read column, the app DB's archive flag) and
    overwrite them before rendering.
    """
    from datetime import datetime as _dt

    quarry_db = quarry()
    row = quarry_db.get_book(book_id, include_comments=True)
    if row is None:
        return None
    fmts = quarry_db.get_formats(book_id) or {}
    entity_maps = {
        kind: {e["name"]: e["id"] for e in quarry_db.get_entities(kind)}
        for kind in ("authors", "series", "publishers", "tags")
    }
    comment_html = quarry_db.get_comments().get(book_id) or ""

    data_list = []
    for fmt in sorted(fmts.keys()):
        info = fmts[fmt]
        data_list.append(
            types.SimpleNamespace(
                format=fmt,
                uncompressed_size=info.get("size_bytes", 0),
                name=info.get("name", ""),
            )
        )
    authors_list = [
        types.SimpleNamespace(
            id=entity_maps["authors"].get(name),
            name=unpipe_author(name),
        )
        for name in row["authors"] or []
    ]
    tag_list = [
        types.SimpleNamespace(id=entity_maps["tags"].get(name), name=name)
        for name in row["tags"] or []
    ]
    lang_list = [
        types.SimpleNamespace(lang_code=code, language_name=code)
        for code in row["languages"] or []
    ]
    pub_name = row["publisher"]
    pub_list = (
        [
            types.SimpleNamespace(
                id=entity_maps["publishers"].get(pub_name), name=pub_name
            )
        ]
        if pub_name
        else []
    )
    series_name = row["series"]
    series_id = entity_maps["series"].get(series_name) if series_name else None
    series_list = (
        [types.SimpleNamespace(id=series_id, name=series_name)] if series_name else []
    )
    rating_val = row["rating"]
    rating_list = [types.SimpleNamespace(rating=rating_val)] if rating_val else []
    identifiers = [
        _DetailIdentifier(id_type, val)
        for id_type, val in (row["identifiers"] or {}).items()
    ]
    last_mod = row["last_modified"]
    try:
        last_modified = _dt.fromisoformat(last_mod)
    except (TypeError, ValueError):
        last_modified = _dt(101, 1, 1)
    pub_raw = row["pubdate"]
    try:
        pubdate = _dt.fromisoformat(pub_raw)
    except (TypeError, ValueError):
        # The ORM never handed templates None for a null pubdate; it sent
        # the sentinel the templates check for. Match that, or the audio
        # page's formatdate filter dies on None.
        pubdate = _dt(101, 1, 1)

    custom_columns, custom_values = _custom_columns(quarry_db, row)

    return types.SimpleNamespace(
        id=row["id"],
        title=row["title"],
        author_sort=row.get("author_sort") or "",
        last_modified=last_modified,
        data=data_list,
        comments=[types.SimpleNamespace(text=comment_html)] if comment_html else [],
        languages=lang_list,
        ordered_authors=authors_list,
        identifiers=identifiers,
        tags=tag_list,
        publishers=pub_list,
        series=series_list,
        series_index=row["series_index"],
        rating=rating_val,
        ratings=rating_list,
        pubdate=pubdate,
        has_cover=bool(row["has_cover"]),
        reader_list=[
            fmt.lower()
            for fmt in row["formats"] or []
            if fmt.lower() in _READER_FORMATS
        ],
        audio_entries=[
            fmt.lower() for fmt in row["formats"] or [] if fmt.lower() in _AUDIO_FORMATS
        ],
        read_status=False,
        read_status_label=None,
        is_archived=False,
        path=row["path"],
        custom_columns=custom_columns,
        **custom_values,
    )


def grid(
    page,
    ids,
    sort=("sort",),
    descending=False,
    per_page=None,
    include_comments=False,
):
    """(entries, pagination) for one page of the given book-id set.

    `ids=None` means the whole library; an EMPTY set means an empty page.
    Sorted by Calibre's title-sort unless the caller passes a sort shape
    (see SEARCH_SORTS). `sort=("ids",)` is cquarry's caller-order mode
    (1.21): rows come back in the caller's id sequence — a duplicated id
    keeps its first slot, ids the library no longer holds are skipped —
    which retired this grid's fork-side re-sort shim.
    """
    per_page = per_page or config.config_books_per_page or 60
    quarry_db = quarry()
    # None means the whole library; an EMPTY set means an empty page. A
    # bare `if ids` would render every book for a saved search that
    # matches nothing (the falsy-empty trap the saved-search contract
    # explicitly guards against).
    wanted = None if ids is None else list(ids)
    all_rows = quarry_db.list_books(ids=wanted, sort=sort, descending=descending)
    total = len(all_rows)
    offset = (max(1, page) - 1) * per_page
    rows = all_rows[offset : offset + per_page]

    status = _read_status_map()
    comments = None
    if include_comments:
        try:
            comments = quarry_db.get_comments()
        except Exception:
            comments = None
    # One cached read carries the page's stored format sizes (cquarry
    # 2.10.0 #139; Carrel tracker #12): feed.xml's length attribute and the
    # size lines used to fall back to a per-format get_formats() query the
    # first time each one was asked. The lazy _Data fallback stays for a
    # book the bulk map does not carry (an unresolvable legacy row).
    try:
        formats_bulk = quarry_db.get_formats_bulk([row["id"] for row in rows])
    except Exception:
        formats_bulk = {}
    entries = [
        GridEntry(
            row,
            status.get(row["id"], False),
            comments_map=comments,
            formats_map=formats_bulk.get(row["id"], {}),
        )
        for row in rows
    ]
    return entries, GridPagination(max(1, page), per_page, total)
