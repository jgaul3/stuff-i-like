from __future__ import annotations

import html
import json
import re
from email.utils import parsedate_to_datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).parent
DOWNLOADS = ROOT / "downloads"
MEDIA_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".webm", ".mov"}
VIDEO_EXTS = {".mp4", ".webm", ".mov"}

app = FastAPI()


def _media_for(tweet_dir: Path, tweet_id: str) -> list[dict]:
    if not tweet_dir.exists():
        return []
    files = []
    for p in sorted(tweet_dir.iterdir()):
        if p.suffix.lower() not in MEDIA_EXTS:
            continue
        m = re.match(rf"^{re.escape(tweet_id)}_(\d+)\.", p.name)
        if not m:
            continue
        files.append({
            "url": f"/media/{tweet_dir.name}/{p.name}",
            "kind": "video" if p.suffix.lower() in VIDEO_EXTS else "image",
            "num": int(m.group(1)),
        })
    files.sort(key=lambda f: f["num"])
    return files


def _format_date(created_at: str) -> str:
    if not created_at:
        return ""
    try:
        return parsedate_to_datetime(created_at).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return created_at


def _expand_text(legacy: dict, note_tweet: dict | None = None) -> str:
    """Get tweet text with t.co URLs expanded and media URLs stripped."""
    if note_tweet:
        nt_result = note_tweet.get("note_tweet_results", {}).get("result", {})
        text = nt_result.get("text", "")
        entities = nt_result.get("entity_set", {})
    else:
        text = legacy.get("full_text", "")
        entities = legacy.get("entities", {})

    for u in entities.get("urls", []):
        if u.get("url"):
            text = text.replace(u["url"], u.get("expanded_url") or u["url"])

    media_entities = (
        legacy.get("extended_entities", {}).get("media")
        or legacy.get("entities", {}).get("media")
        or []
    )
    for m in media_entities:
        if m.get("url"):
            text = text.replace(m["url"], "")

    return html.unescape(text).strip()


def _author(raw: dict) -> dict:
    user = raw.get("core", {}).get("user_results", {}).get("result", {})
    user_legacy = user.get("legacy", {})
    user_core = user.get("core", {})
    avatar_obj = user.get("avatar", {})
    return {
        "name": user_core.get("screen_name") or user_legacy.get("screen_name", ""),
        "nick": user_core.get("name") or user_legacy.get("name", ""),
        "avatar": avatar_obj.get("image_url") or user_legacy.get("profile_image_url_https", ""),
    }


def _transform(raw: dict, json_path: Path | None = None) -> dict | None:
    legacy = raw.get("legacy")
    rest_id = raw.get("rest_id")
    if not legacy or not rest_id:
        return None

    rest_id = str(rest_id)
    note_tweet = raw.get("note_tweet")
    author = _author(raw)

    quote_result = raw.get("quoted_status_result", {}).get("result") or None
    retweet_result = legacy.get("retweeted_status_result", {}).get("result") or None

    media = _media_for(json_path.parent, rest_id) if json_path else []

    return {
        "id": rest_id,
        "date": _format_date(legacy.get("created_at", "")),
        "content": _expand_text(legacy, note_tweet),
        "author": author,
        "stats": {
            "favorite": legacy.get("favorite_count", 0),
            "retweet": legacy.get("retweet_count", 0),
            "reply": legacy.get("reply_count", 0),
            "quote": legacy.get("quote_count", 0),
            "view": int(raw.get("views", {}).get("count") or 0),
        },
        "lang": legacy.get("lang", ""),
        "url": f"https://xcancel.com/{author['name']}/status/{rest_id}",
        "media": media,
        "is_quote": bool(legacy.get("is_quote_status")),
        "quote_id": str(quote_result["rest_id"]) if quote_result and quote_result.get("rest_id") else None,
        "quoted": _transform(quote_result) if quote_result else None,
        "reply_id": legacy.get("in_reply_to_status_id_str"),
        "reply_to": legacy.get("in_reply_to_screen_name"),
        "retweet_id": str(retweet_result["rest_id"]) if retweet_result and retweet_result.get("rest_id") else None,
        "retweeted": _transform(retweet_result) if retweet_result else None,
    }


def build_index() -> list[dict]:
    if not DOWNLOADS.exists():
        return []

    shaped: dict[str, dict] = {}
    for json_path in DOWNLOADS.glob("*/*.json"):
        try:
            raw = json.loads(json_path.read_text())
        except (json.JSONDecodeError, OSError):
            continue
        s = _transform(raw, json_path)
        if not s:
            continue
        shaped[s["id"]] = s

    quoted_elsewhere = {s["quote_id"] for s in shaped.values() if s["quote_id"]}

    tweets = []
    for s in shaped.values():
        # Cross-link quoted tweet from archive (richer than the embedded version, has media URLs)
        if s["quote_id"] and s["quote_id"] in shaped:
            archived = shaped[s["quote_id"]]
            # Prefer archived version since it has local media
            s["quoted"] = archived
        if s["id"] in quoted_elsewhere:
            continue
        tweets.append(s)

    tweets.sort(key=lambda t: t["date"], reverse=True)
    return tweets


def get_index(refresh: bool = False) -> list[dict]:
    if getattr(app.state, "index", None) is None or refresh:
        app.state.index = build_index()
    return app.state.index


@app.get("/api/tweets")
def list_tweets(
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    author: str | None = None,
    has_video: bool | None = None,
    q: str | None = None,
):
    tweets = get_index()
    if author:
        a = author.lower()
        tweets = [t for t in tweets if t["author"]["name"].lower() == a]
    if has_video is True:
        tweets = [t for t in tweets if any(m["kind"] == "video" for m in t["media"])]
    if q:
        needle = q.lower()
        tweets = [t for t in tweets if needle in t["content"].lower()]

    total = len(tweets)
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    start = (page - 1) * page_size
    return JSONResponse({
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": page_size,
        "tweets": tweets[start : start + page_size],
    })


@app.post("/api/refresh")
def refresh():
    return {"total": len(get_index(refresh=True))}


@app.get("/", response_class=HTMLResponse)
def index():
    html_path = ROOT / "static" / "index.html"
    if not html_path.exists():
        raise HTTPException(500, f"missing {html_path}")
    return HTMLResponse(html_path.read_text())


if DOWNLOADS.exists():
    app.mount("/media", StaticFiles(directory=str(DOWNLOADS)), name="media")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
