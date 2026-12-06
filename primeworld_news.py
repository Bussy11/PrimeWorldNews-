from __future__ import annotations

import hmac
import html
import io
import json
import base64
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import mktime
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

import feedparser
import requests
import streamlit as st
import streamlit.components.v1 as components
from PIL import Image, ImageDraw, ImageFont

# ================================================================
# PRIMEWORLDNEWS - PUBLIC NEWSROOM + PRIVATE ADMIN DASHBOARD
# Public: https://YOUR-APP.streamlit.app
# Admin:  https://YOUR-APP.streamlit.app/?admin=1
# Secrets: PRIMEWORLD_ADMIN_PASSWORD (required), PRIMEWORLD_APP_URL (optional, for sharing)
# Keep primeworld_logo.png in the same folder as this file.
# ================================================================

APP_DIR = Path(__file__).resolve().parent
MEDIA_DIR = APP_DIR / "primeworld_media"
DB_PATH = APP_DIR / "primeworld_news.db"
LOGO_PATH = APP_DIR / "primeworld_logo.png"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

APP_NAME = "PrimeWorldNews"
WAT = ZoneInfo("Africa/Lagos")
MAX_UPLOAD_MB = 15
PAGE_SIZE = 8
CACHE_SECONDS = 300
EPOCH = datetime.min.replace(tzinfo=timezone.utc)

CATEGORIES = [
    "Breaking News", "Politics", "Nigeria", "World News", "Africa",
    "Education", "Business", "Economy", "Sports", "Technology",
    "Entertainment", "Health", "Lifestyle", "Opinion",
]

# Outside headlines. Names are never shown to readers; links go to the original report.
NEWS_FEEDS = {
    "feed-1": "https://www.premiumtimesng.com/feed",
    "feed-2": "https://dailypost.ng/feed",
    "feed-3": "https://guardian.ng/feed/",
}

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
VIDEO_EXTENSIONS = {"mp4", "mov", "webm"}

st.set_page_config(
    page_title=f"{APP_NAME} | Nigeria, Africa & The World",
    page_icon="📰",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');
html, body, [class*="css"] { font-family: Inter, sans-serif; }
.stApp { background: #f3f5f8; color: #182338; }
.block-container { max-width: 1180px; padding-top: 1rem; padding-bottom: 2rem; }
.pwn-masthead { background: #101c35; color: white; padding: 20px 22px; border-radius: 12px; border-bottom: 5px solid #df243d; margin-bottom: 12px; }
.pwn-brand { font-size: clamp(28px, 5vw, 44px); font-weight: 900; letter-spacing: -1.5px; }
.pwn-brand span { color: #ef3348; }
.pwn-tagline { color: #dce3ee; font-size: 11px; letter-spacing: 2px; margin-top: 6px; }
.pwn-ticker { background: #d51f35; color: white; padding: 10px 14px; border-radius: 6px; font-weight: 800; font-size: 12px; margin: 12px 0 20px; }
.pwn-section { border-left: 5px solid #d51f35; padding-left: 11px; font-size: 22px; font-weight: 900; margin: 22px 0 14px; }
.pwn-category { color: #d51f35; font-size: 11px; font-weight: 900; text-transform: uppercase; letter-spacing: 1px; }
.pwn-badge { display: inline-block; background: #d51f35; color: #fff; font-size: 10px; font-weight: 800; padding: 2px 8px; border-radius: 4px; margin-right: 8px; }
.pwn-headline { font-size: 20px; line-height: 1.3; font-weight: 800; color: #14213a; margin: 7px 0; }
.pwn-body p { font-size: 17px; line-height: 1.75; margin: 0 0 18px; }
.pwn-footer { text-align: center; color: #7b8798; font-size: 12px; padding: 28px 0 12px; border-top: 1px solid #e2e7ef; margin-top: 35px; }
div.stButton > button, div.stDownloadButton > button { border-radius: 8px; font-weight: 700; }
@media(max-width:600px) { .pwn-masthead { padding: 16px; } .pwn-headline { font-size: 18px; } }
</style>
""", unsafe_allow_html=True)

# ------------------------------ HELPERS ----------------------------
def now_local() -> datetime:
    return datetime.now(WAT)


def format_date(value: str | None) -> str:
    if not value:
        return "Date unavailable"
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(WAT).strftime("%d %B %Y • %I:%M %p WAT")
    except ValueError:
        return str(value)


def safe_http_url(value: str | None) -> str | None:
    if not value:
        return None
    value = str(value).strip()
    try:
        parsed = urlparse(value)
    except ValueError:
        return None
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else None


def normalise_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def render_header():
    if LOGO_PATH.is_file():
        st.image(str(LOGO_PATH), use_container_width=True)
    else:
        st.markdown("""
        <div class="pwn-masthead">
          <div class="pwn-brand">PRIME<span>WORLD</span>NEWS</div>
          <div class="pwn-tagline">NIGERIA • AFRICA • THE WORLD</div>
        </div>
        """, unsafe_allow_html=True)
    st.markdown(
        '<div class="pwn-ticker">● PRIMEWORLDNEWS &nbsp;|&nbsp; INFORMING YOU. CONNECTING THE WORLD.</div>',
        unsafe_allow_html=True,
    )


def render_footer():
    st.markdown(
        f'<div class="pwn-footer">© {now_local().year} {APP_NAME}. All rights reserved.'
        '<br>Report responsibly. Verify before sharing.</div>',
        unsafe_allow_html=True,
    )


def section(title: str):
    st.markdown(f'<div class="pwn-section">{html.escape(title)}</div>', unsafe_allow_html=True)

# ------------------------------ RSS HEADLINES ----------------------
def _entry_date(entry) -> datetime:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return datetime.fromtimestamp(mktime(parsed), tz=timezone.utc)
            except (OverflowError, ValueError, OSError):
                pass
    for key in ("published", "updated", "created"):
        raw = entry.get(key)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except (TypeError, ValueError):
                pass
    return EPOCH


def _entry_image(entry) -> str | None:
    for field in ("media_content", "media_thumbnail"):
        for item in entry.get(field, []) or []:
            url = safe_http_url(item.get("url"))
            if url:
                return url
    for item in entry.get("links", []) or []:
        if item.get("rel") == "enclosure" and str(item.get("type", "")).startswith("image/"):
            url = safe_http_url(item.get("href"))
            if url:
                return url
    fragments = [entry.get("summary", "")]
    fragments += [c.get("value", "") for c in entry.get("content", []) or []]
    for fragment in fragments:
        match = re.search(r'<img[^>]+src=["\']([^"\']+)', fragment or "", flags=re.I)
        if match:
            url = safe_http_url(html.unescape(match.group(1)))
            if url:
                return url
    return None


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def fetch_live_news():
    items, status = [], {}
    headers = {"User-Agent": f"{APP_NAME}/1.0 (RSS reader)"}
    for name, feed_url in NEWS_FEEDS.items():
        try:
            response = requests.get(feed_url, headers=headers, timeout=12)
            response.raise_for_status()
            parsed = feedparser.parse(response.content)
            if parsed.bozo and not parsed.entries:
                status[name] = "Feed could not be read"
                continue
            count = 0
            for entry in parsed.entries[:20]:
                title = str(entry.get("title", "")).strip()
                link = safe_http_url(entry.get("link"))
                if not title or not link:
                    continue
                published = _entry_date(entry)
                items.append({
                    "title": html.unescape(title),
                    "link": link,
                    "published": published.isoformat() if published != EPOCH else "",
                    "sort_date": published.timestamp() if published != EPOCH else 0,
                    "image": _entry_image(entry),
                })
                count += 1
            status[name] = f"{count} headlines loaded" if count else "No headlines returned"
        except requests.RequestException:
            status[name] = "Temporarily unavailable"
        except Exception:
            status[name] = "Could not process this feed"

    # Remove duplicates by link AND by headline, then newest first.
    seen_links, seen_titles, unique = set(), set(), []
    for item in sorted(items, key=lambda i: i["sort_date"], reverse=True):
        key = normalise_title(item["title"])
        if item["link"] in seen_links or key in seen_titles:
            continue
        seen_links.add(item["link"])
        seen_titles.add(key)
        unique.append(item)
    return unique[:60], status


def render_live_news():
    section("MORE NEWS HEADLINES")
    left, right = st.columns([4, 1])
    with left:
        st.caption("More headlines from around Nigeria. Select a headline to read the full report.")
    with right:
        if st.button("↻ Refresh news", use_container_width=True, key="pwn_refresh"):
            fetch_live_news.clear()
            st.rerun()

    with st.spinner("Fetching the latest headlines..."):
        items, _ = fetch_live_news()

    if not items:
        st.warning("Headlines are not available right now. Please refresh shortly.")
        return

    search = st.text_input("Search headlines", placeholder="Search politics, education, economy...", key="live_news_search")
    needle = search.strip().lower()
    filtered = [i for i in items if needle in i["title"].lower()] if needle else items
    if not filtered:
        st.info("No headlines match that search.")
        return

    for item in filtered[:30]:
        with st.container(border=True):
            if item["image"]:
                col_img, col_text = st.columns([1, 2])
                with col_img:
                    st.image(item["image"], use_container_width=True)
                container = col_text
            else:
                container = st.container()
            with container:
                st.markdown(f'<div class="pwn-headline">{html.escape(item["title"])}</div>', unsafe_allow_html=True)
                if item["published"]:
                    st.caption(format_date(item["published"]))
                st.link_button("Read full report →", item["link"])

# ------------------------------ DATABASE ----------------------------
def db_connect():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def initialise_database():
    conn = db_connect()
    try:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            summary TEXT DEFAULT '',
            body TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Nigeria',
            media_path TEXT,
            media_type TEXT,
            media_caption TEXT,
            author TEXT DEFAULT 'PrimeWorldNews Desk',
            status TEXT NOT NULL DEFAULT 'Draft',
            featured INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """)
        conn.commit()
    finally:
        conn.close()


def query_all(sql, params=()):
    conn = db_connect()
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def query_one(sql, params=()):
    rows = query_all(sql, params)
    return rows[0] if rows else None


def get_article(article_id: int):
    return query_one("SELECT * FROM articles WHERE id=?", (article_id,))


def _published_filter(search_term: str, category: str):
    sql, params = " WHERE status='Published'", []
    if category != "All":
        sql += " AND category=?"
        params.append(category)
    if search_term.strip():
        term = f"%{search_term.strip()}%"
        sql += " AND (title LIKE ? OR summary LIKE ? OR body LIKE ?)"
        params += [term, term, term]
    return sql, params


def get_published_articles(search_term="", category="All", limit=PAGE_SIZE, offset=0):
    where, params = _published_filter(search_term, category)
    # Newest published story is always first.
    sql = "SELECT * FROM articles" + where + " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
    return query_all(sql, params + [limit, offset])


def count_published(search_term="", category="All"):
    where, params = _published_filter(search_term, category)
    return query_one("SELECT COUNT(*) FROM articles" + where, params)[0]


def save_article(data, article_id=None):
    timestamp = now_local().isoformat()
    conn = db_connect()
    try:
        if data["featured"]:
            conn.execute("UPDATE articles SET featured=0")
        if article_id is None:
            cursor = conn.execute(
                """INSERT INTO articles (title,summary,body,category,media_path,media_type,media_caption,
                   author,status,featured,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (data["title"], data["summary"], data["body"], data["category"], data["media_path"],
                 data["media_type"], data["media_caption"], data["author"], data["status"],
                 data["featured"], timestamp, timestamp),
            )
            saved_id = cursor.lastrowid
        else:
            conn.execute(
                """UPDATE articles SET title=?,summary=?,body=?,category=?,media_path=?,media_type=?,
                   media_caption=?,author=?,status=?,featured=?,updated_at=? WHERE id=?""",
                (data["title"], data["summary"], data["body"], data["category"], data["media_path"],
                 data["media_type"], data["media_caption"], data["author"], data["status"],
                 data["featured"], timestamp, article_id),
            )
            saved_id = article_id
        conn.commit()
        return saved_id
    finally:
        conn.close()


def safe_local_media(relative_path):
    if not relative_path:
        return None
    try:
        candidate = Path(relative_path)
        if candidate.is_absolute():
            return None
        resolved = (APP_DIR / candidate).resolve()
        resolved.relative_to(MEDIA_DIR.resolve())
        return resolved if resolved.is_file() else None
    except (ValueError, OSError, RuntimeError):
        return None


def remove_file(path):
    if path:
        try:
            path.unlink()
        except OSError:
            pass


def render_local_media(article):
    path = safe_local_media(article["media_path"])
    if not path:
        return
    caption = article["media_caption"] or None
    if article["media_type"] == "image":
        st.image(str(path), caption=caption, use_container_width=True)
    elif article["media_type"] == "video":
        st.video(str(path))
        if caption:
            st.caption(caption)


def save_upload(uploaded):
    if uploaded is None:
        return None, None
    extension = Path(uploaded.name).suffix.lower().lstrip(".")
    if extension not in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS:
        raise ValueError("Choose JPG, JPEG, PNG, WEBP, MP4, MOV or WEBM.")
    if uploaded.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"Maximum upload size is {MAX_UPLOAD_MB} MB.")
    destination = MEDIA_DIR / f"{uuid.uuid4().hex}.{extension}"
    destination.write_bytes(uploaded.getbuffer())
    media_type = "image" if extension in IMAGE_EXTENSIONS else "video"
    return str(destination.relative_to(APP_DIR)), media_type


def delete_article(article_id):
    article = get_article(article_id)
    old_path = safe_local_media(article["media_path"]) if article else None
    conn = db_connect()
    try:
        conn.execute("DELETE FROM articles WHERE id=?", (article_id,))
        conn.commit()
    finally:
        conn.close()
    remove_file(old_path)

# ------------------------------ ADMIN AUTH --------------------------
def configured_password() -> str:
    value = os.environ.get("PRIMEWORLD_ADMIN_PASSWORD", "")
    if not value:
        try:
            value = st.secrets.get("PRIMEWORLD_ADMIN_PASSWORD", "")
        except Exception:
            value = ""
    return str(value)


def admin_url_requested() -> bool:
    try:
        return st.query_params.get("admin") == "1"
    except Exception:
        return False


def render_admin_login():
    section("PRIVATE ADMINISTRATOR LOGIN")
    st.caption("This private publishing area is not linked from the public homepage.")
    password_set = configured_password()
    if not password_set:
        st.error("Admin login is disabled until you set PRIMEWORLD_ADMIN_PASSWORD in Streamlit Cloud → Manage app → Settings → Secrets.")
        st.code('PRIMEWORLD_ADMIN_PASSWORD = "Choose-A-Long-Unique-Password"', language="toml")
        return
    with st.form("pwn_login_form"):
        password = st.text_input("Administrator password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
    if submitted:
        if hmac.compare_digest(password.encode("utf-8"), password_set.encode("utf-8")):
            st.session_state["pwn_admin_authenticated"] = True
            st.rerun()
        st.error("Incorrect password. Please try again.")

# ------------------------------ ADMIN EDITOR ------------------------
def article_editor(existing=None):
    existing = dict(existing) if existing is not None else {}
    article_id = existing.get("id")
    suffix = article_id or "new"
    section("WRITE OR EDIT YOUR NEWS")

    flash = st.session_state.pop("pwn_flash", None)
    if flash and suffix == "new":
        st.success(flash)

    with st.form(f"pwn_editor_{suffix}", clear_on_submit=False):
        title = st.text_input("News headline *", value=existing.get("title", ""), key=f"t_{suffix}")
        summary = st.text_area("Short introduction / summary", value=existing.get("summary", ""), height=90, key=f"s_{suffix}")
        body = st.text_area("Full news report *", value=existing.get("body", ""), height=300, key=f"b_{suffix}")
        c1, c2 = st.columns(2)
        with c1:
            current = existing.get("category", "Nigeria")
            category = st.selectbox("Category", CATEGORIES, index=CATEGORIES.index(current) if current in CATEGORIES else 2, key=f"c_{suffix}")
        with c2:
            author = st.text_input("Author / reporter", value=existing.get("author") or f"{APP_NAME} Desk", key=f"a_{suffix}")
        st.markdown("**Upload a picture or video**")
        uploaded = st.file_uploader("Choose media from your phone or computer", type=sorted(IMAGE_EXTENSIONS | VIDEO_EXTENSIONS), key=f"u_{suffix}")
        media_caption = st.text_input("Picture/video caption", value=existing.get("media_caption") or "", key=f"m_{suffix}")
        if existing.get("media_path"):
            st.caption("This article already has media. Upload a new file to replace it.")
        c3, c4 = st.columns(2)
        with c3:
            status = st.selectbox("Publication status", ["Draft", "Published"], index=1 if existing.get("status") == "Published" else 0, key=f"p_{suffix}")
        with c4:
            featured = st.checkbox("Mark as top story badge", value=bool(existing.get("featured", 0)), key=f"f_{suffix}")
        submitted = st.form_submit_button("Save article", type="primary", use_container_width=True)

    if not submitted:
        return
    if not title.strip() or not body.strip():
        st.error("A headline and full report are required.")
        return

    media_path, media_type = existing.get("media_path"), existing.get("media_type")
    new_upload = False
    try:
        if uploaded is not None:
            media_path, media_type = save_upload(uploaded)
            new_upload = True
        data = {
            "title": title.strip(), "summary": summary.strip(), "body": body.strip(),
            "category": category, "media_path": media_path, "media_type": media_type,
            "media_caption": media_caption.strip(),
            "author": author.strip() or f"{APP_NAME} Desk",
            "status": status, "featured": 1 if featured else 0,
        }
        saved_id = save_article(data, article_id)
    except Exception as exc:
        if new_upload:
            remove_file(safe_local_media(media_path))
        st.error(f"Could not save the article: {exc if isinstance(exc, ValueError) else type(exc).__name__}.")
        return

    if new_upload and existing.get("media_path") and existing["media_path"] != media_path:
        remove_file(safe_local_media(existing["media_path"]))
    st.session_state.pop("pwn_edit_id", None)
    st.session_state["pwn_flash"] = f"Article #{saved_id} saved successfully."
    st.rerun()


def render_admin_dashboard():
    st.markdown(
        '<div class="pwn-masthead"><div class="pwn-brand">PRIME<span>WORLD</span>NEWS</div>'
        '<div class="pwn-tagline">PRIVATE ADMINISTRATOR NEWSROOM</div></div>',
        unsafe_allow_html=True,
    )
    a, b = st.columns([4, 1])
    with a:
        st.success("You are signed in as the administrator.")
    with b:
        if st.button("Log out", use_container_width=True):
            st.session_state["pwn_admin_authenticated"] = False
            st.session_state.pop("pwn_edit_id", None)
            st.rerun()

    total = query_one("SELECT COUNT(*) FROM articles")[0]
    published = query_one("SELECT COUNT(*) FROM articles WHERE status='Published'")[0]
    drafts = query_one("SELECT COUNT(*) FROM articles WHERE status='Draft'")[0]
    m1, m2, m3 = st.columns(3)
    m1.metric("All articles", total)
    m2.metric("Published", published)
    m3.metric("Drafts", drafts)

    tab_write, tab_manage, tab_settings = st.tabs(["＋ Write news", "Manage articles", "Website information"])

    with tab_write:
        article_editor()

    with tab_manage:
        search = st.text_input("Search your articles", key="pwn_admin_search")
        if search.strip():
            term = f"%{search.strip()}%"
            rows = query_all("SELECT * FROM articles WHERE title LIKE ? OR body LIKE ? ORDER BY created_at DESC, id DESC", (term, term))
        else:
            rows = query_all("SELECT * FROM articles ORDER BY created_at DESC, id DESC")
        if not rows:
            st.info("You have not written any articles yet.")
        for row in rows:
            with st.expander(f'{row["status"]} — {row["title"]}'):
                st.caption(f'{row["category"]} • Updated {format_date(row["updated_at"])}')
                render_local_media(row)
                x, y = st.columns(2)
                with x:
                    if st.button("Edit", key=f'pwn_edit_{row["id"]}', use_container_width=True):
                        st.session_state["pwn_edit_id"] = row["id"]
                        st.rerun()
                with y:
                    if st.button("Delete", key=f'pwn_delete_{row["id"]}', use_container_width=True):
                        st.session_state["pwn_delete_confirm"] = row["id"]
                        st.rerun()

        delete_id = st.session_state.get("pwn_delete_confirm")
        if delete_id:
            st.warning("Permanently delete this article and its uploaded media?")
            yes, no = st.columns(2)
            with yes:
                if st.button("Yes, delete permanently", type="primary", key="pwn_del_yes"):
                    delete_article(delete_id)
                    st.session_state.pop("pwn_delete_confirm", None)
                    st.rerun()
            with no:
                if st.button("Cancel deletion", key="pwn_del_no"):
                    st.session_state.pop("pwn_delete_confirm", None)
                    st.rerun()

        edit_id = st.session_state.get("pwn_edit_id")
        if edit_id:
            selected = get_article(edit_id)
            if selected:
                st.divider()
                st.markdown("### Editing selected article")
                article_editor(selected)
            else:
                st.session_state.pop("pwn_edit_id", None)

    with tab_settings:
        st.write("Public website: open your normal Streamlit app URL without `?admin=1`.")
        st.write("Private administrator URL: add `?admin=1` to your app URL.")
        st.write(f"Logo file expected: `{LOGO_PATH.name}`")
        st.write(f"Media folder: `{MEDIA_DIR.name}/`  •  Database: `{DB_PATH.name}`")
        _, feed_status = fetch_live_news()
        st.markdown("**Headline feed status (admin only)**")
        for name, state in feed_status.items():
            st.write(f"{name}: {state}")
        st.warning("Streamlit Community Cloud files can be lost on restart or redeploy. Use persistent database and media storage for production.")

# ------------------------------ PUBLIC SITE -------------------------
def render_my_articles():
    section("LATEST FROM PRIMEWORLDNEWS")
    f1, f2 = st.columns([2, 1])
    with f1:
        search = st.text_input("Search PrimeWorldNews reports", placeholder="Search our stories...", key="pwn_public_search")
    with f2:
        category = st.selectbox("Category", ["All"] + CATEGORIES, key="pwn_public_category")

    filter_signature = (search.strip(), category)
    if st.session_state.get("pwn_filter_sig") != filter_signature:
        st.session_state["pwn_filter_sig"] = filter_signature
        st.session_state["pwn_public_page"] = 1

    total = count_published(search, category)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, st.session_state.get("pwn_public_page", 1)), pages)
    articles = get_published_articles(search, category, PAGE_SIZE, (page - 1) * PAGE_SIZE)

    if not articles:
        st.info("Our published stories will appear here.")

    for position, article in enumerate(articles):
        with st.container(border=True):
            badge = ""
            if page == 1 and position == 0 and not search.strip() and category == "All":
                badge = '<span class="pwn-badge">LATEST</span>'
            elif article["featured"]:
                badge = '<span class="pwn-badge">TOP STORY</span>'
            st.markdown(f'{badge}<span class="pwn-category">{html.escape(article["category"])}</span>', unsafe_allow_html=True)
            st.markdown(f'<div class="pwn-headline">{html.escape(article["title"])}</div>', unsafe_allow_html=True)
            st.caption(f'By {article["author"] or APP_NAME} • {format_date(article["created_at"])}')
            render_local_media(article)
            if article["summary"]:
                st.write(article["summary"])
            if st.button("Read full story →", key=f'pwn_read_{article["id"]}'):
                st.session_state["pwn_open_article"] = article["id"]
                st.query_params["story"] = str(article["id"])
                st.rerun()

    if pages > 1:
        prev, middle, nxt = st.columns([1, 2, 1])
        with prev:
            if st.button("← Previous", disabled=page <= 1, use_container_width=True, key="pwn_prev"):
                st.session_state["pwn_public_page"] = page - 1
                st.rerun()
        with middle:
            st.markdown(f"<div style='text-align:center;padding:8px'>Page {page} of {pages}</div>", unsafe_allow_html=True)
        with nxt:
            if st.button("Next →", disabled=page >= pages, use_container_width=True, key="pwn_next"):
                st.session_state["pwn_public_page"] = page + 1
                st.rerun()


def app_base_url() -> str:
    value = os.environ.get("PRIMEWORLD_APP_URL", "")
    if not value:
        try:
            value = st.secrets.get("PRIMEWORLD_APP_URL", "")
        except Exception:
            value = ""
    value = str(value).strip().rstrip("/")
    if value and "your-app" not in value and safe_http_url(value):
        return value
    # No (valid) URL in Secrets: use the address this site is running on.
    try:
        host = st.context.headers.get("Host", "")
    except Exception:
        host = ""
    if host and not host.startswith(("localhost", "127.", "0.0.0.0")):
        return f"https://{host}"
    return ""


# ------------------------------ SHARE CARD --------------------------
FONT_CANDIDATES = [
    APP_DIR / "primeworld_font_bold.ttf",  # optional: add your own bold font here
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"),
]


def load_bold_font(size: int):
    for candidate in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(str(candidate), size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def wrap_text(draw, text: str, font, max_width: int) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


@st.cache_data(show_spinner=False, max_entries=100)
def share_card_bytes(article_id: int, updated_at: str, title: str, image_file: str | None) -> bytes:
    """1200x630 share picture: story photo + site name + bold headline."""
    width, height = 1200, 630
    card = Image.new("RGB", (width, height), (16, 28, 53))
    if image_file:
        try:
            photo = Image.open(image_file).convert("RGB")
            scale = max(width / photo.width, height / photo.height)
            photo = photo.resize((int(photo.width * scale) + 1, int(photo.height * scale) + 1), Image.LANCZOS)
            left, top = (photo.width - width) // 2, (photo.height - height) // 2
            card.paste(photo.crop((left, top, left + width, top + height)))
        except Exception:
            pass

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    start = height // 4
    for y in range(start, height):
        alpha = int(240 * ((y - start) / (height - start)) ** 1.1)
        odraw.line([(0, y), (width, y)], fill=(8, 14, 30, alpha))
    card = Image.alpha_composite(card.convert("RGBA"), overlay)
    draw = ImageDraw.Draw(card)

    brand_font = load_bold_font(34)
    brand = APP_NAME.upper()
    brand_w = int(draw.textlength(brand, font=brand_font))
    draw.rectangle([0, 0, brand_w + 64, 72], fill=(213, 31, 53))
    draw.text((32, 16), brand, font=brand_font, fill="white")

    margin, max_w = 55, width - 110
    for size in range(66, 33, -4):
        font = load_bold_font(size)
        lines = wrap_text(draw, title, font, max_w)
        if len(lines) <= 4:
            break
    line_h = int(size * 1.25)
    y = height - 50 - line_h * len(lines)
    draw.rectangle([margin, y - 18, margin + 110, y - 11], fill=(239, 51, 72))
    for line in lines:
        draw.text((margin, y), line, font=font, fill="white")
        y += line_h

    out = io.BytesIO()
    card.convert("RGB").save(out, format="JPEG", quality=88)
    return out.getvalue()


def share_button_html(card: bytes, headline: str, link: str) -> str:
    text = f"*{headline}*\n{APP_NAME}" + (f"\n{link}" if link else "")
    payload = json.dumps({
        "b64": base64.b64encode(card).decode("ascii"),
        "text": text,
        "title": f"{headline} | {APP_NAME}",
    }).replace("</", "<\\/")
    return """
<button id="s" style="width:100%;padding:12px;border:0;border-radius:8px;background:#d51f35;color:#fff;font-weight:700;font-size:15px;cursor:pointer">
Share picture + headline</button>
<div id="m" style="font:13px sans-serif;color:#556;margin-top:6px"></div>
<script>
const d = __PAYLOAD__;
document.getElementById('s').onclick = async () => {
  const m = document.getElementById('m');
  try {
    const bin = atob(d.b64), arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    const file = new File([arr], 'primeworldnews.jpg', {type: 'image/jpeg'});
    if (navigator.canShare && navigator.canShare({files: [file]})) {
      await navigator.share({files: [file], text: d.text, title: d.title});
    } else {
      m.textContent = 'Picture sharing is not supported here. Use Download picture below.';
    }
  } catch (e) {
    if (e.name !== 'AbortError') m.textContent = 'Could not open sharing. Use Download picture below.';
  }
};
</script>
""".replace("__PAYLOAD__", payload)


def render_share_section(article):
    base = app_base_url().rstrip("/")
    link = f"{base}/?story={article['id']}" if base else ""
    headline = article["title"]

    image_file = None
    if article["media_type"] == "image":
        found = safe_local_media(article["media_path"])
        image_file = str(found) if found else None
    card = share_card_bytes(article["id"], article["updated_at"], headline, image_file)

    st.divider()
    st.markdown("**Share this report**")
    st.caption("To send the picture with the headline, tap the red button and choose WhatsApp or any app. "
               "The buttons at the bottom send text and a link only.")
    st.image(card, caption="Picture that will be shared", use_container_width=True)
    components.html(share_button_html(card, headline, link), height=90)
    st.download_button("⬇ Download picture", card, file_name=f"primeworldnews-{article['id']}.jpg",
                       mime="image/jpeg", use_container_width=True, key=f"pwn_dl_{article['id']}")

    wa_text = f"*{headline}*\n{APP_NAME}" + (f"\n{link}" if link else "")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.link_button("WhatsApp (text + link)", "https://wa.me/?text=" + quote(wa_text), use_container_width=True)
    with c2:
        if link:
            st.link_button("Facebook link", "https://www.facebook.com/sharer/sharer.php?u=" + quote(link)
                           + "&quote=" + quote(f"{headline} | {APP_NAME}"), use_container_width=True)
    with c3:
        st.link_button("X (text + link)", "https://twitter.com/intent/tweet?text=" + quote(f"{headline} | {APP_NAME}")
                       + ("&url=" + quote(link) if link else ""), use_container_width=True)
    if not link:
        st.caption("Add PRIMEWORLD_APP_URL to your Secrets so shared posts include a link to this story.")


def render_public_article_detail(article_id):
    article = get_article(article_id)
    if not article or article["status"] != "Published":
        st.warning("This article is unavailable.")
        if st.button("← Back to homepage", key="pwn_back_missing"):
            st.session_state.pop("pwn_open_article", None)
            st.rerun()
        return
    if st.button("← Back to homepage", key="pwn_back"):
        st.session_state.pop("pwn_open_article", None)
        st.query_params.pop("story", None)
        st.rerun()
    st.markdown(f'<div class="pwn-category">{html.escape(article["category"])}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="pwn-headline" style="font-size:30px">{html.escape(article["title"])}</div>', unsafe_allow_html=True)
    st.caption(f'By {article["author"] or APP_NAME} • {format_date(article["created_at"])}')
    if article["summary"]:
        st.markdown(f'**{html.escape(article["summary"])}**')
    render_local_media(article)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\n", article["body"] or "") if p.strip()]
    body_html = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs)
    st.markdown(f'<div class="pwn-body">{body_html}</div>', unsafe_allow_html=True)

    render_share_section(article)


def render_public_site():
    render_header()
    story = st.query_params.get("story")
    if story and str(story).isdigit() and "pwn_open_article" not in st.session_state:
        st.session_state["pwn_open_article"] = int(story)
    article_id = st.session_state.get("pwn_open_article")
    if article_id:
        render_public_article_detail(article_id)
    else:
        render_my_articles()      # Our own stories first, newest on top
        st.divider()
        render_live_news()        # Other headlines follow
    render_footer()

# ------------------------------ ROUTER ------------------------------
try:
    initialise_database()
    if admin_url_requested():
        if st.session_state.get("pwn_admin_authenticated", False):
            render_admin_dashboard()
        else:
            render_header()
            render_admin_login()
            render_footer()
    else:
        render_public_site()
except Exception as exc:
    st.error(f"{APP_NAME} encountered an unexpected application error.")
    st.caption("Open Manage app → Logs on Streamlit Cloud for the technical details.")
    print(f"{APP_NAME} error: {type(exc).__name__}: {exc}")
