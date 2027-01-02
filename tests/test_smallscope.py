# -*- coding: utf-8 -*-

# Tests for the smallscope adaptations (Carrel spec 5-8):
# enum read column (read-only), mode=ro library guarantee, trimmed routes,
# and Wings. Runs the real Flask app against a fixture metadata.db in a
# throwaway CALIBRE_DBPATH; never touches a real library.
#
# Run from the repo root:  ~/.local/share/carrel/venv/bin/python -m unittest discover -s tests

import hashlib
import os
import sqlite3
import re
import sys
import tempfile
import pathlib
import unittest

# cps's cli parser reads sys.argv at create_app time; hide unittest's args.
sys.argv = ["cps.py"]

# CALIBRE_DBPATH must point at the sandbox BEFORE cps is imported.
_TMP = tempfile.mkdtemp(prefix="cw_smallscope_test_")
os.environ["CALIBRE_DBPATH"] = _TMP

LIB = os.path.join(_TMP, "library")
os.makedirs(LIB)
DBPATH = os.path.join(LIB, "metadata.db")

# One import of one module: importing it both bare (`import fixture`, resolved
# via the tests dir) and package-qualified loaded it twice under two names.
from cquarry.helpers import unpipe_author  # noqa: E402

from tests import fixture  # noqa: E402

fixture.build_fixture(DBPATH)

from cps import calibre_db, config, create_app, ub  # noqa: E402

app = create_app()
app.config["WTF_CSRF_ENABLED"] = False

# Mirror main()'s registration (minus kobo/oauth/gdrive specials and the
# web server). Keep in sync with cps/main.py when rebasing.
from cps.about import about  # noqa: E402
from cps.admin import admi  # noqa: E402
from cps.basic import basic  # noqa: E402
from cps.editbooks import editbook  # noqa: E402
from cps.jinjia import jinjia  # noqa: E402
from cps.opds import opds  # noqa: E402
from cps.remotelogin import remotelogin  # noqa: E402
from cps.search import search  # noqa: E402
from cps.search_metadata import meta  # noqa: E402
from cps.shelf import shelf  # noqa: E402
from cps.categories import categories  # noqa: E402
from cps.palette import palette  # noqa: E402
from cps.series_info import series_info  # noqa: E402
from cps.quarry_grid import quarry_grid  # noqa: E402
from cps.reading_shelf import reading_shelf  # noqa: E402
from cps.stats import statistics  # noqa: E402
from cps.single_user import install as install_single_user  # noqa: E402
from cps.smallscope import (  # noqa: E402
    read_column_is_enum,
    seal_browse_surfaces,
    trim,
)
from cps.tasks_status import tasks  # noqa: E402
from cps.web import web  # noqa: E402
from cps.wings import wings  # noqa: E402
from cps.reader_state import reader_state  # noqa: E402
from cps.saved_searches import saved_searches  # noqa: E402
from cps.page_count import page_count  # noqa: E402

trim(tasks, shelf, editbook, remotelogin)
install_single_user(app)
seal_browse_surfaces(app)
for blueprint in (
    search,
    tasks,
    web,
    basic,
    opds,
    jinjia,
    about,
    wings,
    shelf,
    admi,
    remotelogin,
    meta,
    editbook,
    palette,
    categories,
    statistics,
    series_info,
    reading_shelf,
    quarry_grid,
    saved_searches,
    reader_state,
    page_count,
):
    app.register_blueprint(blueprint)

# Point the instance at the fixture library, link the enum column, keep
# Carrel's own sheet (caliBlur has been off since Phase 8) and enable the
# Read/Unread sidebar sections for admin.
config.config_calibre_dir = LIB
config.config_read_column = 2
config.config_theme = 0  # Carrel owns the sheet since Phase 8; caliBlur is off
# Mirror the live instance (embed metadata off): with the module default
# (True) plus auto-detected /opt/calibre binaries, /download would invoke
# the real calibredb export against the fixture, whose triggerless schema
# calibre rebuilds destructively (books emptied). Downloads in tests must
# serve held files only, exactly as the deployment does.
config.config_embed_metadata = False
config.save()
# Bind the config to the library; sessions connect lazily per request.
calibre_db.update_config(config, LIB, ub.app_DB_path)
# Force one connect so cc_classes is populated before the first test request
# (get_book_read_archived consults cc_classes before touching the session).
with app.test_request_context("/"):
    assert calibre_db.session is not None, "fixture library failed to connect"
with app.app_context():
    user = ub.session.query(ub.User).filter(ub.User.name == "admin").one()
    user.sidebar_view |= 256  # SIDEBAR_READ_AND_UNREAD
    user.sidebar_view &= ~1  # no DETAIL_RANDOM strip: keeps grid assertions exact
    ub.session.commit()


def _md5(path):
    with open(path, "rb") as fh:
        return hashlib.md5(fh.read()).hexdigest()


# One body marker per palette page row: what each fixed destination must
# render for the href to count as reaching its target. Kept beside the
# palette test so a new row and its marker land in the same commit.
PAGE_MARKERS = {
    "/": "Ancillary Justice",
    "/author": "Ann Leckie",
    "/series": "The Broken Earth",
    "/category": "Fic.SciFi",
    "/publisher": "Publishers",
    "/language": "English",
    "/ratings": "Ratings list",
    "/formats": "File formats list",
    "/read/stored": "Ancillary Justice",
    "/unread/stored": "Dune",
    "/archived/stored": "Archived",
    "/statistics": "Statistics",
}


def tearDownModule():
    # create_app starts non-daemon threads (updater, APScheduler); stop them
    # or the interpreter hangs in threading shutdown after the run.
    try:
        from cps.services.background_scheduler import BackgroundScheduler

        if BackgroundScheduler._instance is not None:
            BackgroundScheduler._instance.scheduler.shutdown(wait=False)
    except Exception:
        pass
    try:
        from cps import updater_thread

        updater_thread.stop()
    except Exception:
        pass
    import shutil

    shutil.rmtree(_TMP, ignore_errors=True)


class _ClientCase(unittest.TestCase):
    """The shared harness client, on its own base so subclasses inherit the
    wiring WITHOUT inheriting every test below: TestQuarryExtensions used to
    subclass the base case class, which re-ran all 48 parent tests against
    its own setUp state (108 executions for 60 unique tests)."""

    @classmethod
    def setUpClass(cls):
        # No login: spec 11 authenticates the owner on every request. If the
        # shim regressed, every assertion below would fail on a redirect to a
        # login page that no longer exists.
        cls.client = app.test_client()


class SmallscopeTestCase(_ClientCase):
    # --- enum read column ------------------------------------------------

    def test_read_column_is_enum(self):
        self.assertTrue(read_column_is_enum(2))
        self.assertFalse(read_column_is_enum(5))
        self.assertFalse(read_column_is_enum(99))

    def test_detail_badges_show_enum_state(self):
        expected = {1: "read", 2: "reading", 3: "toread", 4: "dnf"}
        for book_id, state in expected.items():
            page = self.client.get("/book/%d" % book_id).get_data(as_text=True)
            self.assertIn(
                "kngw-status-%s" % state,
                page,
                "book %d should show %s" % (book_id, state),
            )
            self.assertNotIn("have_read_form", page)

    def _detail_columns(self, book_id):
        """{column name: text} as the detail page renders them."""
        page = self.client.get("/book/%d" % book_id).get_data(as_text=True)
        self.assertNotIn("<script>alert(1)", page)
        rendered = {}
        for chunk in page.split('<div class="real_custom_columns">')[1:]:
            text = re.sub(r"<[^>]+>", " ", chunk.split("</div>", 1)[0])
            name, _, value = " ".join(text.split()).partition(":")
            rendered[name] = value.strip()
        return rendered

    def test_detail_shows_custom_columns(self):
        # build_detail carried no custom_column_N, so the template's
        # |length > 0 was false for every column and none ever rendered.
        columns = self._detail_columns(1)
        self.assertNotIn("Status", columns)  # the read column has its badge
        self.assertEqual(columns["Translators"], "Doe, Jane, Ken Liu")
        self.assertEqual(columns["Date read"], "Jan 16, 2026")
        self.assertEqual(columns["LCC"], "PS3612 .E3353")
        self.assertEqual(columns["Stars"], "4")
        self.assertEqual(columns["Cycle"], "Radch [2]")
        self.assertIn("kept", columns["Notes"])
        self.assertEqual(columns["Rereads"], "3")
        self.assertEqual(columns["Byline"], "by Ann Leckie")
        # A template function outside cquarry's evaluator shows nothing,
        # never the unevaluated value.
        self.assertNotIn("Shouted", columns)

    def test_detail_omits_empty_custom_columns_but_keeps_zero(self):
        self.assertEqual(
            self._detail_columns(2),
            {"Rereads": "0", "Byline": "by Ann Leckie"},
        )

    def test_detail_honours_the_ignored_columns_setting(self):
        config.config_columns_to_ignore = "Trans|LCC"
        try:
            columns = self._detail_columns(1)
        finally:
            config.config_columns_to_ignore = None
        self.assertNotIn("Translators", columns)
        self.assertNotIn("LCC", columns)
        self.assertIn("Cycle", columns)

    def test_read_section_is_exactly_the_read_books(self):
        page = self.client.get("/read/stored").get_data(as_text=True)
        self.assertIn("Ancillary Justice", page)
        for title in ("Ancillary Sword", "Dune", "Gardens of the Moon"):
            self.assertNotIn(title, page)

    def test_unread_section_is_everything_else(self):
        page = self.client.get("/unread/stored").get_data(as_text=True)
        self.assertNotIn("Ancillary Justice", page)
        for title in ("Ancillary Sword", "Dune", "Gardens of the Moon"):
            self.assertIn(title, page)

    def test_toggle_refused_and_library_untouched(self):
        before = _md5(DBPATH)
        rv = self.client.post("/ajax/toggleread/1")
        self.assertEqual(rv.status_code, 400)
        self.assertIn("read-only", rv.get_data(as_text=True))
        self.assertEqual(before, _md5(DBPATH))

    def test_bool_column_cannot_write_readonly_library(self):
        # Upstream bool toggle path stays selectable but the mode=ro attach
        # makes the write fail; the library file must be untouched.
        before = _md5(DBPATH)
        config.config_read_column = 5
        try:
            page = self.client.get("/book/1").get_data(as_text=True)
            self.assertIn("have_read_form", page)  # bool path keeps the checkbox
            self.assertNotIn("kngw-status", page)
            rv = self.client.post("/ajax/toggleread/1")
            self.assertEqual(rv.status_code, 400)
        finally:
            config.config_read_column = 2
        self.assertEqual(before, _md5(DBPATH))

    def test_library_attached_readonly(self):
        from sqlalchemy import text
        from sqlalchemy.exc import OperationalError

        with app.app_context():
            with self.assertRaises(OperationalError) as ctx:
                calibre_db.session.execute(
                    text("UPDATE calibre.books SET title='x' WHERE id=1")
                )
                calibre_db.session.commit()
            calibre_db.session.rollback()
            self.assertIn("readonly", str(ctx.exception).lower())

    def test_pooled_connection_carries_the_readonly_attach(self):
        # PRAGMA database_list must show the library attached as `calibre` on
        # the single pooled connection (and app.db as `app_settings`). Beside
        # the refused-UPDATE probe above, this pins spec 7 to the connection
        # itself: a refactor of the StaticPool attach that connected without
        # the mode=ro URI would fail here before any write could succeed.
        from sqlalchemy import text

        with app.app_context():
            rows = calibre_db.session.execute(text("PRAGMA database_list")).fetchall()
        attached = {name: file for (_seq, name, file) in rows}
        self.assertIn("calibre", attached)
        self.assertTrue(
            attached["calibre"].endswith("metadata.db"),
            "library not attached: %r" % attached,
        )
        self.assertIn("app_settings", attached)

    # --- trimmed surface --------------------------------------------------

    def test_trimmed_routes_404(self):
        for url in ("/tasks", "/shelf/1", "/admin/book/1"):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_send_and_convert_chain_is_stubbed(self):
        """No config state can re-enable send/convert (Phase 13).

        The /send route is still routed (the spec removed only the template
        entry point); with SMTP armed and kindle_mail set it used to queue
        ebook-convert, which writes a converted file INTO the library
        folder. The helpers refuse before touching the ORM, so the refusal
        is structural, not a matter of configuration or operation order.
        """
        from cps import helper

        self.assertIn("disabled", helper.send_mail(1, "EPUB", 0, "a@b.c", LIB, "admin"))
        self.assertIn(
            "disabled", helper.convert_book_format(1, LIB, "EPUB", "PDF", "admin")
        )

    def test_metadata_backup_task_refuses(self):
        """TaskBackupMetadata wrote metadata.opf into book folders, fail-closed
        only by operation order (the ro commit errored first). It now refuses
        before touching anything."""
        from cps.tasks.metadata_backup import TaskBackupMetadata

        task = TaskBackupMetadata()
        task.run(None)
        self.assertIn("disabled", task.error or "")

    # --- harness-vs-main parity (Phase 13) ----------------------------------

    def test_harness_registers_every_blueprint_main_does(self):
        """The harness hand-mirrors main()'s blueprint registration and has
        drifted twice, once silently voiding the Phase 8 route cuts. Parse
        main.py's register_blueprint calls with ast and compare in both
        directions: anything main registers unconditionally must be
        registered here, and anything registered here must be in main.

        kobo/kobo_auth/oauth are conditional in main and pinned off below.
        gdrive registers unconditionally in production and is the one
        deliberate omission here; its five routes are never test-exercised.
        """
        import ast
        import inspect
        from flask import Blueprint

        from cps import main as main_mod

        unconditional, conditional = set(), set()

        def collect(stmts, inside_if):
            for stmt in stmts:
                if isinstance(stmt, ast.If):
                    collect(stmt.body, True)
                elif isinstance(stmt, ast.FunctionDef):
                    # getsource(main) wraps the body in a FunctionDef node.
                    collect(stmt.body, inside_if)
                elif (
                    isinstance(stmt, ast.Expr)
                    and isinstance(stmt.value, ast.Call)
                    and isinstance(stmt.value.func, ast.Attribute)
                    and stmt.value.func.attr == "register_blueprint"
                    and isinstance(stmt.value.func.value, ast.Name)
                    and stmt.value.func.value.id == "app"
                    and isinstance(stmt.value.args[0], ast.Name)
                ):
                    target = conditional if inside_if else unconditional
                    target.add(stmt.value.args[0].id)

        collect(ast.parse(inspect.getsource(main_mod.main)).body, False)

        mod = sys.modules[__name__]
        expected, missing = set(), []
        for var in unconditional - {"gdrive"}:
            bp = getattr(mod, var, None)
            if isinstance(bp, Blueprint):
                expected.add(bp.name)
            else:
                missing.append(var)
        self.assertEqual(
            missing, [], "main registers blueprints the harness never imports"
        )
        self.assertEqual(set(app.blueprints), expected)

    def test_kobo_oauth_gdrive_stay_off(self):
        # Spec 6.1/14: kobo sync, oauth and gdrive are off in production and
        # the harness never registers them. Pinned so a rebase that flips one
        # on cannot silently add its routes outside every seal.
        for name in ("kobo", "kobo_auth", "oauth", "gdrive"):
            self.assertNotIn(name, app.blueprints)

    # --- single user (spec 11) ---------------------------------------------

    def test_library_renders_without_any_credential(self):
        # A client that has never seen a cookie, let alone a login form.
        fresh = app.test_client()
        rv = fresh.get("/")
        self.assertEqual(rv.status_code, 200)
        self.assertIn("/book/", rv.get_data(as_text=True))

    def test_credential_paths_are_sealed(self):
        for url in (
            "/login",
            "/logout",
            "/register",
            "/login/",
            "/admin/user/new",
            "/admin/usertable",
        ):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_admin_machinery_surfaces_are_sealed(self):
        """The eight surfaces the credential seal never met (Phase 13).

        The updater pair can replace the checkout with an upstream release;
        the user AJAX trio survives the UI-layer seal (deleting the owner
        bricks the room); /ajax/pathchooser is a directory listing;
        /shutdown and /reconnect are one-request disruptions. Method matters:
        the seal is a before_request guard, so it only fires once routing has
        matched a rule (GET /shutdown is a 405 from routing either way).
        Case and trailing-slash variants must seal identically.
        """
        for method, url in (
            ("POST", "/shutdown"),
            ("GET", "/reconnect"),
            ("GET", "/get_update_status"),
            ("GET", "/get_updater_status"),
            ("POST", "/get_updater_status"),
            ("GET", "/ajax/listusers"),
            ("POST", "/ajax/deleteuser"),
            ("GET", "/ajax/pathchooser/"),
            ("POST", "/ajax/editlistusers/nickname"),
            ("POST", "/SHUTDOWN"),
            ("GET", "/AJAX/ListUsers/"),
        ):
            resp = self.client.open(url, method=method)
            self.assertEqual(resp.status_code, 404, (method, url))

    def test_login_required_pages_pass_through(self):
        # /me carries @login_required upstream. 200 here proves the decorator
        # is satisfied rather than removed.
        self.assertEqual(self.client.get("/me").status_code, 200)

    def test_request_runs_as_the_owning_admin(self):
        from cps.cw_login import current_user

        with app.test_request_context("/"):
            app.preprocess_request()
            self.assertTrue(current_user.is_authenticated)
            self.assertEqual(current_user.name, "admin")

    # --- series awareness --------------------------------------------------

    def test_series_rebuild_opens_its_own_handle(self):
        # Carrel #18: the background rebuild runs on the revalidation
        # thread, so it must derive from a handle it opened and closed
        # itself (the wings idiom) -- never the shared quarry() handle,
        # which is bound to the request thread. Pins the shape in
        # source: no quarry() reach inside _rebuild.
        import inspect

        from cps import series_info

        src = inspect.getsource(series_info._rebuild)
        self.assertNotIn("quarry()", src)
        self.assertIn("CalibreDB(library_path())", src)
        # And it still derives correct data through its own handle.
        from cps.series_info import _rebuild

        with app.test_request_context("/"):
            info = _rebuild()
        self.assertTrue(info, "fixture has a series")

    def test_series_reports_holdings_not_a_guessed_total(self):
        from cps.series_info import _build

        with app.test_request_context("/"):
            info = _build()
        self.assertTrue(info, "fixture has a series")
        # Keyed by series id rather than taking values()[0]: the fixture holds
        # more than one series and dict order would decide what is asserted.
        entry = info[1]
        self.assertEqual(entry["name"], "The Broken Earth")
        # held is what the library actually has. max is the highest index held,
        # never the length of the series, and must not reach the template as a
        # total: the library cannot know how long a series is.
        self.assertEqual(entry["held"], 2)
        self.assertIn("gaps", entry)
        self.assertEqual(info[2]["held"], 1)

    def test_series_index_zero_is_explicit(self):
        # "Book 0" is a real place in a series (prologue-numbered editions
        # use it); index 0.0 must render as #0, not vanish into a falsy
        # check in the module or the template.
        from cps.series_info import carrel_series

        class _Series:
            id = 1

        class _Entry:
            series = [_Series()]
            series_index = 0.0

        with app.test_request_context("/"):
            out = carrel_series(_Entry())
        self.assertEqual(out["index"], 0)
        self.assertIsInstance(out["index"], int)
        # a fractional index still arrives as-is
        _Entry.series_index = 7.5
        with app.test_request_context("/"):
            self.assertEqual(carrel_series(_Entry())["index"], 7.5)

    # --- currently reading (Phase 12) ---------------------------------------

    def test_cover_route_degrades_png_only_covers_to_generic(self):
        # cquarry 1.28.3 resolves cover.jpg ONLY (upstream Calibre reads
        # COVER_FILE_NAME and no other name), so a legacy png-only cover,
        # possible only from cquarry <= 1.28.2 writes, reads as coverless
        # over HTTP and the route serves the generic cover: exactly what
        # Calibre's own GUI shows for such a book. The heal is one cquarry
        # set_cover call on the library side; this fork never performs it.
        # The fixture covers are all has_cover=0 and file-less, so give
        # book 2 a png-only cover and flip its flag, then ask for it.
        from cps.constants import STATIC_DIR

        con = sqlite3.connect(LIB + "/metadata.db")
        try:
            con.execute("UPDATE books SET has_cover = 1 WHERE id = 2")
            con.commit()
        finally:
            con.close()
        cover_dir = pathlib.Path(LIB) / "a" / "b (2)"
        cover_dir.mkdir(parents=True, exist_ok=True)
        (cover_dir / "cover.png").write_bytes(b"\x89PNG fake")
        try:
            app.config["TESTING"] = True  # propagate the error if it 500s
            resp = self.client.get("/cover/2")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("image/jpeg", resp.headers["Content-Type"])
            self.assertEqual(
                resp.data,
                (pathlib.Path(STATIC_DIR) / "generic_cover.jpg").read_bytes(),
            )
        finally:
            app.config["TESTING"] = False
            (pathlib.Path(LIB) / "a" / "b (2)" / "cover.png").unlink()
            con = sqlite3.connect(LIB + "/metadata.db")
            try:
                con.execute("UPDATE books SET has_cover = 0 WHERE id = 2")
                con.commit()
            finally:
                con.close()

    def test_cover_route_survives_a_dying_library_handle(self):
        """A background revalidation swapping the shared handle mid-query
        must degrade the tile to the generic cover, never a 500 (0.6.47):
        the same convention the get_cover_path call below it follows."""
        from cps import library_cache
        from cps.constants import STATIC_DIR

        def _boom():
            raise sqlite3.ProgrammingError("Cannot operate on a closed database.")

        orig = library_cache.quarry
        library_cache.quarry = _boom
        try:
            app.config["TESTING"] = True  # propagate the error if it 500s
            resp = self.client.get("/cover/1")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("image/jpeg", resp.headers["Content-Type"])
            self.assertEqual(
                resp.data,
                (pathlib.Path(STATIC_DIR) / "generic_cover.jpg").read_bytes(),
            )
        finally:
            library_cache.quarry = orig
            app.config["TESTING"] = False

    def test_opds_new_feed_is_valid_xml_with_full_entries(self):
        # The OPDS swap: the newest feed parses as XML and each entry
        # carries the uuid, content block, and acquisition links KOReader
        # consumes.
        import xml.etree.ElementTree as ET

        resp = self.client.get(
            "/opds/new", headers={"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("atom+xml", resp.headers["Content-Type"])
        root = ET.fromstring(resp.get_data(as_text=True))
        ns = "{http://www.w3.org/2005/Atom}"
        entries = root.findall(f"{ns}entry")
        self.assertTrue(entries)
        first = entries[0]
        self.assertTrue(first.find(f"{ns}title").text)
        uuid_el = first.find(f"{ns}id")
        self.assertTrue(uuid_el.text.startswith("urn:uuid:"))
        self.assertIsNotNone(first.find(f"{ns}content"))
        acq = [
            link
            for link in first.findall(f"{ns}link")
            if "acquisition" in (link.get("rel") or "")
        ]
        self.assertTrue(acq)

    def test_opds_search_feed_resolves_the_cquarry_grammar(self):
        import xml.etree.ElementTree as ET

        resp = self.client.get(
            "/opds/search/tags%3AFic.SciFi",
            headers={"Authorization": "Basic YWRtaW46YWRtaW4xMjM="},
        )
        self.assertEqual(resp.status_code, 200)
        root = ET.fromstring(resp.get_data(as_text=True))
        ns = "{http://www.w3.org/2005/Atom}"
        titles = [e.find(f"{ns}title").text for e in root.findall(f"{ns}entry")]
        self.assertIn("Ancillary Justice", titles)
        self.assertIn("Dune", titles)
        self.assertNotIn("Gardens of the Moon", titles)

    def test_opds_search_feed_degrades_and_caps(self):
        """Phase 13: a bad query is an empty feed, not a 500, and the feed
        pages at the configured books-per-page via the existing rel="next"
        instead of rendering every match in one unbounded response."""
        import xml.etree.ElementTree as ET

        auth = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        ns = "{http://www.w3.org/2005/Atom}"
        # an unclosed quote is a parse error for the grammar
        resp = self.client.get("/opds/search/author%3A%22Unclosed", headers=auth)
        self.assertEqual(resp.status_code, 200)
        root = ET.fromstring(resp.get_data(as_text=True))
        self.assertEqual(root.findall(f"{ns}entry"), [])

        # a garbage offset degrades to the first page instead of a 500
        resp = self.client.get("/opds/new?offset=abc", headers=auth)
        self.assertEqual(resp.status_code, 200)

        # broad match + tiny page size: capped entries and a next link
        old = config.config_books_per_page
        config.config_books_per_page = 2
        try:
            resp = self.client.get("/opds/search/tags%3AFic", headers=auth)
            self.assertEqual(resp.status_code, 200)
            body = resp.get_data(as_text=True)
            root = ET.fromstring(body)
            self.assertEqual(len(root.findall(f"{ns}entry")), 2)
            self.assertIn('rel="next"', body)
        finally:
            config.config_books_per_page = old

    def test_opds_letter_indexes_render(self):
        auth = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        for path in ("/opds", "/opds/author", "/opds/series", "/opds/category"):
            resp = self.client.get(path, headers=auth)
            self.assertEqual(resp.status_code, 200, path)
            # navigation feeds carry letter elements ("00" = All) or entries
            data = resp.get_data(as_text=True)
            self.assertIn("<entry>", data, path)

    def test_opds_entity_feeds_resolve_through_cquarry(self):
        """The letter drilldowns and the publisher/rating/format/language
        feeds read cquarry's cached rows now; the ORM query machinery is
        gone from every live feed but the app-DB shelf surfaces and the
        Calibre-Companion JSON."""
        import xml.etree.ElementTree as ET

        auth = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        ns = "{http://www.w3.org/2005/Atom}"

        def titles(path):
            root = ET.fromstring(
                self.client.get(path, headers=auth).get_data(as_text=True)
            )
            return [e.find(f"{ns}title").text for e in root.findall(f"{ns}entry")]

        # the author drilldown pages entities by their sort's letter
        self.assertEqual(titles("/opds/author/letter/L"), ["Ann Leckie"])
        # series and categories filter the same way
        self.assertEqual(titles("/opds/series/letter/B"), ["The Broken Earth"])
        self.assertEqual(
            sorted(titles("/opds/category/letter/F")),
            ["Fic.Fantasy.Epic", "Fic.SciFi", "Fic.SciFi.Space"],
        )
        # "00" is All
        self.assertEqual(len(titles("/opds/author/letter/00")), 3)
        # publisher and rating indexes render valid feeds (the fixture has
        # neither publisher nor rating rows: empty, not 500s)
        self.assertEqual(titles("/opds/publisher"), [])
        self.assertEqual(titles("/opds/ratings"), [])
        # the format index rolls the data table up; the language feed
        # resolves a language id to its books
        self.assertEqual(titles("/opds/formats"), ["EPUB", "MP3"])
        self.assertEqual(len(titles("/opds/language/1")), 4)

    def test_opds_language_index_shows_names_not_codes(self):
        import xml.etree.ElementTree as ET

        auth = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        root = ET.fromstring(
            self.client.get("/opds/language", headers=auth).get_data(as_text=True)
        )
        ns = "{http://www.w3.org/2005/Atom}"
        titles = [e.find(f"{ns}title").text for e in root.findall(f"{ns}entry")]
        self.assertEqual(titles, ["English"])

    def test_opds_feeds_survive_a_zero_books_per_page(self):
        """config_books_per_page=0 used to ZeroDivision-error the feeds'
        pagination arithmetic; every live feed clamps now."""
        auth = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        old = config.config_books_per_page
        config.config_books_per_page = 0
        try:
            for path in (
                "/opds/new",
                "/opds/books",
                "/opds/books/letter/00",
                "/opds/author",
                "/opds/author/letter/L",
                "/opds/series/letter/B",
                "/opds/category/letter/F",
                "/opds/publisher",
                "/opds/ratings",
                "/opds/formats",
                "/opds/language",
                "/opds/language/1",
                "/opds/search/Dune",
                "/opds/readbooks",
                "/opds/unreadbooks",
            ):
                resp = self.client.get(path, headers=auth)
                self.assertEqual(resp.status_code, 200, path)
        finally:
            config.config_books_per_page = old

    def test_entity_urls_without_an_id_404_not_render_entity_1(self):
        # /series/2 puts the id in sort_param and the defaults loop handed
        # book_id 1, so the page rendered The Broken Earth and looked fine
        # doing it. The fixture carries a second series precisely so id != 1
        # can detect the trap; the hardening is: no id, no page.
        for url in (
            "/series/2",
            "/author/stored",
            "/category/stored",
            "/language/stored",
        ):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        # non-entity datas keep their defaulted id
        self.assertEqual(self.client.get("/read/stored").status_code, 200)
        self.assertEqual(self.client.get("/archived/stored").status_code, 200)
        # the correctly-shaped entity page still renders entity 2
        page = self.client.get("/series/stored/2").get_data(as_text=True)
        self.assertIn("Dune", page)
        self.assertNotIn("The Broken Earth", page)

    def test_downloads_page_prune_never_eats_other_pages(self):
        """render_downloaded_books built its prune set from the rendered
        page but walked every download id: opening page 1 of a paged
        download history deleted every later page's Downloads record. The
        prune now asks the library which downloads still exist."""
        from cps import ub as ub_mod

        with app.app_context():
            owner = (
                ub_mod.session.query(ub_mod.User)
                .filter(ub_mod.User.name == "admin")
                .one()
            )
        self.assertEqual(owner.id, 1, "the route's defaulted user id is 1")
        old = config.config_books_per_page
        config.config_books_per_page = 1  # books 1 and 3 land on different pages
        with app.app_context():
            for book_id in (1, 3, 999):  # 999 left the library: a true orphan
                ub_mod.session.add(ub_mod.Downloads(user_id=owner.id, book_id=book_id))
            ub_mod.session.commit()
        try:
            resp = self.client.get("/download/stored")
            self.assertEqual(resp.status_code, 200)
            with app.app_context():
                surviving = {
                    row[0]
                    for row in ub_mod.session.query(ub_mod.Downloads.book_id).all()
                }
            # book 3 renders on page 2; page 1's render must not prune it
            self.assertIn(3, surviving)
            # the vanished book's record is the only one that goes
            self.assertNotIn(999, surviving)
        finally:
            config.config_books_per_page = old
            with app.app_context():
                ub_mod.session.query(ub_mod.Downloads).filter(
                    ub_mod.Downloads.book_id.in_((1, 3))
                ).delete(synchronize_session=False)
                ub_mod.session.commit()

    def test_audio_listen_page_renders_archived_or_not(self):
        """The audio branch resolved the book through get_filtered_book,
        whose default filters hide archived books, and never passed the
        template its cc/books_shelfs: every Listen click died on
        UndefinedError, archived books loudest. The page renders from the
        cquarry surface now, and the app DB's archive state reaches the
        template as the read-only flag it is."""
        from cps import ub as ub_mod

        resp = self.client.get("/read/3/mp3")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Dune", resp.get_data(as_text=True))

        with app.app_context():
            owner = (
                ub_mod.session.query(ub_mod.User)
                .filter(ub_mod.User.name == "admin")
                .one()
            )
            ub_mod.session.add(
                ub_mod.ArchivedBook(user_id=owner.id, book_id=3, is_archived=True)
            )
            ub_mod.session.commit()
        try:
            resp = self.client.get("/read/3/mp3")
            self.assertEqual(resp.status_code, 200)
            body = resp.get_data(as_text=True)
            self.assertIn("Dune", body)
            self.assertIn("archived_cb", body)
            self.assertIn("checked disabled", body)
        finally:
            with app.app_context():
                ub_mod.session.query(ub_mod.ArchivedBook).filter(
                    ub_mod.ArchivedBook.book_id == 3
                ).delete()
                ub_mod.session.commit()

    # --- reading-position sync (0.6.42; the continue row retired 0.6.45) -----

    def test_latest_position_prefers_format_then_recency(self):
        from cps.reader_state import latest_position

        # book 1: kobo at epoch 100, phone at epoch 200 (fixture rows)
        self.assertEqual(latest_position(1, "EPUB"), "epubcfi(/6/9)")
        self.assertEqual(latest_position(1), "epubcfi(/6/9)")
        self.assertIsNone(latest_position(3, "EPUB"))  # no rows at all
        self.assertIsNone(latest_position(999))

    def test_reader_opens_at_the_device_position_without_a_bookmark(self):
        # The harness never sets an app-DB bookmark, so the reader page
        # must carry the library's latest CFI for the epub.js reader to
        # open at; books without device positions carry none.
        page = self.client.get("/read/1/epub").get_data(as_text=True)
        self.assertIn("epubcfi(/6/9)", page)
        page = self.client.get("/read/3/epub").get_data(as_text=True)
        self.assertIn('libraryCfi: ""', page)

    def _with_positions(self, rows, check):
        from unittest import mock

        from cps import reader_state

        quarry = mock.Mock()
        quarry.get_last_read_positions.return_value = rows
        with mock.patch.object(reader_state, "_quarry", return_value=quarry):
            check(reader_state.latest_position)

    def test_latest_position_answers_a_range_with_its_start(self):
        rows = [
            {"format": "EPUB", "epoch": 2, "cfi": "epubcfi(/6/4!/4,/2/1:3,/6/1:9)"},
            {"format": "EPUB", "epoch": 1, "cfi": "epubcfi(/6/2)"},
        ]
        self._with_positions(
            rows,
            lambda latest: self.assertEqual(
                latest(1, "EPUB"), "epubcfi(/6/4!/4/2/1:3)"
            ),
        )

    def test_latest_position_omits_an_invalid_fragment(self):
        # The newest row decides: an older one would silently reopen the book
        # somewhere the reader has already left.
        for bad in ("epubcfi(/6/4", "/6/4", "epubcfi(/6/4)tail", "page 12", 7):
            rows = [
                {"format": "EPUB", "epoch": 2, "cfi": bad},
                {"format": "EPUB", "epoch": 1, "cfi": "epubcfi(/6/2)"},
                {"format": "KEPUB", "epoch": 3, "cfi": "epubcfi(/6/8)"},
            ]

            def check(latest):
                self.assertIsNone(latest(1, "EPUB"), bad)
                self.assertEqual(latest(1, "KEPUB"), "epubcfi(/6/8)")

            self._with_positions(rows, check)

    def test_browser_bookmark_beats_the_device_position(self):
        from cps import ub as ub_mod

        with app.app_context():
            owner = (
                ub_mod.session.query(ub_mod.User)
                .filter(ub_mod.User.name == "admin")
                .one()
            )
            ub_mod.session.add(
                ub_mod.Bookmark(
                    user_id=owner.id,
                    book_id=1,
                    format="EPUB",
                    bookmark_key="epubcfi(/6/2)",
                )
            )
            ub_mod.session.commit()
        try:
            page = self.client.get("/read/1/epub").get_data(as_text=True)
            self.assertIn('bookmark: "epubcfi(/6/2)"', page)
            self.assertIn('libraryCfi: ""', page)
        finally:
            with app.app_context():
                ub_mod.session.query(ub_mod.Bookmark).filter(
                    ub_mod.Bookmark.book_id == 1
                ).delete()
                ub_mod.session.commit()

    def test_continue_reading_row_is_retired(self):
        # last_read_positions' only writer in this library is the desktop
        # viewer, whose rows are preview opens, not reading; the row they
        # fed ranked those. The browser reader's position seed
        # (latest_position) is the one consumer that keeps the table.
        from cps import reader_state

        self.assertFalse(hasattr(reader_state, "continue_reading"))
        page = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("Continue reading", page)

    def test_basic_page_searches_through_the_cquarry_grammar(self):
        # The /basic fallback now speaks the one grammar (spec 13): a
        # field-prefixed query resolves and pages through quarry_grid.
        resp = self.client.get("/basic?query=tags:Fic.SciFi")
        self.assertEqual(resp.status_code, 200)
        page = resp.get_data(as_text=True)
        self.assertIn("Ancillary Justice", page)
        self.assertIn("Dune", page)
        # A cquarry ParseException degrades to an empty result page, not 500.
        resp = self.client.get("/basic?query=authors%3A%22Unclosed")
        self.assertEqual(resp.status_code, 200)

    def test_quoted_operands_bind_to_their_operator(self):
        # cquarry 1.29.6 quoted-operand binding (Carrel#5): a quoted operand
        # stays ONE query bound to its operator prefix. On 1.29.0 the quotes
        # were stripped from the operand text: the two-word title regex
        # matched nothing, a quoted relational date raised SearchError on an
        # empty date string, and the hierarchical-exact quoted tag matched
        # nothing. All three resolve for real now; the tag query answers the
        # Fic.SciFi family (books 1-3, the same set the fixture's quoted
        # hierarchical saved search answers).
        from cps.carrel_search import resolve

        with app.app_context():
            self.assertEqual(sorted(resolve('title:~"Ancillary Justice"')), [1])
            self.assertEqual(sorted(resolve('pubdate:>"2013-01-01"')), [1, 2, 3, 4])
            self.assertEqual(sorted(resolve('tags:=."Fic.SciFi"')), [1, 2, 3])

    def test_nested_quantifier_regex_is_refused(self):
        # safe_regex (cquarry 2.17.2, VirInvictus/cquarry#169; the search
        # bar's opt-in, Carrel#17 landing #14's Option A end state): the
        # bar's terms are untrusted request input, and a quoted ~ pattern
        # with an unbounded quantifier nested inside another holds the GIL
        # for the whole backtracking match, so one request stalls every
        # thread and no in-process timeout can cut it short. The engine
        # refuses those shapes before matching; resolve() renders the
        # refusal as SearchError, the same answer any unparseable query
        # gets. Red on the 1.32.0 pin (no screen, no keyword).
        from cps.carrel_search import SearchError, resolve

        with app.app_context():
            with self.assertRaises(SearchError):
                resolve('title:~"^(a+)+$"')
            # ordinary regex searches keep working, including the spec's
            # named grouped-alternation shape (no quantifiers, no screen)
            self.assertEqual(sorted(resolve('title:~"Ancillary Justice"')), [1])
            self.assertIsInstance(resolve('tags:"~(Fantasy|SciFi)"'), list)

    def test_refused_regex_answers_every_route_without_a_500(self):
        # Carrel#14's route criterion: the refused pattern reaches the user
        # as each route's existing bad-query answer (the friendly search
        # error on /search, an empty result set on /basic, an empty OPDS
        # feed), never a 500 and never results.
        import xml.etree.ElementTree as ET
        from urllib.parse import quote

        bad = 'title:~"^(a+)+$"'
        # /search is a redirect route: ?query= forwards to the books_list
        # results page, where the friendly error renders.
        page = self.client.get(
            "/search", query_string={"query": bad}, follow_redirects=True
        )
        self.assertEqual(page.status_code, 200)
        self.assertIn("safe_regex", page.get_data(as_text=True))
        basic = self.client.get("/basic", query_string={"query": bad})
        self.assertEqual(basic.status_code, 200)
        self.assertNotIn("Dune", basic.get_data(as_text=True))
        auth = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        ns = "{http://www.w3.org/2005/Atom}"
        resp = self.client.get(f"/opds/search/{quote(bad, safe='')}", headers=auth)
        self.assertEqual(resp.status_code, 200)
        root = ET.fromstring(resp.get_data(as_text=True))
        self.assertEqual(root.findall(f"{ns}entry"), [])

    def test_quarry_grid_pages_and_shims(self):
        # The cquarry-backed grid: title-sort order, the Books attribute
        # surface index.html renders, the entry[2] read badge, and the
        # pagination shim's Flask shape.
        from cps.quarry_grid import grid

        entries, pagination = grid(1, {1, 2, 3, 4})
        titles = [e.Books.title for e in entries]
        # title-sort order: Ancillary Justice, Ancillary Sword, Dune,
        # Gardens of the Moon (the fixture's b.sort values).
        self.assertEqual(titles, sorted(titles))
        dune = next(e for e in entries if e.Books.title == "Dune")
        self.assertEqual(dune[2], False)  # unread: no cc2 row
        sword = next(e for e in entries if e.Books.title == "Ancillary Sword")
        self.assertEqual(sword[2], "Reading")
        # authors surface (id for the browse link, raw name for display)
        a = sword.Books.authors[0]
        self.assertEqual(a.name, "Ann Leckie")
        self.assertIsInstance(a.id, int)
        # ratings + series surfaces
        justice = next(e for e in entries if e.Books.title == "Ancillary Justice")
        self.assertEqual(justice.Books.ratings, [])  # fixture carries no ratings
        self.assertEqual(justice.Books.series[0].name, "The Broken Earth")
        self.assertIsInstance(justice.Books.series[0].id, int)
        # data surface (formats)
        self.assertIn("EPUB", [d.format for d in sword.Books.data])
        # pagination shim: a fixture page count of 4 with a 60-per-page
        # default means a single page, no neighbors.
        self.assertFalse(pagination.has_prev)
        self.assertFalse(pagination.has_next)

    def test_quarry_grid_pagination_shim(self):
        from cps.quarry_grid import GridPagination

        small = GridPagination(1, 60, 130)
        self.assertFalse(small.has_prev)
        self.assertTrue(small.has_next)
        # 130 books over 60-per-page is 3 pages: too few for an ellipsis.
        self.assertEqual(list(small.iter_pages()), [1, 2, 3])
        # 20 single-book pages with the reader on page 3: edges + window,
        # and an ellipsis gap on each side of the window.
        big = GridPagination(3, 1, 20)
        pages = list(big.iter_pages())
        self.assertIn(None, pages)
        self.assertEqual([n for n in pages if n is not None][-1], 20)
        self.assertIn(3, pages)
        self.assertTrue(big.has_prev)
        self.assertTrue(big.has_next)

    def test_grid_prefetches_format_sizes_bulk(self):
        """Carrel tracker #12 (cquarry 2.10.0 #139): the page's stored
        format sizes arrive through one get_formats_bulk() read injected
        as the _Data size, instead of a per-format get_formats() query
        the first time each feed length or size line asks. The injected
        value is the stored size the lazy fallback would have answered."""
        from cps.quarry_grid import grid

        entries, pagination = grid(1, {1, 2, 3, 4})
        self.assertTrue(entries)
        dune = next(e for e in entries if e.Books.title == "Dune")
        datas = dune.Books.data
        self.assertTrue(datas)
        from cps.library_cache import quarry

        fmts = quarry().get_formats(dune.Books.id) or {}
        for data in datas:
            self.assertIsNotNone(data._size, "bulk map must carry the size")
            self.assertEqual(
                data.uncompressed_size,
                (fmts.get(data.format) or {}).get("size_bytes"),
            )

    def test_reading_shelf_lists_exactly_the_reading_books(self):
        from cps import reading_shelf

        with app.test_request_context("/"):
            shelf = reading_shelf._build()
        # the fixture marks book 2 (and only book 2) Reading
        self.assertEqual([b["title"] for b in shelf], ["Ancillary Sword"])
        self.assertEqual(shelf[0]["author"], "Leckie, Ann")
        self.assertEqual(shelf[0]["href"], "/book/2")

    def test_reading_shelf_template_renders_on_the_front_page(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Currently reading", resp.data)
        self.assertIn(b"Ancillary Sword", resp.data)

    # --- phase 12 sweep ------------------------------------------------------

    def test_sealed_routes_ignore_case(self):
        # seal_browse_surfaces normalizes the path: /Hot/ must 404 exactly
        # like /hot/ does.
        for path in ("/HOT", "/Hot", "/Discover"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 404, path)

    def test_library_cache_serializes_builds(self):
        import threading
        import time

        from cps.library_cache import LibraryCache

        calls = []

        def build():
            calls.append(1)
            time.sleep(0.05)
            return len(calls)

        cache = LibraryCache(build)
        threads = [threading.Thread(target=cache.get) for _ in range(4)]
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        # The lock serializes get(): one build, four consumers of the same
        # value. Without it, four stale-mtime races meant four builds.
        self.assertEqual(len(calls), 1)

    def test_library_cache_serves_stale_while_revalidating(self):
        """0.6.47: a moved signature answers from the last good value and
        re-derives in the background; flush() is the synchronous escape."""
        import time

        from cps.library_cache import LibraryCache

        calls = {"n": 0}

        def build():
            calls["n"] += 1
            return calls["n"]

        cache = LibraryCache(build)
        self.assertEqual(cache.get(), 1)  # cold: inline build

        os.utime(DBPATH)
        started = time.monotonic()
        self.assertEqual(cache.get(), 1)  # stale served, no inline rebuild
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(calls["n"], 1)  # nothing rebuilt yet

        self.assertEqual(cache.flush(), 2)  # synchronous re-derivation
        self.assertEqual(cache.get(), 2)
        self.assertEqual(calls["n"], 2)

    def test_handle_cache_refreshes_in_place_on_the_change_token(self):
        """cquarry 2.17.2's change token (Carrel tracker #16), opt-in: when
        the signature moved because Calibre committed, an opted-in cache's
        handle refreshes on the same connection instead of being torn down
        and rebuilt; token False, a token-less value, or a cache that did
        not opt in (the shared quarry() shape, whose identity keys
        quarry_grid's entity maps) still takes the rebuild."""
        import os

        from cps.library_cache import LibraryCache

        class _Handle:
            def __init__(self, name):
                self.name = name
                self.refreshes = 0
                self.change = True

            def external_changes_detected(self):
                return self.change

            def refresh(self):
                self.refreshes += 1

        builds = []

        def build():
            handle = _Handle(f"build-{len(builds)}")
            builds.append(handle)
            return handle

        cache = LibraryCache(build, background=False, refresh_on_change=True)
        first = cache.get()
        self.assertEqual(len(builds), 1)

        # a commit behind the mtime churn: refresh in place, no rebuild
        os.utime(DBPATH)
        again = cache.get()
        self.assertIs(again, first)
        self.assertEqual(first.refreshes, 1)
        self.assertEqual(len(builds), 1)

        # token False: the rebuild stays even for the opted-in cache
        first.change = False
        os.utime(DBPATH)
        rebuilt = cache.get()
        self.assertIsNot(rebuilt, first)
        self.assertEqual(len(builds), 2)

        # the default (no opt-in): a token-bearing handle still rebuilds,
        # keeping the handle's identity as an invalidation key
        default_builds = []

        def default_build():
            default_builds.append(_Handle(f"d{len(default_builds)}"))
            return default_builds[-1]

        default_cache = LibraryCache(default_build, background=False)
        d1 = default_cache.get()
        os.utime(DBPATH)
        d2 = default_cache.get()
        self.assertIsNot(d2, d1)
        self.assertEqual(d1.refreshes, 0)
        self.assertEqual(len(default_builds), 2)

    def test_palette_version_tracks_the_index_build_not_the_library(self):
        """0.6.47: the palette URL's buster is the index's build time, not
        metadata.db's mtime: Calibre desktop touches the library every few
        seconds, and the old key made the browser refetch the whole index
        on nearly every page view even though a given URL's content never
        changes."""
        from cps import palette as palette_mod

        palette_mod._cache.get()  # ensure an index exists
        self.assertIsNotNone(palette_mod._cache.built_at)
        with app.test_request_context("/"):
            before = palette_mod.inject_palette_version()["palette_version"]
        self.assertEqual(before, int(palette_mod._cache.built_at))

        os.utime(DBPATH)
        with app.test_request_context("/"):
            after = palette_mod.inject_palette_version()["palette_version"]
        self.assertEqual(after, before)  # no rebuild, no bust

    def test_background_revalidation_never_hands_a_handle_across_threads(self):
        """0.6.47, code-review finding: sqlite3 connections are bound to the
        thread that opened them, so a background rebuild must only ever
        install a plain-data value; the handle caches rebuild inline and
        stay usable on the request thread. Zeroing the throttle constants
        makes the refresh fire deterministically: without the inline branch
        this test's shared-handle use raises ProgrammingError after the
        first background install."""
        import time as _time

        from cps import (
            categories as categories_mod,
            library_cache,
            palette as palette_mod,
            reading_shelf as reading_shelf_mod,
            saved_searches as saved_searches_mod,
            stats as stats_mod,
            wings as wings_mod,
        )

        saved = (
            library_cache._REVALIDATE_QUIET_SECONDS,
            library_cache._REBUILD_MIN_INTERVAL,
        )
        library_cache._REVALIDATE_QUIET_SECONDS = 0.0
        library_cache._REBUILD_MIN_INTERVAL = 0.0
        try:
            before = wings_mod._cache.built_at
            os.utime(DBPATH)
            # Plain-data caches answer from stale while a background thread
            # re-derives; the page render must not block or fail.
            page = self.client.get("/")
            self.assertEqual(page.status_code, 200)
            # The shared handle (background=False) rebuilt inline on this
            # request thread; using it here is the cross-thread regression.
            quarry_db = library_cache.quarry()
            self.assertIsNotNone(quarry_db.get_book(1))
            # The wings refresh lands off-thread. A refresh installs the
            # signature it STARTED from, so if the library moved again the
            # next one only spawns on a later get(): keep requesting, like
            # production traffic does. Poll bounded; no blind sleeps.
            deadline = _time.monotonic() + 10
            while _time.monotonic() < deadline:
                self.client.get("/")
                if (
                    wings_mod._cache.built_at != before
                    and not wings_mod._cache._refreshing
                ):
                    break
                _time.sleep(0.05)
            self.assertNotEqual(
                wings_mod._cache.built_at,
                before,
                "wings background rebuild never landed",
            )
            # Leave no refresh in flight: later tests read these caches.
            deadline = _time.monotonic() + 10
            for cache in (
                wings_mod._cache,
                saved_searches_mod._cache,
                categories_mod._cache,
                stats_mod._cache,
                palette_mod._cache,
                reading_shelf_mod._cache,
            ):
                while cache._refreshing and _time.monotonic() < deadline:
                    _time.sleep(0.05)
        finally:
            library_cache._REVALIDATE_QUIET_SECONDS = saved[0]
            library_cache._REBUILD_MIN_INTERVAL = saved[1]

    # --- statistics (spec 12) ----------------------------------------------

    def test_metrics_are_plain_data(self):
        from cps import stats

        with app.test_request_context("/"):
            data = stats.collect()
        self.assertEqual(data["totals"]["books"], len(fixture.BOOKS))
        # Every metric is JSON-shaped: no objects, no formatting, no HTML
        import json

        json.dumps(data)

    def test_hour_histogram_always_has_24_buckets(self):
        from cps import stats

        with app.test_request_context("/"):
            hours = stats.collect()["charts"]["hours"]
        self.assertEqual(len(hours), 24)
        self.assertEqual([h["label"] for h in hours][:3], ["00", "01", "02"])

    def test_rated_percentage_survives_an_empty_library(self):
        # books or 1: the percentage must not divide by zero on a fresh library
        from cps import stats

        with app.test_request_context("/"):
            real = stats._totals()
        self.assertGreater(real["books"], 0)
        orig = stats._totals
        try:
            stats._cache.invalidate()
            stats._totals = lambda: dict(real, books=0)
            with app.test_request_context("/"):
                data = stats.collect()
            self.assertEqual(data["readouts"]["rated"]["pct"], 0.0)
        finally:
            stats._totals = orig
            # Drop the doctored figures so later tests see the real library.
            stats._cache.invalidate()

    def test_surfaces_degrade_when_the_library_vanishes(self):
        """An unreadable metadata.db must not 500 anything.

        /statistics and /palette-data.js both called getmtime outside any try,
        unlike every sibling surface, so a library that went away took them
        down with a traceback instead of an answer.
        """
        from cps import library_cache

        orig = library_cache.library_path
        library_cache.library_path = lambda: os.path.join(_TMP, "gone", "metadata.db")
        try:
            # The page exists, the store behind it does not.
            self.assertEqual(self.client.get("/statistics").status_code, 503)
            # palette.js stands down on an empty index, so serve it one.
            rv = self.client.get("/palette-data.js")
            self.assertEqual(rv.status_code, 200)
            self.assertEqual(rv.get_data(as_text=True), "window.PALETTE=[];")
            # Browsing still works; the sidebar just goes quiet.
            self.assertEqual(self.client.get("/").status_code, 200)
            # The entity routes answer the degraded convention too (503 for
            # an unreadable library, never a 404 masquerading as a bad
            # address): /search and /basic already did; wings, saved
            # searches and categories now agree.
            self.assertEqual(self.client.get("/wings/SciFi").status_code, 503)
            self.assertEqual(self.client.get("/saved/Hugo Winners").status_code, 503)
            self.assertEqual(self.client.get("/categories/Fic").status_code, 503)
        finally:
            library_cache.library_path = orig

    def test_statistics_page_renders(self):
        rv = self.client.get("/statistics")
        self.assertEqual(rv.status_code, 200)
        self.assertIn("Statistics", rv.get_data(as_text=True))

    # --- search parity (spec 13) -------------------------------------------

    def _results(self, query):
        import re
        from urllib.parse import quote

        page = self.client.get(
            "/search?query=" + quote(query), follow_redirects=True
        ).get_data(as_text=True)
        m = re.search(r"<h2>(\d+) ", page)
        if m:
            return int(m.group(1))
        return 0 if "No Results Found" in page else -1

    def _result_titles(self, query, sort_param):
        import re
        from urllib.parse import quote

        page = self.client.get(
            "/search/%s?query=%s" % (sort_param, quote(query)), follow_redirects=True
        ).get_data(as_text=True)
        return re.findall(r'<p title="([^"]+)"', page)

    def test_search_results_honour_the_sort_header(self):
        """search.html's sort buttons must actually sort.

        The parity rewrite took an order argument and dropped it, pinning every
        search to Books.sort. The buttons still rendered as active when
        clicked, so the page looked sorted and was not.
        """
        az = self._result_titles("tags:Fic", "abc")
        za = self._result_titles("tags:Fic", "zyx")
        self.assertGreater(len(az), 1, "need several results to observe an order")
        self.assertEqual(az, sorted(az))
        self.assertEqual(za, list(reversed(az)))
        # authaz orders on db.Series.name, so it only resolves if the series
        # join travels with the order; without it this raises rather than sorts.
        self.assertEqual(sorted(self._result_titles("tags:Fic", "authaz")), sorted(az))

    def test_field_prefixes_resolve(self):
        # The whole point of the phase: upstream returned 0 for every one of
        # these because it matched the query as literal FTS text.
        self.assertGreater(self._results('title:"Ancillary Justice"'), 0)
        self.assertGreater(self._results("authors:Leckie"), 0)
        self.assertGreater(self._results("title:Dune"), 0)

    def test_hierarchical_tags_include_descendants(self):
        # Fic.SciFi must sweep in Fic.SciFi.Space, the anchored tags: rule
        broad = self._results("tags:Fic.SciFi")
        narrow = self._results("tags:Fic.SciFi.Space")
        self.assertGreater(broad, 0)
        self.assertGreaterEqual(broad, narrow)

    def test_boolean_and_grouping(self):
        both = self._results("tags:Fic.SciFi AND tags:Award.Hugo")
        either = self._results("tags:Fic.SciFi OR tags:Award.Hugo")
        self.assertGreaterEqual(either, both)
        self.assertGreaterEqual(self._results("(tags:Fic.SciFi)"), both)

    def test_custom_column_prefix(self):
        # #<label> is Calibre's custom-column syntax; cc2 is the enum column.
        # assertGreater, not assertGreaterEqual(..., 0): the vacuous form
        # passed the exact regression it names (a zero-count or unparseable
        # page satisfied it), so it asserted nothing.
        self.assertGreater(self._results("#reading_status:Read"), 0)

    def test_malformed_query_is_reported_not_500(self):
        from urllib.parse import quote

        rv = self.client.get(
            "/search?query=" + quote("author:(King"), follow_redirects=True
        )
        self.assertEqual(rv.status_code, 200)
        self.assertIn("Could not parse", rv.get_data(as_text=True))

    def test_advanced_search_and_cut_surfaces_are_sealed(self):
        # One grammar or none (spec 13); the browse cuts are Phase 8 (spec 4.4)
        for url in ("/advsearch", "/hot/stored", "/rated/stored", "/discover/stored"):
            self.assertEqual(self.client.get(url).status_code, 404, url)

    def test_opds_mirrors_of_cut_surfaces_are_sealed(self):
        """The Phase 8 prefixes never matched /opds/*, so the feeds kept
        serving hot/discover/rated to OPDS readers after the web UI lost
        them. Auth matters in this assertion: with credentials these feeds
        answer 200 when the seal is missing, so the 404 proves the seal
        rather than an auth wall."""
        auth = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}
        for path in ("/opds/hot", "/opds/discover", "/opds/rated", "/OPDS/Hot"):
            self.assertEqual(self.client.get(path, headers=auth).status_code, 404, path)

    # --- category browser (spec 4.4) ---------------------------------------

    def test_category_rollup_includes_descendants(self):
        # Only leaf tags are assigned; intermediate nodes are implied by the
        # dot path and must accumulate everything beneath them.
        from cps.categories import _build

        with app.test_request_context("/"):
            _tree, counts = _build()
        self.assertIn("Fic", counts)
        self.assertIn("Fic.SciFi", counts)
        # Fic.SciFi.Space is a child of Fic.SciFi in the fixture
        self.assertTrue(set(counts["Fic.SciFi.Space"]) <= set(counts["Fic.SciFi"]))
        self.assertTrue(set(counts["Fic.SciFi"]) <= set(counts["Fic"]))

    def test_category_tree_keeps_dirty_tags_opaque(self):
        # cquarry 2.12.1/#196 (Carrel#15 part 2): tag_rollup_ids returns
        # non-clean tag values as opaque keys ("A..B"). A blind "."-split
        # rendered such a key as an empty-label tree level between A and B;
        # hierarchy_components keeps it one node, distinct from a clean
        # "A.B", and the sidebar walk carries the real count.
        from cps.categories import _as_list, _tree

        tree = _tree(["A.B", "A..B"])
        self.assertEqual(set(tree), {"A", "A..B"})
        self.assertIsNone(tree["A"]["name"])
        self.assertEqual(set(tree["A"]["children"]), {"B"})
        self.assertEqual(tree["A..B"]["name"], "A..B")
        flat = _as_list(tree, {"A.B": (1,), "A..B": (2,)})
        self.assertEqual([e["label"] for e in flat], ["A", "A..B"])
        self.assertEqual(flat[0]["children"][0]["label"], "B")
        self.assertEqual(flat[1]["count"], 1)

    def test_active_category_path_is_expanded(self):
        # The macro must be imported "with context" or category_active is
        # invisible inside it and nothing ever auto-expands.
        import re

        page = self.client.get("/categories/Fic.SciFi.Space").get_data(as_text=True)
        opened = {
            m.group(1)
            for m in re.finditer(r'<details data-cat="([^"]*)"[^>]*\sopen>', page, re.S)
        }
        self.assertIn("Fic", opened)
        self.assertIn("Fic.SciFi", opened)
        # With no active category nothing should be pre-expanded. Asserted
        # against the same data-cat regex rather than a bare " open>" scan:
        # the previous form sliced on the literal "WINGS", which the page never
        # contains (the heading renders "Wings" and CSS uppercases it), so the
        # split was a no-op and the assertion was not the one it described.
        home = self.client.get("/").get_data(as_text=True)
        opened_home = {
            m.group(1)
            for m in re.finditer(r'<details data-cat="([^"]*)"[^>]*\sopen>', home, re.S)
        }
        self.assertEqual(opened_home, set(), "home must not pre-expand a category")

    def test_category_data_cat_keys_are_stable_per_branch(self):
        """cattree.js keys its localStorage on data-cat; implied branches
        have no name, and every one of them used to render the literal
        "None", so expanding Fic silently re-opened Gaming.Achievements
        after navigation. Every branch now carries its full dot path."""
        import re

        page = self.client.get("/categories/Fic.SciFi.Space").get_data(as_text=True)
        keys = re.findall(r'<details data-cat="([^"]*)"', page)
        self.assertTrue(keys)
        self.assertNotIn("None", keys)
        self.assertEqual(len(keys), len(set(keys)), "keys must be unique")
        self.assertIn("Fic", keys)
        self.assertIn("Fic.SciFi", keys)

    def test_category_page_renders_and_unknown_404s(self):
        self.assertEqual(self.client.get("/categories/Fic").status_code, 200)
        self.assertEqual(self.client.get("/categories/Nope.Nope").status_code, 404)

    def test_category_urls_are_case_insensitive(self):
        # like wings and saved searches (Phase 13): the canonical spelling
        # drives the title and the active marker
        resp = self.client.get("/categories/fic.scifi")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Category: Fic.SciFi", resp.get_data(as_text=True))

    def test_basic_page_garbage_page_number_degrades(self):
        # ?page=abc used to ValueError-500 out of the bare int(); the
        # guard mirrors _int_param's degrade-to-first-page contract
        resp = self.client.get("/basic?query=Dune&page=abc")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("Dune", resp.get_data(as_text=True))

    def test_categories_render_beneath_wings(self):
        # Decision 2026-09-12: Wings lead the sidebar as the curated
        # structure; the compact Categories index sits beneath them, above
        # Saved Searches. Pinned against the nav-head markers, not bare
        # strings, so prose elsewhere on the page cannot satisfy it.
        page = self.client.get("/").get_data(as_text=True)
        wings = page.index('<li class="nav-head hidden-xs">Wings</li>')
        cats = page.index('<li class="nav-head hidden-xs">Categories</li>')
        saved = page.index('<li class="nav-head hidden-xs">Saved Searches</li>')
        self.assertLess(wings, cats)
        self.assertLess(cats, saved)

    # --- command palette (spec 4.4) ----------------------------------------

    def test_palette_entities_are_cquarry_served(self):
        # The index is built from cquarry's get_entities() (2026-09-13), not
        # the ORM: the same source as the about-page counts, which is what
        # makes the sidebar's "served from the cquarry category counts" true.
        # Lockstep with get_entities is the behavioral pin; if an ORM read
        # creeps back with divergent names, this fails.
        import json
        import re

        from cps.library_cache import quarry

        body = self.client.get("/palette-data.js").get_data(as_text=True)
        rows = json.loads(re.sub(r"^window\.PALETTE=|;$", "", body.strip()))
        q = quarry()
        expected = {
            "author": {unpipe_author(e["name"]) for e in q.get_entities("authors")},
            "series": {e["name"] for e in q.get_entities("series")},
            "category": {e["name"] for e in q.get_entities("tags")},
        }
        for kind, names in expected.items():
            got = {r["t"] for r in rows if r["g"] == kind}
            self.assertEqual(got, names, kind)

    def test_detail_identifiers_come_from_the_canonical_table(self):
        # 0.6.43: the label/URL pair is cquarry's IDENTIFIER_LINKS. ISBN
        # moved WorldCat -> Open Library (Brandon's 2026-09-29 call);
        # types the canonical table does not know keep the raw value and
        # no button.
        from cps.quarry_grid import _DetailIdentifier

        isbn = _DetailIdentifier("isbn", "9781841499789")
        self.assertTrue(isbn.has_link())
        self.assertEqual(isbn.format_type(), "Open Library")
        self.assertEqual(str(isbn), "https://openlibrary.org/isbn/9781841499789")
        kobo = _DetailIdentifier("kobo", "some-slug")
        self.assertFalse(kobo.has_link())
        self.assertEqual(kobo.format_type(), "kobo")
        self.assertEqual(str(kobo), "some-slug")
        # The helper normalizes case, matching the old table's lowercased
        # lookup: an upper-cased stored type still links.
        self.assertTrue(_DetailIdentifier("ISBN", "9781841499789").has_link())

    def test_detail_renders_canonical_identifier_buttons(self):
        # End to end on the fixture: an isbn identifier renders the Open
        # Library button; a kobo identifier renders as text, not a button
        # hrefing its slug. Rows restore in a finally so the shared
        # fixture is untouched for the rest of the suite.
        import os
        import sqlite3 as sq

        con = sq.connect(DBPATH)
        try:
            con.executemany(
                "INSERT INTO identifiers (book, type, val) VALUES (?, ?, ?)",
                [(1, "isbn", "9781841499789"), (1, "kobo", "some-slug")],
            )
            con.commit()
            con.close()
            os.utime(DBPATH, None)  # moved signature: the detail engine
            # (background=False) rebuilds inline on this request
            page = self.client.get("/book/1").get_data(as_text=True)
            self.assertIn("https://openlibrary.org/isbn/9781841499789", page)
            self.assertIn("Open Library", page)
            self.assertNotIn("worldcat.org", page)
            self.assertIn(">kobo: some-slug</span>", page)
        finally:
            con = sq.connect(DBPATH)
            con.execute(
                "DELETE FROM identifiers WHERE book = 1 AND type IN ('isbn', 'kobo')"
            )
            con.commit()
            con.close()
            os.utime(DBPATH, None)

    def test_unpipe_author_filter_is_registered(self):
        # cquarry 1.25's promoted helper is the templates' pipe-flattener
        # (0.6.43 consumer wave); the filter hangs off the quarry_grid
        # blueprint app-wide and is None-safe like the helper itself.
        # The harness builds one module-level app (line 39); its jinja_env
        # is what every template renders through.
        flatten = app.jinja_env.filters["unpipe_author"]
        self.assertEqual(flatten("John K|Fallen"), "John K,Fallen")
        self.assertEqual(flatten("Plain Name"), "Plain Name")
        self.assertEqual(flatten(None), "")

    def test_palette_index_covers_every_navigable_kind(self):
        import json
        import re

        body = self.client.get("/palette-data.js").get_data(as_text=True)
        self.assertTrue(body.startswith("window.PALETTE="))
        rows = json.loads(re.sub(r"^window\.PALETTE=|;$", "", body.strip()))
        kinds = {r["g"] for r in rows}
        for kind in ("page", "wing", "author", "series", "category"):
            self.assertIn(kind, kinds)
        # every entry must be jumpable
        self.assertTrue(all(r["h"].startswith("/") for r in rows))

    def test_every_palette_href_reaches_its_own_target(self):
        """Each entry must land on the thing it names, not merely return 200.

        The original index used /author/<id>, which does not 404: the id is
        parsed as sort_param and book_id silently defaults to 1, so every
        author link opened author 1. Status codes would have passed, and so
        would checking author 1, which is why this deliberately picks an
        entity whose id is not 1.
        """
        import json
        import re

        body = self.client.get("/palette-data.js").get_data(as_text=True)
        rows = json.loads(re.sub(r"^window\.PALETTE=|;$", "", body.strip()))

        # Entities addressed by id (/<data>/<sort_param>/<id>) are where the
        # shape bug lives, so each kind is checked against an id that is not 1.
        checked = 0
        for kind in ("author", "series"):
            for row in [r for r in rows if r["g"] == kind]:
                ident = re.search(r"/(\d+)$", row["h"])
                if not ident or ident.group(1) == "1":
                    continue  # id 1 is the fallback; it cannot detect the bug
                rv = self.client.get(row["h"], follow_redirects=True)
                self.assertEqual(rv.status_code, 200, row["h"])
                name = row["t"].split(",")[0].strip()
                self.assertIn(name, rv.get_data(as_text=True), row["h"])
                checked += 1
                break
        self.assertEqual(checked, 2, "fixture must expose non-id-1 author and series")

        # Categories are addressed by name through Carrel's roll-up browser,
        # so they cannot land on a numeric fallback; assert instead that the
        # name in the row is the category the page actually renders.
        cats = [r for r in rows if r["g"] == "category"]
        self.assertTrue(cats, "fixture must expose categories")
        for row in cats:
            self.assertTrue(row["h"].startswith("/categories/"), row["h"])
            rv = self.client.get(row["h"], follow_redirects=True)
            self.assertEqual(rv.status_code, 200, row["h"])
            self.assertIn(
                "Category: %s" % row["t"], rv.get_data(as_text=True), row["h"]
            )

        for row in [r for r in rows if r["g"] == "page"]:
            rv = self.client.get(row["h"], follow_redirects=True)
            self.assertEqual(rv.status_code, 200, row["h"])
            # every fixed destination proves it rendered the thing it
            # names, not just any 200: the page half of this loop used to
            # assert only not-500 and a sealed 404 passed for years.
            self.assertIn(PAGE_MARKERS[row["h"]], rv.get_data(as_text=True), row["h"])
        self.assertEqual(
            {r["h"] for r in rows if r["g"] == "page"} - set(PAGE_MARKERS),
            set(),
            "every palette page row needs a body marker in this test",
        )

    def test_palette_index_is_cacheable(self):
        rv = self.client.get("/palette-data.js")
        self.assertIn("immutable", rv.headers.get("Cache-Control", ""))

    # --- wings -------------------------------------------------------------

    def test_wings_sidebar_names_and_counts(self):
        page = self.client.get("/").get_data(as_text=True)
        for fragment in ("wings/SciFi", "wings/Hugo", "wings/NotHugo", "wings/Empty"):
            self.assertIn(fragment, page)
        # SciFi: hierarchical tags:"Fic.SciFi" matches books 1, 2, 3
        self.assertIn('SciFi <span class="badge badge-sm">3', page)
        self.assertIn('Hugo <span class="badge badge-sm">1', page)
        # NotHugo: vl: cross-reference resolves to books 2, 3, 4
        self.assertIn('NotHugo <span class="badge badge-sm">3', page)

    def test_wing_page_filters_exactly(self):
        page = self.client.get("/wings/Hugo").get_data(as_text=True)
        self.assertIn("Ancillary Justice", page)
        self.assertNotIn("Dune", page)
        self.assertEqual(self.client.get("/wings/Empty").status_code, 200)
        self.assertEqual(self.client.get("/wings/Nope").status_code, 404)

    def test_wing_urls_are_case_insensitive(self):
        # /wings/scifi and /wings/SciFi are the same wing (every surface
        # beneath the sidebar is case-insensitive); unknown names still 404
        # in any casing.
        page = self.client.get("/wings/scifi").get_data(as_text=True)
        self.assertIn("Ancillary Justice", page)
        self.assertIn("Dune", page)
        self.assertEqual(self.client.get("/wings/nOpe").status_code, 404)

    def test_wings_cache_invalidates_on_mtime(self):
        sqlite3_path = DBPATH
        page = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("wings/Fantasy", page)
        con = sqlite3.connect(sqlite3_path)
        import json

        row = con.execute(
            "SELECT val FROM preferences WHERE key='virtual_libraries'"
        ).fetchone()
        wings_map = json.loads(row[0])
        wings_map["Fantasy"] = 'tags:"Fic.Fantasy"'
        con.execute(
            "UPDATE preferences SET val=? WHERE key='virtual_libraries'",
            (json.dumps(wings_map),),
        )
        con.commit()
        con.close()
        os.utime(sqlite3_path)  # ensure the mtime moves even on coarse clocks
        # SWR (0.6.47): a page request would now serve the stale wings set
        # and re-derive in the background; flush() is the synchronous
        # contract this assertion is pinned through.
        from cps import wings as wings_mod

        wings_mod._cache.flush()
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("wings/Fantasy", page)
        self.assertIn('Fantasy <span class="badge badge-sm">1', page)


class TestQuarryExtensions(_ClientCase):
    """cquarry 1.1 adoption: saved searches sidebar/routes, Calibre's own
    wing layout state (order + hidden), and per-book reader state.

    A _ClientCase sibling of SmallscopeTestCase, not a subclass of it: the
    parent's 48 checks run once, in SmallscopeTestCase. Hermetic by setUp:
    earlier classes repoint config_calibre_dir and leave the mtime caches
    holding whatever they last saw, so pin the library and force clean
    rebuilds here."""

    def setUp(self):
        from cps import config as cps_config
        from cps import reader_state as reader_state_mod
        from cps import saved_searches as saved_searches_mod
        from cps import wings as wings_mod
        from cps import page_count as page_count_mod

        self._caches = (
            saved_searches_mod._cache,
            wings_mod._cache,
            reader_state_mod._cache,
            page_count_mod._cache,
        )
        self._old_dir = cps_config.config_calibre_dir
        cps_config.config_calibre_dir = LIB
        # Reset the preference keys these tests mutate: the parent class runs
        # first and leaves its own additions behind.
        self._set_pref_raw(
            "virtual_libraries",
            {
                "SciFi": 'tags:"Fic.SciFi"',
                "Hugo": "tags:Award.Hugo",
                "NotHugo": 'not vl:"Hugo"',
                "Empty": 'tags:"Nothing.Here"',
                "Secret": "tags:Award.Hugo",
            },
        )
        self._set_pref_raw(
            "saved_searches",
            {
                "Hugo Winners": "tags:Award.Hugo",
                "Space": 'tags:"Fic.SciFi.Space"',
                "Nothing": 'tags:"Nothing.Here"',
            },
        )
        for cache in self._caches:
            cache.invalidate()

    def tearDown(self):
        from cps import config as cps_config

        cps_config.config_calibre_dir = self._old_dir
        for cache in self._caches:
            cache.invalidate()

    def _set_pref_raw(self, key, value):
        import json as _json

        payload = _json.dumps(value)
        con = sqlite3.connect(DBPATH)
        cur = con.cursor()
        cur.execute("UPDATE preferences SET val=? WHERE key=?", (payload, key))
        if cur.rowcount == 0:
            cur.execute(
                "INSERT INTO preferences (key,val) VALUES (?,?)", (key, payload)
            )
        con.commit()
        con.close()

    def _set_pref(self, key, value):
        import json as _json
        import time as _time

        payload = _json.dumps(value)
        con = sqlite3.connect(DBPATH)
        cur = con.cursor()
        cur.execute("UPDATE preferences SET val=? WHERE key=?", (payload, key))
        if cur.rowcount == 0:
            cur.execute(
                "INSERT INTO preferences (key,val) VALUES (?,?)", (key, payload)
            )
        con.commit()
        con.close()
        future = _time.time() + 20
        os.utime(DBPATH, (future, future))

    # --- saved searches -----------------------------------------------------

    def test_saved_searches_sidebar_names_and_counts(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("Saved Searches", page)
        # Hugo Winners -> Award.Hugo -> book 1 only.
        self.assertIn("saved/Hugo%20Winners", page)
        self.assertIn('Hugo Winners <span class="badge badge-sm">1', page)
        # Space -> Fic.SciFi.Space -> books 1 AND 2.
        self.assertIn('Space <span class="badge badge-sm">2', page)
        # Nothing matches no book but is still listed.
        self.assertIn("saved/Nothing", page)

    def test_saved_search_page_filters_exactly(self):
        page = self.client.get("/saved/Hugo Winners").get_data(as_text=True)
        self.assertIn("Ancillary Justice", page)
        self.assertNotIn("Dune", page)

    def test_empty_saved_search_renders_not_404s(self):
        rv = self.client.get("/saved/Nothing")
        self.assertEqual(rv.status_code, 200)
        self.assertNotIn("Ancillary Justice", rv.get_data(as_text=True))

    def test_unknown_saved_search_404s(self):
        self.assertEqual(self.client.get("/saved/Nope").status_code, 404)

    def test_saved_search_body_regex_is_screened_at_expansion(self):
        # Carrel #19: cquarry 2.19.2 screens safe_regex inside expanded
        # search:"Name" / vl:"Name" reference bodies, not only the typed
        # expression. A catastrophic regex planted in a saved search can
        # no longer hold the GIL through one lookup; the refusal surfaces
        # as SearchError, the same user-message path any bad query gets.
        from cps.carrel_search import SearchError, resolve

        self._set_pref_raw(
            "saved_searches",
            {
                "Hugo Winners": "tags:Award.Hugo",
                "Trap": 'tags:Award.Hugo and title:~"^(a+)+$"',
            },
        )
        with app.app_context():
            with self.assertRaises(SearchError):
                resolve('search:"Trap"')
            # The benign sibling still resolves through the same expansion.
            self.assertTrue(resolve('search:"Hugo Winners"'))

    def test_saved_search_urls_are_case_insensitive(self):
        page = self.client.get("/saved/hugo winners").get_data(as_text=True)
        self.assertIn("Ancillary Justice", page)
        self.assertNotIn("Dune", page)

    def test_interpolated_query_matches_engine_directly(self):
        from cps.carrel_search import resolve
        from cps.saved_searches import _saved_ids

        ids = _saved_ids()["Space"]
        with app.app_context():
            self.assertEqual(set(ids), set(resolve('tags:"Fic.SciFi.Space"')))

    # --- wings layout mirrors Calibre ---------------------------------------

    def test_hidden_wing_is_absent_and_route_404s(self):
        page = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("wings/Secret", page)
        self.assertEqual(self.client.get("/wings/Secret").status_code, 404)

    def test_wing_order_follows_calibres_stored_tabs(self):
        page = self.client.get("/").get_data(as_text=True)
        sci_fi = page.index("wings/SciFi")
        hugo = page.index("wings/Hugo")
        not_hugo = page.index("wings/NotHugo")
        # Stored order first (SciFi 0, Hugo 1); unknown names keep
        # alphabetical order after the ordered ones; Secret is hidden.
        self.assertLess(sci_fi, hugo)
        self.assertLess(hugo, not_hugo)

    # --- per-name fault isolation (Phase 13) ---------------------------------

    def test_a_broken_wing_is_skipped_not_fatal(self):
        # A wing whose expression raises (here: a vl: target that no longer
        # exists, which cquarry answers with ValueError) is skipped and
        # logged. One broken entry must not fail the whole rebuild and
        # vanish the entire Wings section on every request.
        self._set_pref(
            "virtual_libraries",
            {
                "SciFi": 'tags:"Fic.SciFi"',
                "Hugo": "tags:Award.Hugo",
                "NotHugo": 'not vl:"Hugo"',
                "Empty": 'tags:"Nothing.Here"',
                "Broken": 'vl:"DoesNotExist"',
            },
        )
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("wings/SciFi", page)
        self.assertIn("wings/NotHugo", page)
        self.assertNotIn("wings/Broken", page)

    def test_a_broken_saved_search_is_skipped_not_fatal(self):
        # A saved-search name containing a quote breaks the search:"name"
        # interpolation; the broken entry is skipped and its siblings
        # survive, instead of the whole section disappearing.
        self._set_pref(
            "saved_searches",
            {
                "Hugo Winners": "tags:Award.Hugo",
                'Broken "Quote': "tags:Award.Hugo",
                "Space": 'tags:"Fic.SciFi.Space"',
            },
        )
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("saved/Hugo%20Winners", page)
        self.assertIn("saved/Space", page)
        # the broken entry itself is absent ("Broken" alone would collide
        # with the fixture's The Broken Earth series)
        self.assertNotIn("saved/Broken", page)

    # --- reader state on the detail page -------------------------------------

    def test_reader_state_progress_and_highlights_render(self):
        page = self.client.get("/book/1").get_data(as_text=True)
        # The phone device read most recently (epoch 200 > kobo 100).
        self.assertIn("Reading progress", page)
        self.assertIn("90%", page)
        self.assertIn("phone", page)
        self.assertIn("Highlights", page)

    def test_reader_state_absent_when_library_has_none(self):
        page = self.client.get("/book/3").get_data(as_text=True)
        self.assertNotIn("Reading progress", page)
        self.assertNotIn("Highlights", page)


class TestPageCountAndCacheIdentity(unittest.TestCase):
    """cquarry 1.3 adoption: native page counts on the detail page, and
    LibraryCache invalidation that keys on the library's identity UUID so a
    restored *copy* of the same library rebuilds even when `cp -p` reproduced
    the mtime.

    Deliberately NOT a SmallscopeTestCase subclass: that base carries wing
    tests which mutate the shared fixture's virtual_libraries preference, and
    a second subclass re-runs them against already-mutated state."""

    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()

    def setUp(self):
        from cps import config as cps_config
        from cps import page_count as page_count_mod

        self._page_cache = page_count_mod._cache
        self._old_dir = cps_config.config_calibre_dir
        cps_config.config_calibre_dir = LIB
        self._page_cache.invalidate()

    def tearDown(self):
        from cps import config as cps_config

        cps_config.config_calibre_dir = self._old_dir
        self._page_cache.invalidate()

    def test_native_page_count_renders_on_detail(self):
        from cps.page_count import carrel_page_count

        self.assertEqual(carrel_page_count(1), 441)
        self.assertIsNone(carrel_page_count(2))  # library doesn't know
        self.assertIsNone(carrel_page_count(999))  # no such book, never 500s

    def test_detail_page_shows_pages_line(self):
        page = self.client.get("/book/1").get_data(as_text=True)
        self.assertIn("Pages", page)
        self.assertIn("441", page)

    def test_cache_rebuilds_when_library_identity_changes_at_equal_mtime(self):
        import os as _os
        import shutil as _shutil
        import sqlite3 as _sqlite3

        from cps.library_cache import LibraryCache, library_path

        calls = {"n": 0}

        def build():
            calls["n"] += 1
            return calls["n"]

        cache = LibraryCache(build)

        # First get(): builds once.
        self.assertEqual(cache.get(), 1)

        # Swap in a copy of the same file under a DIFFERENT library UUID and
        # restore the original's mtime — the situation after a move/restore
        # with `cp -p`. Mtime alone would call this fresh; identity must not.
        saved = DBPATH + ".saved"
        _shutil.copy(library_path(), saved)
        st = _os.stat(library_path())
        con = _sqlite3.connect(DBPATH)
        old_uuid = con.execute("SELECT uuid FROM library_id LIMIT 1").fetchone()[0]
        con.close()
        try:
            con = _sqlite3.connect(saved)
            con.execute("UPDATE library_id SET uuid='a-different-library-copy'")
            con.commit()
            con.close()
            _shutil.copy(saved, library_path())
            _os.utime(library_path(), (st.st_atime, st.st_mtime))

            # SWR: get() serves the stale value on a moved signature;
            # flush() is the synchronous contract the identity rule is
            # pinned through.
            self.assertEqual(cache.get(), 1)  # stale served
            self.assertEqual(cache.flush(), 2)  # identity change forces rebuild
            self.assertEqual(cache.get(), 2)  # stable afterwards
        finally:
            # Leave the shared fixture exactly as we found it.
            con = _sqlite3.connect(DBPATH)
            con.execute(
                "UPDATE library_id SET uuid=? WHERE uuid='a-different-library-copy'",
                (old_uuid,),
            )
            con.commit()
            con.close()
            _os.remove(saved)


class TestServeDownloadCover(_ClientCase):
    """/show/, /download/ and the cover chain through cquarry (the sealing
    lane's tail): files resolve from the catalogue's own path layout, misses
    answer exactly as the ORM pair did, and the series-cover pick is the
    lowest member id that carries a cover."""

    def _make_book_file(self, book_id, filename, payload):
        book_dir = pathlib.Path(LIB) / "a" / ("b (%d)" % book_id)
        book_dir.mkdir(parents=True, exist_ok=True)
        target = book_dir / filename
        target.write_bytes(payload)
        return target

    def test_show_serves_the_format_file(self):
        # The fixture catalogues book 1 as EPUB with data.name "x" under
        # path "a/b (1)"; /show/ must resolve and stream that file.
        target = self._make_book_file(1, "x.epub", b"EPUB-BYTES-1")
        try:
            resp = self.client.get("/show/1/EPUB")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data, b"EPUB-BYTES-1")
            # Extension case follows the catalogue now, not the request:
            # the lower-case URL serves the same file the ORM path 404ed on.
            resp = self.client.get("/show/1/epub")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data, b"EPUB-BYTES-1")
        finally:
            target.unlink()

    def test_show_misses_answer_not_in_database(self):
        for url in ("/show/999/EPUB", "/show/1/MOBI"):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get_data(as_text=True), "File not in Database")

    def test_show_txt_reencodes_to_utf8(self):
        con = sqlite3.connect(DBPATH)
        try:
            con.execute(
                "INSERT INTO data (book,format,name,uncompressed_size) "
                "VALUES (1,'TXT','x',100)"
            )
            con.commit()
        finally:
            con.close()
        target = self._make_book_file(1, "x.txt", "caf\xe9".encode("latin-1"))
        try:
            resp = self.client.get("/show/1/TXT")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data, "café".encode("utf-8"))
        finally:
            target.unlink()
            con = sqlite3.connect(DBPATH)
            try:
                con.execute("DELETE FROM data WHERE book=1 AND format='TXT'")
                con.commit()
            finally:
                con.close()

    def test_series_cover_picks_lowest_member_with_cover(self):
        con = sqlite3.connect(DBPATH)
        try:
            con.execute("UPDATE books SET has_cover=1 WHERE id IN (1,2)")
            con.commit()
        finally:
            con.close()
        # Series 1 ("The Broken Earth") holds books 1 and 2; each gets a
        # distinct cover so the pick is observable.
        c1 = self._make_book_file(1, "cover.jpg", b"COVER-1")
        c2 = self._make_book_file(2, "cover.jpg", b"COVER-2")
        try:
            resp = self.client.get("/series_cover/1")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data, b"COVER-1")
            # A series with no covered member degrades to the generic cover,
            # never a 500.
            resp = self.client.get("/series_cover/2")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("image/", resp.headers["Content-Type"])
        finally:
            c1.unlink()
            c2.unlink()
            con = sqlite3.connect(DBPATH)
            try:
                con.execute("UPDATE books SET has_cover=0 WHERE id IN (1,2)")
                con.commit()
            finally:
                con.close()

    def test_download_serves_held_format(self):
        target = self._make_book_file(1, "x.epub", b"EPUB-BYTES-1")
        try:
            resp = self.client.get("/download/1/epub")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data, b"EPUB-BYTES-1")
            self.assertIn("attachment", resp.headers.get("Content-Disposition", ""))
            self.assertIn(".epub", resp.headers.get("Content-Disposition", ""))
        finally:
            target.unlink()
        resp = self.client.get("/download/999/epub")
        self.assertEqual(resp.status_code, 404)

    def test_download_refuses_to_stage_even_when_config_ask(self):
        # The embed-metadata staging branches are declined by contract
        # (held formats only): flipping the config back on must not run
        # calibredb/kepubify against the library. With the branches live,
        # this request once invoked the real calibredb export, which
        # rebuilds the triggerless fixture schema destructively.
        from cps import config as cps_config

        target = self._make_book_file(1, "x.epub", b"EPUB-BYTES-1")
        cps_config.config_embed_metadata = True
        try:
            resp = self.client.get("/download/1/epub")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.data, b"EPUB-BYTES-1")
            con = sqlite3.connect(DBPATH)
            try:
                books = con.execute("SELECT count(*) FROM books").fetchone()[0]
            finally:
                con.close()
            self.assertEqual(books, 4, "the library was touched by a download")
        finally:
            cps_config.config_embed_metadata = False
            target.unlink()

    def test_grid_sort_ids_returns_caller_order(self):
        # cquarry's list_books(sort="ids") mode, through the grid: the
        # rows come back in the CALLER's id sequence (not title-sort), an
        # id the library no longer holds is skipped, and a duplicated id
        # keeps its first slot. This is the mode that retired the grid's
        # fork-side re-sort shim (hot books, downloads).
        from cps.quarry_grid import grid

        entries, pagination = grid(1, [3, 999, 1, 3], sort=("ids",), per_page=10)
        self.assertEqual([e.Books.id for e in entries], [3, 1])
        self.assertEqual(pagination.total_count, 2)


class TestUpstreamSecurityPins(_ClientCase):
    """The upstream security cherry-pick wave (recorded 2026-09-14, applied
    0.6.44): each pin holds one adapted upstream fix to its live fork
    surface."""

    def test_remote_auth_token_carries_128_bits(self):
        # upstream c23d35db: urandom(4) -> urandom(16)
        token = ub.RemoteAuthToken()
        self.assertEqual(len(token.auth_token), 32)  # 16 bytes hex-encoded

    def test_config_to_dict_hides_token_and_secret_keys(self):
        # upstream d85bef6c: debug_info must not carry credentials
        from cps.config_sql import ConfigSQL

        obj = object.__new__(ConfigSQL)
        obj.__dict__.update(
            {
                "config_calibre_web_title": "Carrel",
                "config_kobo_token": "kobo-secret-value",
                "config_goodreads_secret": "gr-secret-value",
                "config_api_token": "api-secret-value",
                "visible_key_e": "ephemeral, already filtered",
                "_private": "underscore, already filtered",
            }
        )
        stored = obj.to_dict()
        self.assertIn("config_calibre_web_title", stored)
        for key in ("config_kobo_token", "config_goodreads_secret", "config_api_token"):
            self.assertNotIn(key, stored, "%s leaked through to_dict()" % key)

    def test_internal_error_stack_is_admin_only(self):
        # upstream fd744af7: the 500 page's stacktrace is the admin's
        # diagnostic, not the response body of every error
        from cps import error_handler
        from cps.cw_login import login_user
        from werkzeug.exceptions import InternalServerError

        err = InternalServerError(original_exception=ValueError("irrelevant"))
        # Anonymous (single_user's login happens in before_request dispatch;
        # calling the handler directly exercises the unauthenticated case)
        with app.test_request_context("/"):
            try:
                raise ValueError("leak-marker-5173")
            except ValueError:
                body, code = error_handler.internal_error(err)
            self.assertEqual(code, 500)
            self.assertNotIn("leak-marker-5173", body)
        # The owner (admin) keeps the stack
        with app.test_request_context("/"):
            owner = ub.session.query(ub.User).filter(ub.User.name == "admin").one()
            login_user(owner)
            try:
                raise ValueError("leak-marker-5173")
            except ValueError:
                body, code = error_handler.internal_error(err)
            self.assertEqual(code, 500)
            self.assertIn("leak-marker-5173", body)

    def test_epub_parsing_does_not_resolve_external_entities(self):
        # upstream 224915bb: server-side epub parsing must not resolve
        # external entities. The control half proves the fixture is a real
        # XXE vector under a default parser.
        import zipfile
        from lxml import etree
        from cps.epub_helper import get_content_opf

        secret = pathlib.Path(_TMP) / "xxe-secret.txt"
        secret.write_text("XXE-SECRET-PAYLOAD")
        opf = (
            '<?xml version="1.0"?>\n'
            '<!DOCTYPE package [<!ENTITY xxe SYSTEM "file://%s">]>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
            "<metadata>&xxe;</metadata></package>" % secret
        )
        container = (
            '<?xml version="1.0"?>\n'
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="content.opf"/></rootfiles></container>'
        )
        epub = pathlib.Path(_TMP) / "xxe.epub"
        with zipfile.ZipFile(epub, "w") as zf:
            zf.writestr("META-INF/container.xml", container)
            zf.writestr("content.opf", opf)
        try:
            # Control: a DTD-loading parser resolves the file entity into
            # the tree (the exfiltration a vulnerable parser performs).
            raw = zipfile.ZipFile(epub).read("content.opf")
            control = etree.fromstring(
                raw, parser=etree.XMLParser(load_dtd=True, resolve_entities=True)
            )
            self.assertIn(
                b"XXE-SECRET-PAYLOAD", etree.tostring(control), "control lost its bite"
            )
            # The served path parses the same bytes without resolving it:
            # the entity reference survives inertly, the file never opens.
            tree, cf_name = get_content_opf(str(epub))
            self.assertEqual(cf_name, "content.opf")
            self.assertNotIn(b"XXE-SECRET-PAYLOAD", etree.tostring(tree))
        finally:
            epub.unlink()
            secret.unlink()

    def test_clean_string_filter_registered_and_strips_script(self):
        # upstream 42dc36cc wiring: comments-typed custom columns sanitize
        # before the template's |safe
        env = app.jinja_env
        self.assertIn("clean_string", env.filters)
        rendered = env.from_string("{{ payload|clean_string|safe }}").render(
            payload="<p>kept</p><script>alert(1)</script>"
        )
        self.assertIn("<p>kept</p>", rendered)
        # bleach escapes disallowed tags inertly (upstream's exact behavior):
        # no executable script element survives the filter
        self.assertNotIn("<script>", rendered)
        # upstream 7c715f34: img joins the allowed tags (descriptions
        # legitimately embed cover images)
        rendered = env.from_string("{{ payload|clean_string|safe }}").render(
            payload='<img src="cover.jpg" alt="c"><p>kept</p>'
        )
        self.assertIn('<img src="cover.jpg" alt="c">', rendered)

    def test_detail_description_is_sanitized(self):
        # upstream 7c715f34: the MAIN book description sanitizes before
        # |safe, on the live comments surface (values arrive from Calibre
        # imports of arbitrary epubs)
        con = sqlite3.connect(DBPATH)
        try:
            con.execute(
                "UPDATE comments SET text=? WHERE book=1",
                ("<p>COMMENT-KEPT</p><script>alert(1)</script>",),
            )
            con.commit()
        finally:
            con.close()
        try:
            page = self.client.get("/book/1").get_data(as_text=True)
            self.assertIn("COMMENT-KEPT", page)
            self.assertNotIn("<script>alert", page)
        finally:
            con = sqlite3.connect(DBPATH)
            try:
                con.execute("UPDATE comments SET text='text' WHERE book=1")
                con.commit()
            finally:
                con.close()

    def test_app_settings_attach_escapes_apostrophes(self):
        # upstream b5da0df4: an apostrophe in the app-db path must not
        # terminate the ATTACH literal. The calibre attach is already safe
        # (quote() percent-encodes into the file: URI); the two app_settings
        # literals are the fixed pair.
        with open("cps/db.py", encoding="utf-8") as fh:
            source = fh.read()
        self.assertEqual(2, source.count('app_db_path.replace("\'", "\'\'")'))


class TestUpstreamFixes0657(_ClientCase):
    """Fixes ported from calibre-web 0.6.27 and 0.6.28 (fork 0.6.57)."""

    AUTH = {"Authorization": "Basic YWRtaW46YWRtaW4xMjM="}

    def _book_one(self, **columns):
        """Set columns on book 1 and restore them when the test ends."""
        names = list(columns)
        con = sqlite3.connect(DBPATH)
        try:
            old = con.execute(
                "SELECT %s FROM books WHERE id=1" % ",".join(names)
            ).fetchone()
            self._write_book_one(con, names, columns.values())
        finally:
            con.close()

        def restore():
            con = sqlite3.connect(DBPATH)
            try:
                self._write_book_one(con, names, old)
            finally:
                con.close()

        self.addCleanup(restore)

    @staticmethod
    def _write_book_one(con, names, values):
        con.execute(
            "UPDATE books SET %s WHERE id=1" % ",".join(n + "=?" for n in names),
            tuple(values),
        )
        con.commit()

    def _serve(self, filename, payload=b"BYTES"):
        book_dir = pathlib.Path(LIB) / "a" / "b (1)"
        book_dir.mkdir(parents=True, exist_ok=True)
        target = book_dir / filename
        target.write_bytes(payload)
        self.addCleanup(target.unlink)

    def test_downloads_survive_a_missing_user_agent(self):
        self._serve("x.epub")
        client = app.test_client()
        client.environ_base.pop("HTTP_USER_AGENT", None)
        response = client.get("/download/1/epub")
        self.assertNotIn("User-Agent", response.request.headers)
        self.assertEqual(response.status_code, 200)

    def test_download_filename_keeps_accents_with_an_ascii_fallback(self):
        self._serve("x.epub")
        from cps import helper

        row = {"title": "Les Misérables", "authors": ["Zoë"], "path": "a/b (1)"}
        from unittest import mock

        with mock.patch("cps.library_cache.quarry") as quarry:
            quarry().get_book.return_value = row
            quarry().get_formats.return_value = {"EPUB": {"name": "x"}}
            with mock.patch.object(helper, "do_download_file") as serve:
                with app.test_request_context("/"):
                    helper.get_download_link(1, "epub", "")
                    helper.get_download_link(1, "epub", "kindle")
        browser, kindle = [
            call.args[4]["Content-Disposition"] for call in serve.call_args_list
        ]
        self.assertIn('filename="Les Miserables - Zoe.epub"', browser)
        self.assertIn(
            "filename*=UTF-8''Les%20Mis%C3%A9rables%20-%20Zo%C3%AB.epub", browser
        )
        self.assertIn("filename*=UTF-8''Les Miserables - Zoe.epub", kindle)

    def test_opds_thumbnail_routes_ask_for_thumbnails(self):
        from unittest import mock

        from cps import constants, opds as opds_module

        wanted = {
            "/opds/thumb_240_240/1": (constants.COVER_THUMBNAIL_MEDIUM,),
            "/opds/cover_240_240/1": (constants.COVER_THUMBNAIL_MEDIUM,),
            "/opds/cover_90_90/1": (constants.COVER_THUMBNAIL_SMALL,),
            "/opds/cover/1": (),
        }
        for path, resolution in wanted.items():
            with mock.patch.object(
                opds_module, "get_book_cover", return_value="cover"
            ) as cover:
                self.assertEqual(
                    self.client.get(path, headers=self.AUTH).status_code, 200, path
                )
            self.assertEqual(cover.call_args.args[1:], resolution, path)

    def test_opds_feed_links_the_thumbnail_route(self):
        self._book_one(has_cover=1)
        feed = self.client.get("/opds/new", headers=self.AUTH).get_data(as_text=True)
        self.assertRegex(
            feed, r'href="/opds/(thumb|cover)_240_240/1" rel="[^"]+/thumbnail"'
        )
        self.assertRegex(feed, r'href="/opds/cover/1" rel="[^"]+/image"')

    def test_opensearch_description_has_its_own_type(self):
        response = self.client.get("/opds/osd", headers=self.AUTH)
        self.assertEqual(response.mimetype, "application/opensearchdescription+xml")

    def test_orm_atom_stamp_is_the_last_change(self):
        import datetime

        from cps import db

        book = db.Books.__new__(db.Books)
        db.Books.__init__(
            book,
            "T",
            "T",
            "A",
            datetime.datetime(2026, 1, 2),
            None,
            "1.0",
            datetime.datetime(2026, 5, 6),
            "p",
            0,
            None,
            None,
        )
        self.assertEqual(book.atom_timestamp, "2026-05-06T00:00:00+00:00")
        book.last_modified = None
        self.assertEqual(book.atom_timestamp, "2026-01-02T00:00:00+00:00")

    def test_order_authors_accepts_a_missing_author_sort(self):
        from types import SimpleNamespace

        author = SimpleNamespace(id=1, name="Ann Leckie", sort="Leckie, Ann")
        entry = SimpleNamespace(id=1, author_sort=None, authors=[author])
        with app.test_request_context("/"):
            ordered = calibre_db.order_authors([entry])
        self.assertEqual(ordered, [author])

    def test_limiter_key_accepts_an_anonymous_request(self):
        import base64

        from cps.main import request_username

        with app.test_request_context("/opds"):
            self.assertEqual(request_username(), "")
        token = base64.b64encode(b"reader:pw").decode()
        with app.test_request_context(
            "/opds", headers={"Authorization": "Basic " + token}
        ):
            self.assertEqual(request_username(), "reader")

    def test_new_encryption_key_is_private(self):
        from cps.config_sql import get_encryption_key

        with tempfile.TemporaryDirectory() as folder:
            key, error = get_encryption_key(folder)
            self.assertFalse(error)
            path = os.path.join(folder, ".key")
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertEqual(get_encryption_key(folder)[0], key)

    def test_names_are_escaped_in_the_author_and_basic_pages(self):
        env = app.jinja_env
        for name, call in (
            ("author.html", "alt=author.name"),
            ("basic_detail.html", "entry.series[0].name"),
        ):
            source = env.loader.get_source(env, name)[0]
            start = source.index(call)
            self.assertNotIn("|safe", source[start : source.index("}}", start)], name)

    def test_strip_whitespaces_matches_the_regex_it_replaced(self):
        from cps.string_helper import strip_whitespaces

        for raw, want in (
            ("  a b \t\n", "a b"),
            ("\u200b\ufeff x\u200d", "x"),
            ("in\u200bside", "in\u200bside"),
            (" \u200b ", ""),
            ("", ""),
        ):
            self.assertEqual(strip_whitespaces(raw), want, repr(raw))

    def test_series_list_sorts_by_the_sort_field(self):
        user = ub.session.query(ub.User).filter(ub.User.name == "admin").one()
        before = user.view_settings
        self.addCleanup(
            lambda: (setattr(user, "view_settings", before), ub.session.commit())
        )
        user.set_view_property("series", "series_view", "list")
        page = self.client.get("/series").get_data(as_text=True)
        # "The Broken Earth" files under B, ahead of "Dune Chronicles".
        names = re.findall(r'id="list_\d+"[^>]*>\s*([^<]+?)\s*<', page)
        self.assertEqual(names[:2], ["The Broken Earth", "Dune Chronicles"])

    def test_author_list_shows_every_author(self):
        page = self.client.get("/author").get_data(as_text=True)
        names = re.findall(r'id="list_\d+"[^>]*>\s*([^<]+?)\s*<', page)
        self.assertEqual(
            sorted(names), ["Ann Leckie", "Frank Herbert", "Steven Erikson"]
        )

    def test_lcc_search_and_detail_agree(self):
        # Carrel #34: book 1 has an LCC; book 3 gets only a StoryGraph id.
        con = sqlite3.connect(DBPATH)
        try:
            con.execute(
                "INSERT INTO identifiers (book,type,val) VALUES (3,'storygraph','sg-3')"
            )
            con.commit()
        finally:
            con.close()

        def restore():
            con = sqlite3.connect(DBPATH)
            con.execute("DELETE FROM identifiers WHERE book=3 AND type='storygraph'")
            con.commit()
            con.close()

        self.addCleanup(restore)
        from cps.library_cache import quarry

        with app.test_request_context("/"):
            db = quarry()
            self.assertEqual(db.search("#lcc:true"), {1})
            self.assertEqual(db.search("#lcc:false"), {2, 3, 4})
            self.assertEqual(db.search("#shouted:true"), set())
        for book_id in (1, 2, 3, 4):
            page = self.client.get("/book/%d" % book_id).get_data(as_text=True)
            self.assertEqual("PS3612 .E3353" in page, book_id == 1, book_id)
            self.assertNotIn("Shouted", page)


class TestStatisticsPage(_ClientCase):
    """The statistics surface (spec 12) on a library with some history in it:
    the fixture's four books plus old, long, translated and late-night ones,
    all removed again when the class ends."""

    EXTRA = [
        # (id, title, timestamp as stored, pubdate, pages, lcc)
        (901, "Annals", "2025-07-04 03:30:00+00:00", "0116-01-31", 90, "DG207"),
        (902, "Chanson", "2025-07-04 03:45:00", "1100-01-01", 1500, "PQ1517 .A2"),
        (903, "Emma", "2025-12-31 12:00:00+00:00", "1815-12-23", 250, "pr4034"),
        (904, "Undated", "2025-07-05 12:00:00+00:00", "0101-01-01", 0, "W 18"),
    ]

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import time

        from cps import series_info, stats

        cls.stats = stats
        cls.tz = os.environ.get("TZ")
        os.environ["TZ"] = "America/Toronto"
        time.tzset()
        con = sqlite3.connect(DBPATH)
        try:
            for book, title, added, published, pages, number in cls.EXTRA:
                con.execute(
                    "INSERT INTO books (id,title,sort,author_sort,timestamp,pubdate,"
                    "has_cover,last_modified,series_index,path,uuid)"
                    " VALUES (?,?,?,'x',?,?,0,?,?,?,?)",
                    (
                        book,
                        title,
                        title,
                        added,
                        published,
                        added,
                        {901: 1, 902: 2, 903: 4}.get(book, 1),
                        "a/b (%d)" % book,
                        "u%d" % book,
                    ),
                )
                con.execute(
                    "INSERT INTO books_pages_link (book,pages,algorithm)"
                    " VALUES (?,?,'demo')",
                    (book, pages),
                )
                con.execute(
                    "INSERT INTO identifiers (book,type,val) VALUES (?,'lcc',?)",
                    (book, number),
                )
            # A deleted book's page count, which Calibre can leave behind.
            con.execute(
                "INSERT INTO books_pages_link (book,pages,algorithm)"
                " VALUES (999,55,'demo')"
            )
            con.execute("INSERT INTO series (id,name,sort) VALUES (90,'Gap','Gap')")
            con.executemany(
                "INSERT INTO books_series_link (book,series) VALUES (?,90)",
                [(901,), (902,), (903,)],
            )
            con.executemany(
                "INSERT INTO books_tags_link (book,tag) VALUES (?,1)",
                [(901,), (902,), (903,)],
            )
            con.commit()
        finally:
            con.close()
        stats._cache.invalidate()
        series_info._cache.invalidate()
        with app.test_request_context("/"):
            cls.data = stats.collect()
        cls.page = cls.client.get("/statistics").get_data(as_text=True)

    @classmethod
    def tearDownClass(cls):
        import time

        from cps import series_info

        con = sqlite3.connect(DBPATH)
        try:
            for table, column in (
                ("books", "id"),
                ("books_pages_link", "book"),
                ("identifiers", "book"),
                ("books_series_link", "book"),
                ("books_tags_link", "book"),
            ):
                con.execute("DELETE FROM %s WHERE %s > 900" % (table, column))
            con.execute("DELETE FROM series WHERE id=90")
            con.commit()
        finally:
            con.close()
        if cls.tz is None:
            os.environ.pop("TZ")
        else:
            os.environ["TZ"] = cls.tz
        time.tzset()
        cls.stats._cache.invalidate()
        series_info._cache.invalidate()
        super().tearDownClass()

    def _queries(self, node):
        """Every (query, value) pair anywhere in the metrics."""
        if isinstance(node, dict):
            if "query" in node:
                yield node["query"], node["value"]
            for child in node.values():
                yield from self._queries(child)
        elif isinstance(node, list):
            for child in node:
                yield from self._queries(child)

    def test_every_linked_row_finds_the_books_it_counts(self):
        from cps.library_cache import quarry

        pairs = list(self._queries(self.data))
        self.assertGreater(len(pairs), 100)
        with app.test_request_context("/"):
            db = quarry()
            for query, value in pairs:
                self.assertEqual(len(db.search(query)), value, query)

    def test_arrivals_are_in_local_time(self):
        # 03:30 UTC on 4 July is 23:30 on 3 July in Toronto, whether or not
        # the stored stamp spells out its offset.
        days = {d["label"]: d["value"] for d in self.stats._acquisition()}
        self.assertEqual(days["2025-07-03"], 2)
        self.assertNotIn("2025-07-04", days)
        hours = {h["label"]: h["value"] for h in self.data["charts"]["hours"]}
        self.assertEqual(hours["23"], 2)
        thursday = self.data["charts"]["weekdays"][3]
        self.assertEqual(thursday["label"], "Thursday")
        self.assertEqual(thursday["cells"][23]["value"], 2)

    def test_hour_and_weekday_totals_agree_with_the_library(self):
        charts = self.data["charts"]
        books = self.data["totals"]["books"]
        self.assertEqual(sum(h["value"] for h in charts["hours"]), books)
        self.assertEqual(sum(d["value"] for d in charts["weekdays"]), books)

    def test_timeline_reaches_back_past_1400_and_skips_undated_books(self):
        timeline = self.data["timeline"]
        self.assertEqual(
            [(c["label"], c["value"]) for c in timeline["centuries"]],
            [("2nd century", 1), ("11th century", 1), ("19th century", 1)],
        )
        self.assertEqual(timeline["oldest"][0]["label"], "Annals")
        self.assertEqual(timeline["years"][0]["label"], "1900")
        self.assertEqual(
            timeline["early"] + sum(y["value"] for y in timeline["years"]),
            self.data["totals"]["books"] - 1,
        )

    def test_calendar_lays_out_whole_years(self):
        calendar = self.data["calendar"]
        # Book 1 was added at midnight UTC on 1 January 2024: still 2023 here.
        self.assertEqual(
            [y["label"] for y in calendar["years"]], ["2025", "2024", "2023"]
        )
        for year, length, offset in zip(calendar["years"], (365, 366, 365), (2, 0, 6)):
            self.assertEqual(len(year["cells"]), length)
            self.assertEqual(year["offset"], offset)
            self.assertEqual(sum(m["value"] for m in year["months"]), year["value"])
        ranges = [(step["low"], step["high"]) for step in calendar["legend"]]
        self.assertEqual(ranges, sorted(ranges))
        for year in calendar["years"]:
            for cell in year["cells"]:
                self.assertEqual(cell["level"] == 0, cell["value"] == 0)
                if cell["level"]:
                    low, high = ranges[cell["level"] - 1]
                    self.assertTrue(low <= cell["value"] <= high)

    def test_call_numbers_shelve_by_class_and_drop_other_schemes(self):
        shelf = self.data["call_numbers"]
        held = {c["code"]: c["value"] for c in shelf["classes"] if c["value"]}
        self.assertEqual(held, {"D": 1, "P": 3})  # W is not an LCC class
        self.assertEqual([c["code"] for c in shelf["classes"]][:3], ["A", "B", "C"])
        self.assertEqual(
            {c["code"] for c in shelf["subclasses"]}, {"DG", "PQ", "PR", "PS"}
        )

    def test_page_lengths_ignore_unknown_counts(self):
        lengths = self.data["page_lengths"]
        self.assertEqual(lengths["counted"], 4)
        self.assertEqual(sum(b["value"] for b in lengths["bins"]), 4)
        self.assertEqual(lengths["median"], 441)

    def test_series_one_short_names_the_missing_number(self):
        self.assertEqual(
            self.data["series_gaps"]["rows"],
            [{"id": 90, "label": "Gap", "value": 3, "missing": 3}],
        )

    def test_reading_pile_counts_everything_not_read(self):
        reading = self.data["reading"]
        self.assertEqual(reading["read"], 1)
        self.assertEqual(reading["unread"], self.data["totals"]["books"] - 1)
        self.assertEqual(reading["unread_pages"], 90 + 1500 + 250)
        self.assertEqual(reading["dated"], 1)

    def test_pace_needs_a_year_of_finish_dates(self):
        import datetime
        from unittest import mock

        recent = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
        older = (datetime.date.today() - datetime.timedelta(days=731)).isoformat()
        for first, expected in ((recent, None), (older, 1.0)):
            columns = {
                "reading_status": {1: "Read"},
                "date_read": {1: first, 2: recent},
            }
            with app.test_request_context("/"):
                with mock.patch.object(
                    self.stats, "_custom_column", side_effect=columns.get
                ):
                    self.assertEqual(self.stats._reading()["a_year"], expected)

    def test_records_name_real_books(self):
        records = {r["label"]: r for r in self.data["records"]}
        self.assertEqual(records["Longest book"]["title"], "Chanson")
        self.assertEqual(records["Oldest work"]["value"], 116)

    def test_search_value_declines_what_it_cannot_quote(self):
        self.assertEqual(self.stats._search_value("Ken Liu"), '"=Ken Liu"')
        self.assertIsNone(self.stats._search_value('The "Bard"'))

    def test_page_renders_every_part(self):
        for text in (
            "The unread pile",
            "Books added in 2025",
            "When books arrive",
            "The oldest works",
            "Genres across the decades",
            "Call numbers, A to Z",
            "Page lengths",
            "Translators",
            "One book short",
            "Record holders",
            "js/stats.js",
        ):
            self.assertIn(text, self.page)

    def test_every_link_on_the_page_answers(self):
        body = self.page.split('class="discover statistics"', 1)[1]
        body = body.split("<script", 1)[0]
        from html import unescape

        links = {unescape(h) for h in re.findall(r'href="([^"]*)"', body)}
        self.assertNotIn("", links)
        self.assertGreater(len(links), 20)
        for link in sorted(links):
            self.assertEqual(self.client.get(link).status_code, 200, link)

    def test_page_survives_a_library_with_none_of_it(self):
        from unittest import mock

        with app.test_request_context("/"):
            with mock.patch.object(self.stats, "_rows") as rows:
                # Counts answer 0; every listing comes back empty.
                rows.side_effect = lambda sql, **_: (
                    [(0,)]
                    if sql.startswith(("SELECT count", "SELECT total", "SELECT max"))
                    else []
                )
                with mock.patch.object(self.stats, "_custom_column", return_value={}):
                    empty = self.stats._rebuild()
        with mock.patch.object(self.stats, "collect", return_value=empty):
            page = self.client.get("/statistics")
        self.assertEqual(page.status_code, 200)


class TestErrorPage(_ClientCase):
    def test_error_page_wears_the_house_sheet(self):
        # Carrel #33: it extends no layout, so it linked only stock styles.
        from cps import error_handler
        from werkzeug.exceptions import NotFound

        with app.test_request_context("/no-such-page"):
            page, code, _headers = error_handler.error_http(NotFound())
        self.assertEqual(code, 404)
        self.assertLess(
            page.index("css/style.css"), page.index("css/kanagawa-dragon.css")
        )


if __name__ == "__main__":
    unittest.main()
