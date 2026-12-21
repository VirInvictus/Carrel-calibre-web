# -*- coding: utf-8 -*-

# Category browser (Carrel spec 4.4).
#
# The library's taxonomy is a dot hierarchy (Fic.Fantasy.Epic), three levels
# deep across 426 tags under Fic, NonFic and Gaming. Stock calibre-web's
# /category/<id> shows only books carrying that exact tag, which is the wrong
# shape here: browsing "Fic.Fantasy" should include everything beneath it.
#
# So counts and membership both roll descendants up, matching cquarry's
# anchored hierarchical semantics (tags:Fic.Fantasy covers Fic.Fantasy and
# anything prefixed Fic.Fantasy.). Membership comes from one pass over the
# tag link table rather than a search per tag, and is cached through
# the same LibraryCache rule as wings.py (mtime plus identity UUID).

from flask import Blueprint, abort
from flask_babel import gettext as _

from . import logger
from . import quarry_grid
from .library_cache import LibraryCache, library_path
from .render_template import render_title_template
from .usermanagement import login_required_if_no_ano

categories = Blueprint("categories", __name__)
log = logger.create()


def _rollup():
    """tag path -> frozenset of book ids, for every node including implied ones.

    Only leaf tags are assigned in this library: "Fic.Fantasy.Epic.Gods"
    exists, "Fic.Fantasy" does not. The intermediate levels are implied by the
    dot path, so every prefix of every tag becomes a browsable node and
    accumulates its descendants' books. That is the same rule cquarry applies
    for `tags:Fic.Fantasy`, so the browser and the search agree.
    """
    # The Phase 7 swap moved the pairs onto cquarry's cached rows; cquarry
    # 1.25 then promoted the whole implied-prefix rule to
    # CalibreDB.tag_rollup_ids, and the 0.6.43 consumer wave retired this
    # file's private loop onto it. The build opens its own handle and
    # closes it: a stale-while-revalidate background rebuild runs off the
    # request thread, and a sqlite3 connection may not cross threads (the
    # library_cache docstring), so builds reach the library through nothing
    # shared.
    from cquarry.db import CalibreDB

    with CalibreDB(library_path()) as quarry_db:
        return quarry_db.tag_rollup_ids()


def _tree(names):
    """Nested {label: {"name": full_or_None, "children": {...}}} from dot paths."""
    # hierarchy_components is cquarry's own split (the shared clean-hierarchy
    # rule): a value that does not form a clean hierarchy comes back as ONE
    # level, so a dirty tag's opaque key ("A..B", cquarry #196) renders as a
    # single node instead of an empty-label level between A and B, and never
    # merges with a clean "A.B".
    from cquarry.helpers import hierarchy_components

    root = {}
    for name in names:
        node = root
        parts = hierarchy_components(name)
        for i, part in enumerate(parts):
            entry = node.setdefault(part, {"name": None, "children": {}})
            if i == len(parts) - 1:
                entry["name"] = name
            node = entry["children"]
    return root


def _rebuild():
    members = _rollup()
    tree = _tree(sorted(members))
    log.info("Category tree rebuilt: %d tags", len(members))
    # The sidebar's flattened list goes in the cache entry too. It is a walk
    # over every node and every implied prefix, it depends on nothing but the
    # tree and the counts fixed here, and the sidebar renders on every single
    # page: recomputing it per request was the one part of this module that
    # ignored its own cache.
    return tree, members, _as_list(tree, members)


_cache = LibraryCache(_rebuild)


def _build():
    """(tree, members), rebuilt when metadata.db changes."""
    tree, members, _nav = _cache.get()
    return tree, members


def _nav_tree():
    """The sidebar's pre-walked tree, built once per library change."""
    return _cache.get()[2]


def _as_list(node, counts, prefix=""):
    """Nested dicts -> sorted list the template can walk. `key` is the
    node's full dot path even for implied branches, whose `name` is None:
    cattree.js keys its localStorage on data-cat, and every implied branch
    used to render the literal "None", collapsing them into one key."""
    out = []
    for label, entry in sorted(node.items()):
        name = entry["name"]
        path = prefix + label
        out.append(
            {
                "label": label,
                "name": name,
                "key": name or path,
                "count": len(counts.get(name, ())) if name else 0,
                "children": _as_list(entry["children"], counts, path + "."),
            }
        )
    return out


@categories.app_context_processor
def inject_categories():
    try:
        return {"category_tree": _nav_tree()}
    except Exception as ex:
        log.error("Category tree unavailable: %s", ex)
        return {"category_tree": []}


@categories.route("/categories/<path:name>", defaults={"page": 1})
@categories.route("/categories/<path:name>/page/<int:page>")
@login_required_if_no_ano
def show_category(name, page):
    try:
        _unused, counts = _build()
    except Exception as ex:
        # an unreadable library is not a bad address: answer the instance's
        # standard degraded status (the /search and /statistics convention),
        # and keep 404 for a genuinely unknown category below
        log.error("Category tree unavailable: %s", ex)
        abort(503)
    ids = counts.get(name)
    if ids is None:
        # case-insensitive like wings and saved searches (Phase 13); the
        # canonical spelling drives the title and the active marker
        key = next((k for k in counts if k.lower() == name.lower()), None)
        if key is None:
            abort(404)
        name, ids = key, counts[key]
    entries, pagination = quarry_grid.grid(page, ids)
    return render_title_template(
        "index.html",
        random=None,
        entries=entries,
        pagination=pagination,
        title=_("Category: %(name)s", name=name),
        page="categories",
        category_active=name,
    )
