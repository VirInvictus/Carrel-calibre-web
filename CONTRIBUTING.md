# Contributing

This fork is built for one reader and one library. Feature work is closed, but
bug reports are welcome.

- **Report a bug** on [Carrel's tracker](https://github.com/VirInvictus/Carrel/issues).
  It covers both repos; this one has no issue tracker. Say what you did, what
  happened, and which version you run (`STABLE_VERSION` in `cps/constants.py`).
- **Bugs that also happen in calibre-web** belong
  [upstream](https://github.com/janeczku/calibre-web/issues).
- **Security problems:** see `SECURITY.md`.

If you want to send a patch, open an issue first. Work from the `smallscope`
branch, and read `AGENTS.md` and Carrel's
[specification](https://github.com/VirInvictus/Carrel/blob/main/spec.md). Three
rules decide most reviews:

1. Nothing may write to the Calibre library.
2. New code goes in its own module, and upstream files change as little as
   possible.
3. Behaviour comes with a test that fails without it.

Before sending it, run the tests and the linter the way
`.github/workflows/ci.yml` does:

```sh
python -m unittest discover -s tests
ruff check <the files CARREL_PY lists>
ruff format --check <the same files>
```
