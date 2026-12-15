# Listing Watch Feeds

A public Listing Watch Plugin. Its Spiders read only data that sites publish for programs to read: RSS and Atom feeds, and job boards' public posting APIs (Ashby, Greenhouse, Lever). Spiders that scrape a specific site's pages belong in the private `jprevc/listing-watch-spiders` repo, never here: see `docs/adr/0001-public-spiders-read-published-data-only.md`. Test fixtures are synthetic, never pages or feeds copied from a real site.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for `jprevc/listing-watch-feeds` (via the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default five canonical labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout: `GLOSSARY.md` + `docs/adr/` at the repo root. See `docs/agents/domain.md`. The Core's terms (Query, Spider, Item, Plugin) are defined in `jprevc/listing-watch`'s `GLOSSARY.md`.

### Checks

Run what CI (`.github/workflows/main.yml`) runs before calling a change done:

    uv sync
    uv run pytest
    uv run ruff check .
    uv run mypy .
    uv run pylint listing_watch_feeds tests

While iterating, run one test file or test: `uv run pytest tests/test_core.py -k <name> --no-cov`.

Coding standards: `CODING_STANDARDS.md`.
