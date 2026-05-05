# stuff-i-like

The time spent endlessly scrolling twitter and curating a list composed of your very favorite things produces something tragically ephemeral. 
Your favorite tweets are at the mercy of a platform that detests its users and at the mercy of users who have plenty of good reasons to delete their accounts.

This tool scrapes your twitter likes and lets you browse them in a local web viewer.

Keep around the best parts of the app then maybe log off.


## Stack

- **gallery-dl** with `transform: false` — saves the full GraphQL response per tweet. Captures every field we can get: quote/reply links, edit history, view counts, etc.
- **FastAPI viewer** (`viewer.py`) — Reads JSONs on startup, transforms to a UI shape, serves via paginated API on a single HTML page.

## Prerequisites

- `uv` (Python package/runtime manager)
- `ffmpeg` (gallery-dl uses it to mux some video formats)
- A logged-in browser session on x.com

## One-time setup

### 1. Export cookies

Twitter requires auth to read your likes. Export browser cookies in Netscape format and save as `cookies.txt` in the project root. Cookies last ~2 weeks before they're invalidated — re-export when scraping fails with `AuthRequired`.

### 2. Install deps with `uv sync`

### 3. (Optional) Install the viewer as a systemd service

See `stuff-i-like.service` snippet at the bottom of this README to serve this at http://localhost:8002.

## Scraping

The first run pulls everything from your most-recent like backwards through your archive. X's likes endpoint returns items in like-time order (most recent first). gallery-dl tracks downloaded tweets in `downloads/.archive.sqlite3` so re-runs skip duplicates.

```bash
# pull everything
./scrape.sh <your-handle>

# pull a slice
./scrape.sh <your-handle> --range 1-200

# scrape continuation: --range past your existing total just no-ops
./scrape.sh <your-handle> -o skip=true --range 1-5000
```

`-o skip=true` overrides the default `skip: abort:5` config so re-runs walk through already-archived items and pick up new ones at the end without aborting. After scraping, refresh the viewer's index with the `↻` button.

## Output

```
downloads/
  <author_handle>/
    <tweet_id>_1.jpg          # media files, _N for multi-media tweets
    <tweet_id>_2.mp4
    <tweet_id>.json           # raw GraphQL response per tweet
  .archive.sqlite3            # tracks (rest_id, num) tuples to dedupe
```

Per-tweet JSON shape (raw, abridged):

```json
{
  "rest_id": "...",
  "core": { "user_results": { "result": { ... author profile ... } } },
  "legacy": {
    "full_text": "...",
    "created_at": "Mon May 12 01:19:21 +0000 2025",
    "favorite_count": 31621,
    "is_quote_status": true,
    "in_reply_to_status_id_str": null,
    "extended_entities": { "media": [ ... ] }
  },
  "quoted_status_result": { "result": { ... full quoted tweet ... } },
  "views": { "count": "710882" },
  "user_likes": "<your_handle>"
}
```

## Viewer

`viewer.py` is a tiny FastAPI app:

- `GET /` — serves `static/index.html` (the SPA)
- `GET /api/tweets?page=N&page_size=100&author=&q=&has_video=` — paginated JSON
- `POST /api/refresh` — rebuild index from disk
- `GET /media/<author>/<filename>` — static-serves files from `downloads/`

### Index transformation

`build_index()` reads every `*.json`, runs `_transform()` to convert raw GraphQL into a viewer-friendly shape with: id, date, content (t.co URLs expanded, media-shortener URLs stripped, HTML entities un-escaped), author, stats, media (globbed from disk), and quote/reply/retweet links.

A second pass collapses quote-target ghosts: if tweet A quotes tweet B and both are archived, B is inlined inside A's card.

### Frontend

Single static HTML, vanilla JS, no build step. Twitter-ish dark theme.

**Keyboard:**
- `j` / `k` — snap to next / previous tweet (instant scroll, accounts for sticky header)
- Click image → lightbox; **arrow keys** in lightbox = next/prev image in that tweet
- `Esc` — close lightbox

**Filters** (top bar): handle, free-text search, video-only toggle. Pagination is page-numbered, 100/page.

## Deploying

```bash
git clone <wherever you put this>
cd stuff-i-like
uv sync
# make stuff-i-like/cookies.txt
./scrape.sh <handle>
# Optionally start or restart the stuff-i-like service
```

Edit the service file's `User=`, `WorkingDirectory=`, and `ExecStart=` for your machine.

## Caveats

- **gallery-dl is a 3rd party system.** When auth fails: re-export cookies, then `uv lock --upgrade-package gallery-dl && uv sync`. Maybe check https://github.com/mikf/gallery-dl/issues for whether there are outstanding issues.
- **Likes order is lost.** twitter's API doesn't expose like-time. The feed sorts by tweet creation date, so you scroll through your likes in the order the tweets were posted, not the order you liked them.
- **Some old media is gone.** Tweets from years ago sometimes 404 on media URLs (deleted/scrubbed). gallery-dl falls through fallbacks.
- **Retweet rendering is untested.** The code path exists but my archive didn't have any retweets? May need tweaking but I didn't retweet very often.
- **Reply parents aren't fetched.** We have `in_reply_to_screen_name` (`reply_to`) shown as a badge, but we don't fetch the parent tweet content. Would require enabling gallery-dl's `expand: true` (fetches full conversation, bloats archive). Links to the original via `xcancel.com` as a workaround.

## Files

```
stuff-i-like/
├── README.md                  # this
├── pyproject.toml             # uv project (gallery-dl, fastapi, uvicorn)
├── uv.lock
├── gallery-dl.conf            # scrape config (raw JSON, retweets, text-tweets, etc.)
├── cookies.txt                # X auth (NOT committed; .gitignore'd)
├── scrape.sh                  # wrapper around gallery-dl
├── viewer.py                  # FastAPI app
├── static/
│   └── index.html             # SPA
└── downloads/                 # output
    ├── .archive.sqlite3
    └── <handle>/<tweet_id>{,_N.<ext>,.json}
```

## Sample systemd unit

```ini
# /etc/systemd/system/stuff-i-like.service
[Unit]
Description=Twitter likes archive viewer
After=network.target

[Service]
Type=simple
User=<you>
WorkingDirectory=<the stuff-i-like folder>
ExecStart=<your bin/uv> run viewer.py
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Then with it installed:

```bash
sudo systemctl enable --now stuff-i-like
```
