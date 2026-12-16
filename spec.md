# Spec: configurable feeds with a link page

Status: draft

## Goal

Read any configured RSS or Atom feed in any RSS reader, and choose between the original article and its archived version when opening an item.

## Problems today

- Item links go straight to archive.today. When an article isn't archived, the reader lands on a "No results" page with no way to reach the original.
- The feed URL is hardcoded, so adding a feed means changing code.

## Solution

```
feeds.toml ──> GitHub Actions (every hour) ─> feeds/<name>.xml ──> RSS reader
                                                                       │ open item
                                                                       ▼
                                              index.html?url=<article URL>
                                              ├─ Original
                                              ├─ Archived version (may not exist)
                                              └─ Save to archive.today
```

## Branches

| Branch | Contents | Changed by |
|---|---|---|
| `main` | Code, `feeds.toml`, link page source (`site/index.html`) | You |
| `gh-pages` | Published site: `index.html`, `feeds/<name>.xml`, `.nojekyll` | The workflow only |

GitHub Pages serves the root of `gh-pages`. That branch holds a single commit, replaced on each update, so old feed versions don't pile up. `main` no longer receives automatic commits.

In the workflow, `gh-pages` is checked out in `public/`, which is ignored by git on `main`. The command writes feeds to `public/feeds/`.

## Configuration

`feeds.toml`, at the root of the repository:

```toml
page_url = "https://vmttn.github.io/feed-archived/"
keep_days = 3

[feeds]
lemonde = "https://www.lemonde.fr/rss/une.xml"
```

- `page_url`: public address of the link page.
- `keep_days`: maximum age, in days since publication, of articles kept after they leave the original feed (see [History](#history)). Optional, 3 by default. 0 turns history off.
- `[feeds]`: one `name = "URL"` line per feed. The name sets the feed's address, `<page_url>feeds/<name>.xml`.
- Names may only contain `a-z`, `0-9` and `-`. URLs must be `http` or `https`.
- An invalid or empty configuration stops the run before anything is downloaded or written.

Adding a feed takes one line and no code change.

## Feed generation

For each feed:

1. Download it.
2. Replace each item's link with `<page_url>?url=<article URL>`. Tracking parameters (`xtor`, `utm_*`) are removed first, then the whole article URL is percent-encoded.
3. Add the recent articles that are no longer in the original feed (see [History](#history)).
4. Write the result atomically to `public/feeds/<name>.xml`.

| Format | Link to replace |
|---|---|
| RSS 2.0 | `channel/item/link` text |
| Atom | `href` of `entry/link` where `rel` is `alternate` or missing |

Everything else stays unchanged, including `guid` and `id`, so readers don't show old items as new. Items without a link are left as they are.

### History

Original feeds can be short: Le Monde's holds about 16 articles. The RSS reader (Feeder, on Android) fetches from the phone, and Android can delay that for hours. Generated feeds therefore keep articles for a few days, so that a late refresh doesn't miss any.

- The history comes from the previous `public/feeds/<name>.xml`. There is no other storage.
- Articles are matched by `guid` (RSS) or `id` (Atom), or by link if they have neither. Each article appears once.
- Articles in the original feed come first, in their original order and latest version, whatever their age. Kept articles follow, newest first.
- A kept article is dropped once it is more than `keep_days` old, based on `pubDate` (RSS), or `published`, then `updated` (Atom). Without a readable date, it is dropped as soon as it leaves the original feed.
- Links of kept articles already point to the link page and are not rewritten again.
- If the previous file is missing, unreadable or in another format, the feed is generated without history. Unless the file is simply missing, a warning is printed.

With 3 days, Le Monde's feed should hold about 210 articles.

### Errors

- If a feed fails (download error, invalid XML, unknown format, no item links), its previous file is kept and the other feeds are still processed.
- The command prints one error per failed feed and exits with 1 if any failed.
- Files in `public/feeds/` that no longer match a configured feed are deleted.

## Link page

`site/index.html` is a single static file with no dependencies. It reads `url` from the query string and shows the article URL and three links:

| Link | Target |
|---|---|
| Original | `<article URL>` |
| Archived version (may not exist) | `https://archive.ph/newest/<article URL>` |
| Save to archive.today | `https://archive.ph/?url=<encoded article URL>` |

- The save link opens the submit form with the URL filled in. The user submits it.
- Only `http` and `https` URLs are accepted. If `url` is missing or invalid, the page shows a short message and no links.
- The URL is inserted as text, never as HTML.
- The page makes no network requests, never redirects, and sends no referrer.
- It is usable on a phone, follows the light or dark theme, and asks search engines not to index it.

## Workflow

`.github/workflows/update.yml` runs every hour, day and night (`17 * * * *`, away from the top of the hour, when GitHub's scheduler is busiest). Le Monde's feed holds about 16 articles and typically gains 10 in 3 hours, so a slower schedule can miss some.

It also runs when `main` is pushed, so changes to the configuration or link page go live right away. It:

1. Checks out `main`, then `gh-pages` into `public/`.
2. Runs the tests. If they fail, nothing is published.
3. Generates the feeds and copies `site/index.html` into `public/`.
4. If anything changed, replaces the commit on `gh-pages` and force-pushes that branch only.

Feeds that succeeded are published even when another one failed, and the run is still marked as failed. The previous file of a failed feed comes from the `gh-pages` checkout.

## Migration

1. Create `gh-pages` with the link page and the first generated feeds.
2. In the repository settings, switch GitHub Pages from `docs/` on `main` to the root of `gh-pages`.
3. Resubscribe in the RSS reader: Le Monde's feed moves from `feed.xml` to `feeds/lemonde.xml`.
4. Once the new feed works in the reader, clean up `main` by removing `docs/` from its whole history. This also drops the "Update feed" commits (536 as of 2026-12-16), since they only touch `docs/feed.xml`.

### Cleaning up `main`

This rewrites published history and needs a force-push, so it comes last and is done by hand:

1. Disable the workflow, so that nothing is pushed in the meantime.
2. Back up the repository: `git clone --mirror`, kept outside the working copy.
3. In a fresh clone, run `uvx git-filter-repo --invert-paths --path docs/ --refs main`. Commits left empty are removed.
4. Check that the files on the new `main` match the old one, apart from `docs/`, and that no "Update feed" commit remains.
5. Add the `origin` remote back if `git-filter-repo` removed it, then force-push `main` only, with `--force-with-lease=main:<old hash>`. `gh-pages` is not touched.
6. Enable the workflow again and run it once.
7. Replace other local clones with fresh ones. Pulling into an old clone would bring the old history back.

Commit hashes on `main` change. GitHub may still serve old commits by hash for a while.

## Out of scope

- Detecting whether an article is archived. In a test, archive.ph returned what looked like the same challenge page for an archived URL and a made-up one.
- Submitting articles to archive.today automatically.
- Passing a feed URL at request time. That needs a server, since RSS readers don't run JavaScript.
- Use by other people. The feeds are for personal use: their URLs are public but not listed anywhere, and the link page doesn't link to them.
- RSS 1.0 and JSON Feed.
- Feeder's "fetch full article" option. It downloads the item's link, which is now the link page, so it should stay off for these feeds.

## Acceptance criteria

- [ ] Adding a line to `feeds.toml` and running the workflow publishes a new feed.
- [ ] RSS and Atom items both open the link page, and fields other than the link are unchanged.
- [ ] Article URLs containing `?`, `&`, `#` or accented characters reach the link page intact.
- [ ] An article that leaves the original feed stays in the generated one until it is `keep_days` old, then disappears.
- [ ] An article whose title changes appears once, with the new title.
- [ ] One broken feed doesn't stop the others from being updated, and the run is marked as failed.
- [ ] Removing a feed from `feeds.toml` deletes its file.
- [ ] A scheduled run adds no commit to `main`, and `gh-pages` still has a single commit.
- [ ] After the migration, `main` has no `docs/` directory and no "Update feed" commit in its history.
- [ ] A `javascript:` URL passed to the link page produces no link.
