# AGENTS.md (Carrel-calibre-web)

Fork of janeczku/calibre-web carrying the code side of Carrel, a single-user
reading room for Brandon's curated Calibre library. **The contract lives in the
companion repo:** `~/.gitrepos/Carrel/` (`spec.md`, `roadmap.md`, `AGENTS.md`).
Read those before changing anything here. This repo's own open work lives in
`roadmap.md` (created 2026-09-29 during the parity scoping); the companion
roadmap keeps the contract-side record and the historical fork blocks.

## Hard rules

- Work only on the `smallscope` branch (cut from tag `0.6.26`). `master`
  tracks upstream; never commit to it. The branch and `cps/smallscope.py` keep
  their original names on purpose: renaming them would churn the upstream diff
  for no benefit.
- `metadata.db` is attached read-only by design and must stay that way. No code
  path may write the library, and no test may touch `~/docs/Calibre Library/`.
  Tests use the fixture DB in `tests/`.
- `cps/static/css/kanagawa-dragon.css` is VENDORED from `Carrel/theme/` via
  `just sync-theme`; edit it there, not here.
- Keep the diff rebase-friendly: disable routes rather than delete files, put
  new code in new modules. (The one deletion is the dead ORM behind the
  sealed advsearch, 0.6.36: deliberate, patchnoted, and amended into
  Carrel's spec 6.2 on 2026-09-11.)
- Upstream code style applies in upstream files (GPL-3.0 third-party code;
  match what is there, not the personal conventions).
- **Patch upstream `.py` files via shell (a python heredoc), never with an
  agent's Edit/Write tools.** A format-on-edit hook may be active, and it
  reformats the whole file, which poisons rebases. Templates, CSS, and our own
  modules are fine to edit normally.

## The modules that are ours

Everything Carrel adds lives in its own file, so the upstream diff stays small.

| file | what it does |
| --- | --- |
| `cps/single_user.py` | authenticates the owner per request; seals the credential paths (`/login`, `/logout`, `/register`, `/admin/user/new`, `/admin/usertable`) and, since 0.6.40, the admin machinery (`/get_update_status`, `/get_updater_status`, the user AJAX trio, `/ajax/pathchooser`, `/shutdown`, `/reconnect`) |
| `cps/smallscope.py` | `trim()` disables blueprints; `seal_browse_surfaces()` 404s `/hot`, `/rated`, `/discover`, `/advsearch`, `/table`, `/ajax/listbooks`, `/ajax/table_settings` and, since 0.6.42, the OPDS mirrors `/opds/hot`, `/opds/discover`, `/opds/rated`, by path prefix |
| `cps/carrel_search.py` | resolves the search bar through cquarry's engine |
| `cps/library_cache.py` | the one cache rule (mtime + library UUID, served stale-while-revalidate since 0.6.47) every Carrel surface shares, plus the shared cquarry handle |
| `cps/page_count.py` | cached native page counts for the detail page |
| `cps/wings.py` | Calibre virtual libraries as browse sections |
| `cps/saved_searches.py` | Calibre saved searches as browse sections (cquarry `search:"Name"` interpolation) |
| `cps/reader_state.py` | detail-page progress + highlights via cquarry extractors; also the reader's position sync (`latest_position`) |
| `cps/categories.py` | the dot taxonomy as a tree, with descendant roll-up |
| `cps/palette.py` | the Ctrl-K index, emitted as JS |
| `cps/quarry_grid.py` | the cquarry-backed grid: entry adapters + pagination shim over `list_books()`; `build_detail()` and the custom columns on the book page; also backs the /search results page (SEARCH_SORTS maps the sort header) and the /basic fallback search |
| `cps/reading_shelf.py` | the front page's Currently Reading shelf |
| `cps/series_info.py` | series position, holdings, gaps |
| `cps/stats.py` | headless metrics plus the `/statistics` route and the front page strip |
| `cps/lcc.py` | Library of Congress class and subclass names, for the call-number shelf |
| `cps/static/js/` | `palette.js`, `cattree.js`, `keynav.js`, `stats.js`, vanilla and self-contained |

A new module also goes in `CARREL_PY` in `.github/workflows/ci.yml`, or ruff
never sees it.

The ones that derive anything cache on `metadata.db`'s mtime **and the library's UUID**, the
idiom `wings.py` established and the cquarry 1.3 adoption generalized
(mtime-only is the documented degraded mode). Since 0.6.47 the delivery is
stale-while-revalidate: Calibre desktop touches the mtime every few
seconds, so a moved signature serves the last good value and re-derives in
a throttled background thread instead of rebuilding inline; `flush()` is
the synchronous escape hatch and the tests pin through it. The
503-on-vanish convention is unchanged (an unreadable library raises, never
serves stale).

## Rebase posture

Against the 0.6.26 base, four files carry the fork's mass and will
conflict on any upstream touch: `web.py` (~2100 changed lines),
`helper.py` (~1100), `opds.py` (~700), and the advsearch deletion in
`search.py` (~450). Budget a session for those. The done-right
counterexamples: `main.py` (+33 lines, mostly registrations and seals),
`constants.py` (one line), `admin.py` (6), `db.py` (50, the two attach
sites, the enum branch and two ported fixes). Rebases onto new upstream tags are
deliberate events (Carrel spec 3), not routine pulls.

**Upstream 0.6.28 is on Bootstrap 5** and moved its templates into
`cps/themes/`. Carrel's stylesheet is written against Bootstrap 3, so a rebase
past 0.6.27 is a project of its own. Until then, read each new tag's commits and
port what reaches a live surface, with a test and the upstream hash in the
patchnotes. Reviewed so far: everything up to 0.6.28 (fork 0.6.57).

**Dependencies:** `requirements.txt` floors sit above published advisories.
Raise them in `pyproject.toml` too, and upgrade the deployment venv in the same
release. cquarry's pin lives in `ci.yml` and the venv, and the two have drifted
apart before; read the venv's version back.

## Things that will bite you

- **calibre-web has two URL shapes.** Overview pages are bare (`/author`,
  `/series`, `/category`); an individual entity is `/<data>/<sort_param>/<id>`.
  Getting it wrong used to render entity 1 without a 404 (the id lands in
  `sort_param` and `book_id` silently defaulted to 1; Stephen King once opened
  Troy Denning). Since 0.6.42 the entity datas 404 without a real id
  (`cps/web.py` `_ENTITY_DATAS` + the 0 sentinel in the defaults loop), but
  the shape rule still holds for anything new you wire up.
- **Only leaf tags are assigned in this library.** `Fic.Fantasy.Epic.Gods`
  exists; `Fic.Fantasy` does not. Anything walking the taxonomy has to
  synthesise the intermediate nodes from path prefixes.
- **`index.html`'s sort header builds `web.books_list` URLs.** Any custom page
  reusing that template must be excluded from the header, or it 500s on a
  `BuildError`. Wings and categories both hit this.
- **Jinja macros do not see the template context** unless imported
  `with context`. The category tree failed silently this way: no error, nothing
  expanded.
- **Specificity, repeatedly.** Stock `style.css` and Bootstrap both carry
  selectors longer than the obvious override (`.container-fluid .book .cover
  span img` is 0-3-2, `.btn-primary.active` is 0-2-0, `.navbar-brand` uses
  `!important`). Source order does not save you.
- **The library cannot know how long a series is.** Calibre's highest index is
  what is held, not the length. Never render it as "of N".
- **flask-login is vendored as `cps.cw_login`.** The upstream package name does
  not resolve in this venv.

## Running and testing

```sh
# run (no login; -i binds the LAN deliberately, see spec 11.3)
CALIBRE_DBPATH=~/.calibre-web ~/.local/share/carrel/venv/bin/python cps.py -i 0.0.0.0
# or: just serve   (from the Carrel repo)

~/.local/share/carrel/venv/bin/python -m unittest discover -s tests
```

The test harness mirrors `main()`'s blueprint registration and **must be kept
in sync with it**. It has drifted twice: once when `seal_browse_surfaces` was
added to `main.py` but not the harness, so the Phase 8 route cuts were never
actually exercised. Since 0.6.40 a committed ast parity test fails the suite
in both directions if the two lists diverge; still, if you register something
in `main.py`, register it there too.

Error handlers are not registered in the harness, so call `cps.error_handler`
directly to test one. OPDS routes ask for basic auth even here; the tests send
the fixture account's header.

The harness does not log in. Every assertion therefore doubles as a regression
guard on `single_user.py`; commenting the shim out fails most of the suite.

## Screenshots

`docs/screenshots/` feeds both READMEs, which are public. Regenerate after visual
changes, and leave the library's `source` values out of the picture. The grid
lazy-loads its covers, so set every image to `loading="eager"` and wait for it
before capturing, or the shot has empty tiles.

## Release flow

Commit and push verified work on `smallscope` (the standing push grant in
the global file; force-pushes still need approval), wait for CI to go
green, then tag when the change warrants a fork version: annotated tag at
the release commit, message = the `patchnotes.md` entry verbatim
(`--cleanup=verbatim`; the full tag procedure lives in
`~/.zcode/AGENTS.md`). There is no VERSION file. The version lives in
`STABLE_VERSION` (`cps/constants.py`), the patchnotes heading
(`## Title (date, 0.6.NN)`) and the top of `roadmap.md`; move them together.
