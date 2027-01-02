# Roadmap (Carrel-calibre-web)

Created 2026-09-29 during the ecosystem parity scoping: this fork's live queue
previously lived in the companion repo's roadmap fork blocks (Carrel roadmap.md,
Waves 17-18) plus the fork's patchnotes and project.done; it now lives here. The
contract still lives in `~/.gitrepos/Carrel/` (spec.md authoritative: §6.3 the
cquarry data layer, §8.5 reader state, §11 single-user, §12.3 the stats boundary,
§13 search parity); this file records open work only. Fork point 0.6.26; branch
`smallscope`; fork version 0.6.57 (`cps/constants.py`); suite 135 tests.

**Parity lane (2026-09-29):** the web reading room, against Calibre's own Content
Server (`src/calibre/srv` in the reference clone). The read paths are
cquarry-backed or sealed; everything the upstream server offers beyond this fork's
surface (writes, conversion-on-download, reading-position writes, user management,
kobo sync) is declined by contract, not missing. The declines section below is
this repo's D-lane record for the parity ledger (cquarry roadmap.md, "The parity
program").

## Open work

- [x] **Retire the preserve_order re-sort shim with `list_books(sort="ids")`**
      (`cps/quarry_grid.py:604` signature, `:628-630` re-sort; live callers
      `web.py:532` render_hot_books and `web.py:568` render_downloaded_books).
      cquarry 1.21.0 built the mode for exactly this (its API.md names it as the
      shim's retirement); fork CI already pins cquarry v1.21.0 (`ci.yml`), so this
      is adoption only, then the shim and its parameter die. Size S.
      **Shipped 0.6.44**: the parameter and re-sort block are gone; both callers
      pass `sort=("ids",)`; a grid test pins the mode's contract (caller order,
      absent ids skipped, duplicated id keeps its first slot).
- [x] **Swap the two remaining fork-owned raw reads of metadata.db to
      `load_custom_column()`**: `reading_shelf.py:28-62` (the custom_columns lookup
      plus the two-branch normalized/direct query; `load_custom_column("reading_status")`
      plus `get_all_books()` rows retire the branch logic with it) and
      `stats.py:119-144` `_custom_column_breakdown` (same shape). stats.py's other
      raw SQL is core-table surface under spec 12.3 and stays. Size S.
      **Shipped 0.6.44**: reading_shelf's normalized/direct branch pair is gone
      (load_custom_column carries the shape; author is `min(author_sorts)`, order
      is `title_sort`, both what the SQL expressed), and the breakdown counts
      through a Counter that expands multi-valued `list[str]` columns per value,
      matching the old link-table DISTINCT-book counts. reading_shelf no longer
      imports sqlalchemy at all.
- [x] **serve_book and cover resolution still stream through the ORM**
      (`web.py:1564-1567` `get_book`/`get_book_format`; `web.py:1526-1538`
      `get_cover` -> `get_book_cover`): the last large ORM data paths (Carrel
      roadmap.md:843-846). Functional today; the swap is the sealing lane's tail.
      Size M. **Shipped 0.6.44**: serve_book reads `get_book`/`get_formats` and
      serves `get_formats`' canonical path (extension case now follows the
      catalogue, so an upper-case /show/ URL works); get_book_cover and the
      series-cover member pick (lowest id with a cover, was the ORM's unordered
      first) read cquarry behind SimpleNamespace adapters; `get_download_link`
      (the /download/ pair, same lane) came with it. The swap also carries
      upstream 84777319's access check adapted: this fork's browse layer is the
      unfiltered single-user grid, so book existence is the whole visibility
      rule. `/basic_book` stays ORM by the standing ruling. Finding along the
      way, now pinned in the harness comment: the test app auto-detects
      /opt/calibre binaries and the module default flips embed-metadata on, so
      /download used to invoke the real calibredb export against the fixture
      (whose triggerless schema calibre rebuilds destructively); the harness now
      pins `config_embed_metadata = False`, mirroring the live instance, and
      downloads in tests serve held files only.
- [ ] **`/basic_book` detail is still ORM** (`basic.py:81-84`
      `get_book_read_archived`): low priority by the standing ruling; moves only
      when it is in the way of something. Size XS.
- [x] **Upstream security cherry-picks (next fork lane; parked, not declined)**:
      8-9 substantive upstream fixes on live fork surfaces (SQLI via dbpath; the
      /show/ serve_book bypass; XXE in epub parsing; the debug_info credential
      leak; the non-admin stacktrace leak; CSP entropy; comment-column escaping;
      the download-path staged-tmp/cover-sibling pair). Recorded in both
      project.done files; re-check at the next upstream tag. Size M.
      **Shipped 0.6.44**, each verified against the live fork surface first:
      SQLI via dbpath (b5da0df4: the calibre attach was already safe through
      quote()'s URI encoding; the two unprotected app_settings literals get the
      apostrophe escape), /show/ bypass (84777319: folded into the serve_book
      swap above), XXE (224915bb: safe parsers in epub.py/epub_helper.py/fb2.py/
      goodreads_support.py; all config-gated or trimmed surfaces today, hardened
      for the day they are not), debug_info leak (d85bef6c: to_dict drops
      token/secret keys), non-admin stacktrace (fd744af7: the 500 page's stack
      is admin-only; the owner is the admin so the room is unchanged), CSP
      entropy (c23d35db: RemoteAuthToken 32 -> 128 bits; only the sealed
      kobo/remote-login paths construct one), comment-column escaping
      (42dc36cc: the clean_string filter this fork already carried in
      clean_html.py is now registered and prepended to |safe in detail.html,
      feed.xml and listenmp3.html), staged-tmp cleanup (674b47bd) and
      cover-sibling (570371cc --dont-save-cover): both on the embed-metadata
      download branches, config-off in the live instance (verified in the
      deployment's app.db), guarded for the day that changes. The code-review
      pass surfaced two siblings on the same surfaces and they landed with the
      wave: 7c715f34 (the MAIN book description sanitizes in detail.html,
      listenmp3.html and basic_detail.html, plus img joins the allowed tags)
      and 8cff413c (the attribute allowlist, so sanitized descriptions keep
      their hrefs and img srcs). And the review's kepubify finding closed the
      structural gap the wave exposed: the download embed-metadata staging
      branches (kepubify rewrite, calibre export) are stubbed declined now,
      the 0.6.40 send/convert stub family's missing member, so downloads
      serve held files only and no external binary ever runs against the
      library from that path.
- [x] **Helper adoptions when cquarry Phase 16 promotes them** (the Cross-Repo
      Implementation Rule's fork half): the ordered-VL-names helper (retires
      `cps/wings.py:33-47`), the unpiped-author display helper (retires the
      `replace("|", ",")` sites), the tag-membership id-set rollup (retires
      `cps/categories.py:29-52`), and the **Open Library ISBN switch**: `_ID_URLS`
      at `quarry_grid.py:581` moves WorldCat -> `openlibrary.org/isbn/` per
      Brandon's 2026-09-29 canonical call. Size XS each. **Shipped 0.6.43**
      against cquarry 1.25.0 (the CI pin moved v1.21.0 -> v1.25.0 with the first
      adoption). Actuals vs the row: the pipe sites numbered twenty, not nine
      (7 code, 1 filter-mirroring test, and 13 lines across 10 templates now
      using the registered `unpipe_author` Jinja filter; cps/editbooks.py keeps
      its copies -- registered-but-disabled, left venerated), and the ISBN
      switch carried the canonical table's whole shape with it: storygraph/
      mobi-asin/fictiondb/hardcover/url/uri gain buttons, kobo and douban keep
      their values as muted text without a button (babelio never matched; the
      library spells it babelio_id).
- [ ] **cquarry residue trio pull-hook**: `get_book_by_uuid`, the entity-to-ids
      resolver, and the bulk formats map are ungated in cquarry's Phase 14; this
      fork adopts whichever a surface needs (the Calibre-Companion endpoint wants
      the first; the serve_book/cover swap could use the third). No adoption is
      committed by itself; the endpoint stays waived (below).
- [x] **cquarry 1.28.3 cover.jpg-only adoption** (logged 2026-11-01, from the
      VirInvictus/cquarry#10 downstream sweep): cquarry's cover surface now
      matches Calibre exactly -- `set_cover`/`add_book` always write
      `cover.jpg` (verbatim bytes, PNG included) and the reads
      (`get_cover_path`/`get_cover_bytes`/`get_cover_last_modified`) resolve
      `cover.jpg` ONLY, the pre-1.28.3 `cover.png` fallback removed. Three
      fork items ride the next CI-pin bump (then `v1.26.0`,
      `.github/workflows/ci.yml:68`, so nothing breaks today):
      `tests/test_smallscope.py:481`
      (`test_cover_route_serves_png_primary_covers`) fails against >= 1.28.3
      and should assert the generic-cover fallthrough instead; the
      "jpg primary, png fallback" rationale comment at `cps/helper.py:945-948`
      documents the removed fallback; and png-only books (only possible from
      cquarry <= 1.28.2 writes) degrade from real art to the generic cover
      over HTTP, which matches Calibre's own GUI and is the point. Carrel's
      own cover-upload path (`cps/helper.py:1129-1161`) already converts to
      JPEG and writes `cover.jpg` directly; unaffected. Size S.
      **Shipped 0.6.46**: the pin moved v1.26.0 -> v1.28.3; the test is now
      `test_cover_route_degrades_png_only_covers_to_generic` (generic-cover
      fallthrough asserted byte-for-byte against `generic_cover.jpg`), and
      the helper comment documents the jpg-only resolution. Nothing else
      moved, as the row predicted. The release also corrected the version
      carrier's drift (`cps/constants.py` still said 0.6.44 after the
      0.6.45 tag).
- [x] **cquarry 1.29.0 date-search vocabulary adoption** (applied 2026-11-05,
      the third parity-watch escalation, sibling of the #14/#35 consumer
      issues): cquarry mirrored Calibre 9.18's five new date words
      (`lastmonth`, `thisyear`, `lastyear`, `N monthsago`, `N yearsago`;
      month words compare year + month, year words compare year only, the
      ago forms bound at the first day of the month N months back). The
      search bar evaluates through the engine (spec 13), so the words are
      user-reachable the moment the runtime's cquarry crosses 1.29.0.
      **Applied 2026-11-05**: the CI pin moved `@v1.28.3` -> `@v1.29.0`;
      the runtime picked 1.29.0 up through the rebuilt user-site (the
      Python 3.15 upgrade's restore); the suite is green against 1.29.0
      (1279 passed, 1 skipped, 68 subtests). Size XS.
- [x] **cquarry 1.31.0 adoption** (applied 2026-12-01, Carrel tracker #4/#5,
      the fourth adoption): the CI pin and the runtime move together onto
      the 1.29.3-1.31.0 window: quoted operands bind to their operator
      prefix (two-word title regexes, quoted relational dates,
      hierarchical-exact quoted tags), annotation highlights decode real
      `highlighted_text`, integer and date overflow become defined
      no-matches or ParseException, and the deepening wave's additive
      surfaces arrive. One deliberate behavior trade, accepted in the
      dispatch: a database lock held past SNAPSHOT_LEASH (10 s) now raises
      an actionable OperationalError instead of serving a raw file copy
      that could read uncommitted rows (a quick lock still opens fine).
      **Applied 2026-12-01**: the CI pin moved `@v1.29.0` -> `@v1.31.0`;
      the venv reinstalled from PyPI (1.29.0 -> 1.31.0); a new pin test
      proves the quoted-operand binding red on 1.29.0; the fork suite is
      green against 1.31.0 (108 passed) and cquarry's own suite at
      v1.31.0 is green (880 passed, 14 subtests). Size XS.

- [x] **cquarry 1.32.0 CI pin** (Carrel tracker #6). Shipped in 0.6.50 on
      2026-12-05. CI installs `@v1.32.0` and deployment uses the matching
      PyPI release.
- [x] **cquarry 2.18.0 adoption** (applied 2026-12-20, Carrel tracker #15,
      the fifth adoption; the stale pin tickets #10/#13 close with it):
      the CI pin and the runtime move together onto the 1.32.0-2.18.0
      window. Two fork changes ride it. The search bar opts into
      `safe_regex` (Carrel #14's Option A decision, landed through #17's
      flag, VirInvictus/cquarry#169): catastrophic nested-quantifier ~
      patterns are refused by the engine as SearchError before matching,
      ordinary regex untouched. `categories._tree` splits through
      `hierarchy_components()` (cquarry 2.17.2/#196) so dirty-tag opaque
      keys render as one node with their real count. cquarry 2.19.0
      (published the same day) is write-path, recovery and export work
      off this fork's read-only surface; next deliberate bump.
      **Shipped 0.6.51 (2026-12-20)**: suite 111 green against 2.18.0;
      the new tests proven red on the 1.32.0 pin. Size S.
- [x] **cquarry 2.18.0-surface adoptions: bulk formats + the change
      token** (applied 2026-12-20, Carrel tracker #12/#16, the sixth
      adoption; rides 0.6.51's floor): `grid()` prefetches
      `get_formats_bulk()` (cquarry 2.10.0 #139) scoped to the page's
      ids, so feed.xml lengths and the size lines stop falling back to
      per-format queries (the lazy fallback stays for unresolvable
      legacy rows); carrel_search, page_count and reader_state opt into
      `external_changes_detected()` (cquarry 2.17.2 #191) and refresh
      their handles in place on True, while the shared `quarry()` cache
      keeps rebuilding so the grid's identity-keyed entity maps re-derive.
      **Shipped 0.6.52 (2026-12-20)**: suite 113 green. Size S.
- [x] **cquarry 3.21.1 adoption and the detail page's custom columns** (Carrel
      tracker #11). The pin and the runtime move from 2.19.2 to 3.21.1.
      `build_detail` now carries the custom columns, which the detail page had
      silently dropped since it left the ORM, and the browser reader checks a
      device position with `collapse_cfi()` before opening at it.
      **Shipped 0.6.55 (2027-01-01)**: suite 121 green. Size S.
- [ ] **Reader surfaces with nothing to show yet** (Carrel tracker #11, recorded
      2027-01-01). cquarry can already read annotations for export, entity
      notes, the per-book `data/` files, Calibre's full-text index and a book's
      OPF. The library holds no annotations, no notes, no `data/` files and an
      empty index, and nothing asks for an OPF, so none of them is built.
      Reopen each one when its data exists.
- [x] **Known search divergences pending cquarry fixes** (logged 2026-12-18,
      from the cquarry 9.21 parity audit): the search bar evaluates through
      cquarry's SearchEngine (spec 13), so three Calibre 9.21 search fixes
      cquarry has not yet mirrored are user-reachable in this fork's search
      box today. Tracked upstream: VirInvictus/cquarry#142 (identifier
      `=true`/`~true` treated as presence tests and silently matching
      nothing -- a book whose identifier value is literally `true` is
      unreachable via `identifiers:key=true`), #144 (regex searches
      lowercase values first, breaking inline case groups like
      `(?-i:beta)`), #145 (a leading period in a regex query matches the
      whole library). Nothing to do in this repo until cquarry ships the
      fixes; bump the CI pin (`@v1.32.0` -> the fix release) then, and the
      divergence class closes itself. Also upstream 9.21 added a
      case-sensitivity preference for identifier values and a configurable
      hierarchy separator -- features this fork has never exposed; no
      action. **Closed 0.6.51**: the pin moved to `@v2.18.0` and all three
      fixes shipped inside the window crossed (closed upstream 2026-12-18),
      so the divergence class closed itself, as the row promised.

## Declined (the D-lane record; reversal needs a new recorded decision)

- Read-only by construction (Carrel spec 1.4/7/14): no code path writes the
  library; metadata.db attaches `?mode=ro` and the tests pin it.
- Reading-status writes waived permanently (Carrel spec 5.1/5.2; the fork
  patchnotes waiver line): status is Brandon-curated and read-only from the web.
- No conversion-on-download (the send/convert chain was stubbed at 0.6.40); held
  formats only.
- No reading-position write path (Carrel spec 8.5): devices write positions
  through Calibre desktop; the fork only consumes `last_read_positions`.
- No user management, no web metadata editing, no shelves, no registration, no
  multi-library, no kobo sync (config-off and sealed; upstream's own server ships
  no kobo endpoint either).
- The Calibre-Companion JSON endpoint and the OPDS custom-column content block:
  waived 2026-09-11 (no consumer; KOReader consumes the feeds as they ship).

## Traps and standing notes

- Patch upstream `.py` via shell heredoc (the rebase-cleanliness rule in
  AGENTS.md); templates, CSS, and our own new modules edit normally.
- Entity URLs are `/<data>/<sort_param>/<id>` while overview pages are bare.
  Since 0.6.42 (commit 26890015) a wrong-shaped entity URL 404s instead of
  rendering entity 1: the id-less rules default `book_id` to a 0 sentinel and
  `books_list` aborts for the seven entity datas (`web.py:920-968`); the
  non-entity datas keep the defaulted id by design (the download page's user
  id among them). The shape rule still matters for anything new you wire up.
- cquarry's version lives in two places that drift apart: the CI pin and the
  deployment venv. Moving the pin does not touch the venv; 0.6.53 and 0.6.54
  ran on 2.18.0 there while CI tested 2.19.2. Upgrade the venv in the same
  release and read the version back.
- cquarry's template evaluator covers plain fields and four functions. Anything
  else, `select()` included, renders the raw value, so `_composite_text`
  resolves `{identifiers:select(key)}` itself and leaves other functions blank.
- The stats-metrics tripwire lives in Carrel spec 12.3 (a fourth library-metrics
  consumer triggers the headless-layer conversation).
- The 1.0.0 gates are the sign-off boxes in Carrel's roadmap; this file adds
  none.
