from __future__ import annotations

import os
import re
import uuid
import hmac
import html
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlparse

import feedparser
import requests
import streamlit as st

# ================================================================
# PRIMEWOLDNEWS — PUBLIC NEWSROOM + PRIVATE ADMIN DASHBOARD
# ================================================================
# Public:  https://YOUR-APP.streamlit.app
# Admin:   https://YOUR-APP.streamlit.app/?admin=1
# Set PRIMEWORLD_ADMIN_PASSWORD in Streamlit Cloud Secrets or env.
# Keep primeworld_logo.png in the same folder as this Python file.
# ================================================================

APP_DIR = Path(__file__).resolve().parent
MEDIA_DIR = APP_DIR / "primeworld_media"
DB_PATH = APP_DIR / "primeworld_news.db"
LOGO_PATH = APP_DIR / "primeworld_logo.png"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

APP_NAME = "PrimeWoldNews"
WAT_NAME = "Africa/Lagos"
MAX_UPLOAD_MB = 15
PAGE_SIZE = 8
CACHE_SECONDS = 300

CATEGORIES = [
    "Breaking News", "Politics", "Nigeria", "World News", "Africa",
    "Education", "Business", "Economy", "Sports", "Technology",
    "Entertainment", "Health", "Lifestyle", "Opinion"
]

# These are publisher RSS feeds. Stories remain the property of their publishers.
NEWS_FEEDS = {
    "The Punch": "https://rss.punchng.com/v1/category/latest_news",
    "Premium Times": "https://www.premiumtimesng.com/feed",
    "Daily Post": "https://dailypost.ng/feed",
    "The Guardian Nigeria": "https://guardian.ng/feed/",
}

IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
VIDEO_EXTENSIONS = {"mp4", "mov", "webm"}

st.set_page_config(
    page_title="PrimeWoldNews | Nigeria, Africa & The World",
    page_icon="📰",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ------------------------------ STYLE ------------------------------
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
.pwn-headline { font-size: 20px; line-height: 1.3; font-weight: 850; color: #14213a; margin: 7px 0; }
.pwn-meta { color: #788497; font-size: 12px; margin-bottom: 10px; }
.pwn-footer { text-align: center; color: #7b8798; font-size: 12px; padding: 28px 0 12px; border-top: 1px solid #e2e7ef; margin-top: 35px; }
div.stButton > button, div.stDownloadButton > button { border-radius: 8px; font-weight: 700; }
@media(max-width:600px) { .pwn-masthead { padding: 16px; } .pwn-headline { font-size: 18px; } }
</style>
""", unsafe_allow_html=True)

# ------------------------------ HELPERS ----------------------------
def now_local() -> datetime:
    # Display Nigerian local time. ZoneInfo is part of Python's standard library.
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo(WAT_NAME))


def format_date(value: str | None) -> str:
    if not value:
        return "Date unavailable"
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo(WAT_NAME)).strftime("%d %B %Y • %I:%M %p WAT")
    except Exception:
        return str(value)


def safe_http_url(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = urlparse(value.strip())
        if parsed.scheme in {"http", "https"} and parsed.netloc:
            return value.strip()
    except Exception:
        pass
    return None


def render_header():
    if LOGO_PATH.is_file():
        st.image(str(LOGO_PATH), use_container_width=True)
    else:
        st.markdown("""
        <div class="pwn-masthead">
          <div class="pwn-brand">PRIME<span>WOLD</span>NEWS</div>
          <div class="pwn-tagline">NIGERIA • AFRICA • THE WORLD</div>
        </div>
        """, unsafe_allow_html=True)
    st.markdown('<div class="pwn-ticker">● PRIMEWOLDNEWS &nbsp; | &nbsp; INFORMING YOU. CONNECTING THE WORLD.</div>', unsafe_allow_html=True)


def render_footer():
    st.markdown(
        f'<div class="pwn-footer">© {now_local().year} PrimeWoldNews. All rights reserved.'
        '<br>Report responsibly. Verify before sharing.</div>',
        unsafe_allow_html=True,
    )


def section(title: str):
    st.markdown(f'<div class="pwn-section">{html.escape(title)}</div>', unsafe_allow_html=True)

# ------------------------------ RSS NEWS ----------------------------
def _entry_date(entry) -> datetime:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                from time import mktime
                return datetime.fromtimestamp(mktime(parsed), tz=timezone.utc)
            except Exception:
                pass
    for key in ("published", "updated", "created"):
        raw = entry.get(key)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                pass
    return datetime.min.replace(tzinfo=timezone.utc)


def _entry_image(entry) -> str | None:
    # RSS image fields vary by publisher. Accept only normal HTTP(S) URLs.
    for item in entry.get("media_content", []) or []:
        url = safe_http_url(item.get("url"))
        if url:
            return url
    for item in entry.get("media_thumbnail", []) or []:
        url = safe_http_url(item.get("url"))
        if url:
            return url
    for item in entry.get("links", []) or []:
        if item.get("rel") == "enclosure" and str(item.get("type", "")).startswith("image/"):
            url = safe_http_url(item.get("href"))
            if url:
                return url
    # Some feeds put the image in an HTML description/content field.
    fragments = []
    if entry.get("summary"):
        fragments.append(entry.get("summary", ""))
    for content_item in entry.get("content", []) or []:
        fragments.append(content_item.get("value", ""))
    for fragment in fragments:
        match = re.search(r'<img[^>]+src=["\']([^"\']+)', fragment, flags=re.I)
        if match:
            url = safe_http_url(html.unescape(match.group(1)))
            if url:
                return url
    return None


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def fetch_live_news():
    all_items = []
    source_status = {}
    headers = {"User-Agent": "PrimeWoldNews/1.0 (RSS reader)"}

    for source, feed_url in NEWS_FEEDS.items():
        try:
            response = requests.get(feed_url, headers=headers, timeout=12)
            response.raise_for_status()
            parsed = feedparser.parse(response.content)
            if parsed.bozo and not parsed.entries:
                source_status[source] = "Feed could not be read"
                continue
            count = 0
            for entry in parsed.entries[:20]:
                title = str(entry.get("title", "")).strip()
                link = safe_http_url(entry.get("link"))
                if not title or not link:
                    continue
                published = _entry_date(entry)
                all_items.append({
                    "title": title,
                    "link": link,
                    "source": source,
                    "published": published.isoformat() if published != datetime.min.replace(tzinfo=timezone.utc) else "",
                    "sort_date": published.timestamp() if published.year > 1 else 0,
                    "image": _entry_image(entry),
                })
                count += 1
            source_status[source] = f"{count} headlines loaded" if count else "No headlines returned"
        except requests.RequestException:
            source_status[source] = "Temporarily unavailable"
        except Exception:
            source_status[source] = "Could not process this feed"

    # Remove duplicate URLs and sort newest-first.
    unique = {}
    for item in all_items:
        unique.setdefault(item["link"], item)
    result = sorted(unique.values(), key=lambda item: item["sort_date"], reverse=True)
    return result[:60], source_status


def render_live_news():
    section("LATEST NEWS IN NIGERIA")
    top_left, top_right = st.columns([4, 1])
    with top_left:
        st.caption("Headlines collected from Nigerian publishers. Select a headline to read the original report.")
    with top_right:
        if st.button("↻ Refresh news", use_container_width=True):
            fetch_live_news.clear()
            st.rerun()

    with st.spinner("Fetching the latest headlines..."):
        items, statuses = fetch_live_news()

    if not items:
        st.warning("The news feeds did not return headlines right now. Please refresh shortly.")
    else:
        search = st.text_input("Search live headlines", placeholder="Search politics, education, economy...", key="live_news_search")
        filtered = [item for item in items if search.lower() in item["title"].lower()] if search.strip() else items
        if not filtered:
            st.info("No live headlines match that search.")
        for index, item in enumerate(filtered[:30]):
            with st.container(border=True):
                if item["image"]:
                    left, right = st.columns([1, 2])
                    with left:
                        try:
                            st.image(item["image"], use_container_width=True)
                        except Exception:
                            st.caption("Image unavailable")
                    with right:
                        st.markdown(f'<div class="pwn-headline">{html.escape(item["title"])}</div>', unsafe_allow_html=True)
                        st.caption(f'{item["source"]} • {format_date(item["published"])}')
                        st.link_button("Read original report →", item["link"], use_container_width=False)
                else:
                    st.markdown(f'<div class="pwn-headline">{html.escape(item["title"])}</div>', unsafe_allow_html=True)
                    st.caption(f'{item["source"]} • {format_date(item["published"])}')
                    st.link_button("Read original report →", item["link"])

    with st.expander("News feed connection status"):
        for source, status in statuses.items():
            st.write(f"**{source}:** {status}")
        st.caption("Feeds refresh automatically after five minutes. Availability depends on each publisher's RSS service and your hosting provider.")

# ------------------------------ DATABASE ----------------------------
def db_connect():
    conn = sqlite3.connect(DB_PATH, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def initialise_database():
    with db_connect() as conn:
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
            author TEXT DEFAULT 'PrimeWoldNews Desk',
            status TEXT NOT NULL DEFAULT 'Draft',
            featured INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """)
        conn.commit()


def get_article(article_id: int):
    with db_connect() as conn:
        return conn.execute("SELECT * FROM articles WHERE id=?", (article_id,)).fetchone()


def get_published_articles(search_term="", category="All", limit=100, offset=0):
    sql = "SELECT * FROM articles WHERE status='Published'"
    params = []
    if category != "All":
        sql += " AND category=?"
        params.append(category)
    if search_term.strip():
        term = f"%{search_term.strip()}%"
        sql += " AND (title LIKE ? OR summary LIKE ? OR body LIKE ?)"
        params.extend([term, term, term])
    sql += " ORDER BY featured DESC, created_at DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])
    with db_connect() as conn:
        return conn.execute(sql, params).fetchall()


def count_published(search_term="", category="All"):
    sql = "SELECT COUNT(*) FROM articles WHERE status='Published'"
    params = []
    if category != "All":
        sql += " AND category=?"
        params.append(category)
    if search_term.strip():
        term = f"%{search_term.strip()}%"
        sql += " AND (title LIKE ? OR summary LIKE ? OR body LIKE ?)"
        params.extend([term, term, term])
    with db_connect() as conn:
        return conn.execute(sql, params).fetchone()[0]


def save_article(data, article_id=None):
    timestamp = now_local().isoformat()
    with db_connect() as conn:
        if data["featured"]:
            conn.execute("UPDATE articles SET featured=0")
        if article_id is None:
            cursor = conn.execute("""
                INSERT INTO articles (title,summary,body,category,media_path,media_type,media_caption,author,status,featured,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (data["title"], data["summary"], data["body"], data["category"], data["media_path"], data["media_type"], data["media_caption"], data["author"], data["status"], data["featured"], timestamp, timestamp))
            saved_id = cursor.lastrowid
        else:
            conn.execute("""
                UPDATE articles SET title=?,summary=?,body=?,category=?,media_path=?,media_type=?,media_caption=?,author=?,status=?,featured=?,updated_at=? WHERE id=?
            """, (data["title"], data["summary"], data["body"], data["category"], data["media_path"], data["media_type"], data["media_caption"], data["author"], data["status"], data["featured"], timestamp, article_id))
            saved_id = article_id
        conn.commit()
    return saved_id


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
    filename = f"{uuid.uuid4().hex}.{extension}"
    destination = MEDIA_DIR / filename
    destination.write_bytes(uploaded.getbuffer())
    return str(destination.relative_to(APP_DIR)), ("image" if extension in IMAGE_EXTENSIONS else "video")


def delete_article(article_id):
    article = get_article(article_id)
    old_path = safe_local_media(article["media_path"]) if article else None
    with db_connect() as conn:
        conn.execute("DELETE FROM articles WHERE id=?", (article_id,))
        conn.commit()
    if old_path:
        try:
            old_path.unlink()
        except OSError:
            pass

# ------------------------------ ADMIN AUTH --------------------------
def configured_password():
    value = os.environ.get("PRIMEWORLD_ADMIN_PASSWORD", "")
    try:
        value = value or st.secrets.get("PRIMEWORLD_ADMIN_PASSWORD", "")
    except Exception:
        pass
    return str(value)


def admin_url_requested():
    try:
        return st.query_params.get("admin") == "1"
    except Exception:
        return False


def render_admin_login():
    section("PRIVATE ADMINISTRATOR LOGIN")
    st.caption("This private publishing area is not linked from the public homepage.")
    if not configured_password():
        st.error("Admin login is disabled until you configure PRIMEWORLD_ADMIN_PASSWORD in Streamlit Cloud → Manage app → Settings → Secrets.")
        st.code('PRIMEWORLD_ADMIN_PASSWORD = "Choose-A-Long-Unique-Password"', language="toml")
        return
    with st.form("pwn_login_form"):
        password = st.text_input("Administrator password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
    if submitted:
        if hmac.compare_digest(password.encode("utf-8"), configured_password().encode("utf-8")):
            st.session_state["pwn_admin_authenticated"] = True
            st.rerun()
        else:
            st.error("Incorrect password. Please try again.")

# ------------------------------ ADMIN EDITOR ------------------------
def article_editor(existing=None):
    existing = dict(existing) if existing is not None else {}
    article_id = existing.get("id")
    section("WRITE OR EDIT YOUR NEWS")
    with st.form(f"pwn_editor_{article_id or 'new'}", clear_on_submit=False):
        title = st.text_input("News headline *", value=existing.get("title", ""))
        summary = st.text_area("Short introduction / summary", value=existing.get("summary", ""), height=90)
        body = st.text_area("Full news report *", value=existing.get("body", ""), height=300)
        c1, c2 = st.columns(2)
        with c1:
            current_category = existing.get("category", "Nigeria")
            category = st.selectbox("Category", CATEGORIES, index=CATEGORIES.index(current_category) if current_category in CATEGORIES else 2)
        with c2:
            author = st.text_input("Author / reporter", value=existing.get("author") or "PrimeWoldNews Desk")
        st.markdown("**Upload a picture or video**")
        uploaded = st.file_uploader("Choose media from your phone or computer", type=sorted(IMAGE_EXTENSIONS | VIDEO_EXTENSIONS), accept_multiple_files=False)
        media_caption = st.text_input("Picture/video caption", value=existing.get("media_caption") or "")
        if existing.get("media_path"):
            st.caption("This article already has media. Upload a new file to replace it.")
        c3, c4 = st.columns(2)
        with c3:
            current_status = existing.get("status", "Draft")
            status = st.selectbox("Publication status", ["Draft", "Published"], index=1 if current_status == "Published" else 0)
        with c4:
            featured = st.checkbox("Make this the top / featured story", value=bool(existing.get("featured", 0)))
        submitted = st.form_submit_button("Save article", type="primary", use_container_width=True)

    if submitted:
        if not title.strip() or not body.strip():
            st.error("A headline and full report are required.")
            return
        media_path = existing.get("media_path")
        media_type = existing.get("media_type")
        new_upload = False
        try:
            if uploaded is not None:
                media_path, media_type = save_upload(uploaded)
                new_upload = True
            data = {
                "title": title.strip(), "summary": summary.strip(), "body": body.strip(),
                "category": category, "media_path": media_path, "media_type": media_type,
                "media_caption": media_caption.strip(), "author": author.strip() or "PrimeWoldNews Desk",
                "status": status, "featured": 1 if featured else 0,
            }
            saved_id = save_article(data, article_id)
            if new_upload and existing.get("media_path") and existing.get("media_path") != media_path:
                old_file = safe_local_media(existing.get("media_path"))
                if old_file:
                    try: old_file.unlink()
                    except OSError: pass
            st.session_state.pop("pwn_edit_id", None)
            st.success(f"Article #{saved_id} saved successfully.")
            st.rerun()
        except Exception as exc:
            if new_upload:
                uploaded_path = safe_local_media(media_path)
                if uploaded_path:
                    try: uploaded_path.unlink()
                    except OSError: pass
            st.error(f"Could not save the article: {type(exc).__name__}. Check the app logs if the problem continues.")


def render_admin_dashboard():
    st.markdown('<div class="pwn-masthead"><div class="pwn-brand">PRIME<span>WOLD</span>NEWS</div><div class="pwn-tagline">PRIVATE ADMINISTRATOR NEWSROOM</div></div>', unsafe_allow_html=True)
    a, b = st.columns([4, 1])
    with a: st.success("You are signed in as the administrator.")
    with b:
        if st.button("Log out", use_container_width=True):
            st.session_state["pwn_admin_authenticated"] = False
            st.session_state.pop("pwn_edit_id", None)
            st.rerun()

    with db_connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        published = conn.execute("SELECT COUNT(*) FROM articles WHERE status='Published'").fetchone()[0]
        drafts = conn.execute("SELECT COUNT(*) FROM articles WHERE status='Draft'").fetchone()[0]
    m1, m2, m3 = st.columns(3)
    m1.metric("All articles", total)
    m2.metric("Published", published)
    m3.metric("Drafts", drafts)

    tab_write, tab_manage, tab_settings = st.tabs(["＋ Write news", "Manage articles", "Website information"])
    with tab_write:
        article_editor()
    with tab_manage:
        search = st.text_input("Search your articles", key="pwn_admin_search")
        with db_connect() as conn:
            if search.strip():
                term = f"%{search.strip()}%"
                rows = conn.execute("SELECT * FROM articles WHERE title LIKE ? OR body LIKE ? ORDER BY updated_at DESC", (term, term)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM articles ORDER BY updated_at DESC").fetchall()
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
                with y:
                    if st.button("Delete", key=f'pwn_delete_{row["id"]}', use_container_width=True):
                        st.session_state["pwn_delete_confirm"] = row["id"]
        delete_id = st.session_state.get("pwn_delete_confirm")
        if delete_id:
            st.warning("Permanently delete this article and its uploaded media?")
            yes, no = st.columns(2)
            with yes:
                if st.button("Yes, delete permanently", type="primary"):
                    delete_article(delete_id)
                    st.session_state.pop("pwn_delete_confirm", None)
                    st.success("Article deleted.")
                    st.rerun()
            with no:
                if st.button("Cancel deletion"):
                    st.session_state.pop("pwn_delete_confirm", None)
                    st.rerun()
        edit_id = st.session_state.get("pwn_edit_id")
        if edit_id:
            selected = get_article(edit_id)
            if selected:
                st.divider()
                st.markdown("### Editing selected article")
                article_editor(dict(selected))
            else:
                st.session_state.pop("pwn_edit_id", None)
    with tab_settings:
        st.write("Public website: open your normal Streamlit app URL without `?admin=1`.")
        st.write("Private administrator URL: append `?admin=1` to your app URL.")
        st.write(f"Logo file expected: `{LOGO_PATH.name}`")
        st.write(f"Media folder: `{MEDIA_DIR.name}/`")
        st.write(f"Database file: `{DB_PATH.name}`")
        st.warning("Streamlit Community Cloud local files may be lost during restarts or redeployments. Use persistent database and media storage for a production news organisation.")

# ------------------------------ PUBLIC SITE -------------------------
def render_my_articles():
    section("LATEST FROM PRIMEWOLDNEWS")
    f1, f2 = st.columns([2, 1])
    with f1:
        search = st.text_input("Search PrimeWoldNews reports", placeholder="Search your published stories...")
    with f2:
        category = st.selectbox("Your news category", ["All"] + CATEGORIES)
    total = count_published(search, category)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page_key = "pwn_public_page"
    page = min(max(1, st.session_state.get(page_key, 1)), pages)
    articles = get_published_articles(search, category, PAGE_SIZE, (page - 1) * PAGE_SIZE)
    if not articles:
        st.info("Your original published stories will appear here.")
    for article in articles:
        with st.container(border=True):
            st.markdown(f'<div class="pwn-category">{html.escape(article["category"])}</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="pwn-headline">{html.escape(article["title"])}</div>', unsafe_allow_html=True)
            st.caption(f'By {html.escape(article["author"] or APP_NAME)} • {format_date(article["created_at"])}')
            render_local_media(article)
            if article["summary"]:
                st.write(article["summary"])
            if st.button("Read full story →", key=f'pwn_read_{article["id"]}'):
                st.session_state["pwn_open_article"] = article["id"]
                st.rerun()
    if pages > 1:
        prev, middle, nxt = st.columns([1, 2, 1])
        with prev:
            if st.button("← Previous", disabled=page <= 1, use_container_width=True):
                st.session_state[page_key] = page - 1
                st.rerun()
        with middle:
            st.markdown(f"<div style='text-align:center;padding:8px'>Page {page} of {pages}</div>", unsafe_allow_html=True)
        with nxt:
            if st.button("Next →", disabled=page >= pages, use_container_width=True):
                st.session_state[page_key] = page + 1
                st.rerun()


def render_public_article_detail(article_id):
    article = get_article(article_id)
    if not article or article["status"] != "Published":
        st.warning("This article is unavailable.")
        return
    if st.button("← Back to homepage"):
        st.session_state.pop("pwn_open_article", None)
        st.rerun()
    st.markdown(f'<div class="pwn-category">{html.escape(article["category"])}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="pwn-headline" style="font-size:30px">{html.escape(article["title"])}</div>', unsafe_allow_html=True)
    st.caption(f'By {html.escape(article["author"] or APP_NAME)} • {format_date(article["created_at"])}')
    if article["summary"]:
        st.markdown(f'**{html.escape(article["summary"])}**')
    render_local_media(article)
    body = html.escape(article["body"] or "").replace("\n", "<br><br>")
    st.markdown(f'<div class="article-body">{body}</div>', unsafe_allow_html=True)
    st.divider()
    st.markdown("**Share this report**")
    current_url = ""
    try: current_url = st.context.url
    except Exception: pass
    share_text = f'{article["title"]} — PrimeWoldNews'
    c1, c2, c3 = st.columns(3)
    with c1: st.link_button("WhatsApp", "https://wa.me/?text=" + quote(share_text + (" " + current_url if current_url else "")), use_container_width=True)
    with c2: st.link_button("Facebook", "https://www.facebook.com/sharer/sharer.php?u=" + quote(current_url or share_text), use_container_width=True)
    with c3: st.link_button("Share on X", "https://twitter.com/intent/tweet?text=" + quote(share_text), use_container_width=True)


def render_public_site():
    render_header()
    article_id = st.session_state.get("pwn_open_article")
    if article_id:
        render_public_article_detail(article_id)
    else:
        render_live_news()
        st.divider()
        render_my_articles()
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
    st.error("PrimeWoldNews encountered an unexpected application error.")
    st.caption("Open Manage app → Logs on Streamlit Cloud for the technical details.")
    print(f"PrimeWoldNews error: {type(exc).__name__}: {exc}")
