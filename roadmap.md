# Roadmap (Carrel-calibre-web)

Open work for the fork. The contract lives in `~/.gitrepos/Carrel/` (`spec.md`),
release detail in `patchnotes.md`, and the 1.0.0 sign-off boxes in Carrel's
roadmap. Bugs for both repos live in Carrel's issue tracker.

Base: calibre-web 0.6.26, branch `smallscope`. Fork version 0.6.59
(`cps/constants.py`), suite 149 tests.

## Open work

- [ ] **Review each new calibre-web tag** and port what reaches a live surface.
      Done through 0.6.28 (fork 0.6.57). Moving the base past 0.6.27 means
      rewriting the stylesheet for Bootstrap 5 and is a project of its own
      (Carrel spec 3).
- [ ] **Replace bleach.** It is no longer maintained, and upstream moved to nh3.
      The one open advisory is in `linkify()`, which this fork never calls, so
      nothing is urgent. nh3 is a new dependency and needs Brandon's approval.
- [ ] **`/basic_book` still reads the ORM** (`get_book_read_archived` in
      `cps/basic.py`), along with the other reads Carrel spec 6.3 lists. Low
      priority by standing ruling: each moves when it is in the way.
- [ ] **Three cquarry helpers are there to adopt when a surface needs one:**
      `get_book_by_uuid`, the entity-to-ids resolver and the bulk formats map
      (the grid already uses the last). None is committed by itself.
- [ ] **Reader surfaces with nothing to show yet** (Carrel #11, checked
      2027-01-01). cquarry can read annotations for export, entity notes, the
      per-book `data/` files, Calibre's full-text index and a book's OPF. The
      library holds no annotations, notes or `data/` files and its index is
      empty, and nothing asks for an OPF. Reopen each one when its data exists.

## Declined

Reversing one needs a new recorded decision. This is also the fork's entry in the
Calibre parity ledger (cquarry's roadmap, "The parity program").

- **Library writes.** Read-only by construction (Carrel spec 1.4, 7 and 14):
  `metadata.db` attaches `?mode=ro` and the tests pin it.
- **Reading-status writes** (Carrel spec 5). Status is Brandon-curated.
- **Conversion on download.** Held formats only; the send and convert chain has
  been stubbed since 0.6.40.
- **A reading-position write path** (Carrel spec 8.5). Devices write positions
  through Calibre desktop; the fork only reads them.
- **User management, web metadata editing, shelves, registration, multiple
  libraries and Kobo sync.**
- **The Calibre-Companion JSON endpoint and custom columns in OPDS.** Waived
  2026-09-11: nothing consumes them, and KOReader reads the feeds as they ship.

## Traps and standing notes

- Patch upstream `.py` through a shell heredoc (see `AGENTS.md`).
- Entity URLs are `/<data>/<sort_param>/<id>`; overview pages are bare. A
  wrong-shaped entity URL answers 404 since 0.6.42, except for the non-entity
  pages, which keep a default id on purpose.
- cquarry's version lives in the CI pin and the deployment venv, and the two
  drift. 0.6.53 and 0.6.54 ran on 2.18.0 while CI tested 2.19.2.
- cquarry's template evaluator does not cover Calibre's whole language. Since
  3.22.0 a composite column it cannot evaluate is empty, in search and on the
  book page alike.
- cquarry's `date:` search counts UTC days. The statistics page shows local
  days, so the two are never linked (Carrel spec 12.1).

## Shipped

Finished rows, with their audit notes, are in git: `git show v0.6.58:roadmap.md`.
`patchnotes.md` has every release.
