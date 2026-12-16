# GitSteam

[Visit GitSteam in English](https://gitsteam.51winwin.com/?lang=en) · [简体中文 README](README.md) · **English**

**Browse GitHub like you browse Steam.**

Half the fun of browsing Steam is opening the store with no idea what to play and leaving with three new games on your wishlist.

On GitSteam, you can leave the search box empty, too. You might stop to watch a tiny desktop cat go fishing in [KuroCat](https://gitsteam.51winwin.com/?lang=en#kurocat) and end up rewriting the drum beat of a favorite song in [Toaster](https://gitsteam.51winwin.com/?lang=en#gh-repo-1422602820).

Browse the featured demos or check the newest projects on the charts. Star anything you want to try, and **My Stars becomes your project wishlist**.

## Explore the site

- **Watch a demo.** Switch between featured projects on the [home page](https://gitsteam.51winwin.com/?lang=en#discover). Open the current demo to browse videos, images, GIFs, and audio. If a source blocks embedding, follow the link to the author's page.
- **Find a project.** Press ⌘K or Ctrl+K to search in English or Chinese. Search handles synonyms and common spelling differences. Browse by category or collection, or visit the [charts](https://gitsteam.51winwin.com/?lang=en#charts). Popularity uses cumulative GitHub stars. New projects are ordered by repository creation date. Each repository has its own refresh time.
- **Try it.** Open a project and choose Download to see recognized packages from the latest official GitHub release. You can select a different operating system. If the author offers no suitable installer, check the release page or download the source ZIP. GitHub serves the files directly. No GitSteam account is required.

Use the sidebar on desktop or the bottom navigation on mobile. The menu in the top right includes quick search, recent views, and the management link.

The hosted site defaults to Simplified Chinese for IP addresses in mainland China and English elsewhere. Local previews and private networks use your browser language. Use the language selector in the header or sign-in window to save a preference in this browser or switch back to automatic selection. Links with [`?lang=en`](https://gitsteam.51winwin.com/?lang=en) or [`?lang=zh`](https://gitsteam.51winwin.com/?lang=zh) set the language for a single visit.

## Save projects

Dismiss the sign-in prompt to keep browsing. It appears once per tab for guests. Save a star in this browser, or sign in to sync it across devices. Browser-only stars stay separate from your account. Your recent views stay on this device.

A GitSteam star saves a project on GitSteam. GitHub sign-in and starring on GitHub are disabled. Personal accounts have no administrative privileges.

Usernames can include Chinese characters. Passwords must be 8–128 characters long, with no character class requirements. Select your username to change your password or sign out. Password recovery is currently unavailable. If a session check fails, retry it in the dialog.

**Moving from the old domain.** Project links redirect to GitSteam. Sign in again on the new domain to access your account stars. Open the [read-only list on the old domain](https://gitanidea.51winwin.com/local-stars) in your original browser to revisit and save browser-only stars on the new site. The list is never uploaded or merged automatically.

## Quick start

On macOS or Linux, run the server from the repository root with Python 3.9 or newer. The application uses only the Python standard library. No API key, package installation, or frontend build is required.

```sh
git clone https://github.com/jordanxjason08-ironman/GitSteam.git
cd GitSteam
python3 -m backend --host 127.0.0.1 --port 4183
```

Alternatively, run `sh scripts/start-preview.sh`. Open the [local home page](http://127.0.0.1:4183/?lang=en#discover), [charts](http://127.0.0.1:4183/?lang=en#charts), or [discovery settings and review queue](http://127.0.0.1:4183/?lang=en#updates).

| | Local preview | Hosted site |
| --- | --- | --- |
| Catalog | Starts with 16 curated projects and 1,340 media references. Additions stay in local SQLite. | Includes projects added to the live database. Cloning this repository does not copy live data. |
| Management | Use `/#updates` on the loopback server. | [Management](https://gitsteam.51winwin.com/manage#updates) requires separate administrator credentials. The public status endpoint exposes only the catalog version. |
| Scheduler | Runs while the local process is running. | A dedicated systemd service starts at boot and runs independently of your computer. |

Media, release information, and discovery use external sources. GitSteam keeps links to the original media and its source pages. It does not mirror or transcode files.

## How discovery works

By default, the scheduler checks weekly for up to eight new repositories across creative coding, generative art, animation, AI agents, and desktop companions. You can run a check immediately, submit a public GitHub repository URL, change the batch size or score threshold, and choose weekly, every 30 days, or manual updates. After a restart, the service checks for missed runs. The management page shows progress, partial results, and failure reasons.

The rule-based score considers audience fit, demos, instructions, maintenance, licensing, and community adoption. A project needs at least 70 points by default and must meet the content requirements to enter the catalog automatically. The rest go to a review queue with the reasons for each decision. Reviewers can accept or defer them.

The service resolves relative media links from the repository README and official website, removes duplicates, and skips badges. Project guides use the available README content. If instructions are missing, GitSteam leaves those steps out. New projects use the original English description or README where available and otherwise link to the source.

Chinese text is applied at display time, leaving repository identities, media URLs, and source records intact. Curated translations take precedence. New English descriptions and media titles can be translated in the background by MyMemory. Each request has a four-second timeout and a 450-byte UTF-8 limit. The service budgets 4,500 source characters per UTC day. When translations are pending or unavailable, the original text stays visible.

## Optional configuration

Copy [`.env.example`](.env.example) to an untracked `.env` file, set the options you need, and restart the backend. Keep secrets out of Git, logs, and frontend assets.

| Variable | Behavior |
| --- | --- |
| `GITHUB_TOKEN` | Increases the available GitHub API quota for public repository queries. |
| `AI_BASE_URL`, `AI_MODEL`, `AI_API_KEY` | Set all three to enable model-assisted summaries and scoring. The endpoint must support Chat Completions with `json_schema` structured output. No model is selected by default. Failures fall back to rule-based scoring. |
| `TRANSLATION_ENABLED` | Chinese display mappings and background translation are enabled by default. Set to `0` to disable them. Translation requires no model or API key. |

## Source and data

| Path | Contents |
| --- | --- |
| `backend/` | HTTP service, discovery, scoring, scheduling, accounts, release lookup, and SQLite storage. |
| `dist/` | Frontend source maintained directly here. See `search.js`, `catalog.js`, and `updates.js` for search, catalog updates, and review. |
| `dist/i18n.js`, `dist/project-en.js` | Interface localization and English project guides. |
| `src/project-copy.json`, `src/media-inventory.json` | Curated project descriptions and media references. |
| `src/project-guides.json`, `src/chinese-translations.json` | Edited Chinese guides and translations for discovered projects. |
| `.work/discovery.sqlite3` | Catalog, review queue, jobs, and settings. Automatic backups go to `.work/backups/` before batches and migrations. |
| `.work/accounts.sqlite3` | Personal accounts and synced stars. Back this up separately. |
| `.work/chinese-cache.sqlite3` | Translation cache, queue, daily usage, and backoff state. |

Git ignores `.work/`. To restore a local catalog, stop the backend, save a separate copy of the current database, and restore the selected backup to `.work/discovery.sqlite3`. Restart and check the project count, browsing, review queue, and updates.

Back up all three production databases before deployment. Keep live data in place during application rollbacks. Never overwrite production with a local database.

## Tests and generated files

Use Node.js with the built-in test runner for frontend tests and Python's standard library for backend tests.

```sh
node --test tests/*.test.mjs
python3 -m unittest discover -s tests -p 'test_backend*.py' -q
```

Only run the following command after editing the curated project data. It rebuilds `dist/projects.js` without changing projects in SQLite.

```sh
node scripts/assemble.mjs
```

## Deployment and attribution

The [deployment examples](deploy/) cover Nginx, systemd, regional language selection, and release checks. Set your own domains, certificates, service paths, and separate administrator credentials before hosting a site. Keep the development server on loopback. Production mode uses `python3 -m backend --production` with credentials provided by the service manager.

GitHub sign-in and external starring are disabled by default. Review the [OAuth callback origin](backend/github_account.py) and legacy links for your own deployment. Projects and media belong to their respective creators. Download links lead to the original GitHub releases or files. See the [font license](dist/fonts/LICENSE.txt) for the bundled typeface.
