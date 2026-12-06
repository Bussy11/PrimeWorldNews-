"""
PRIMEWORLDNEWS — News publishing website with a private administrator dashboard.

Run locally:
    pip install -r requirements.txt
    # Set PRIMEWORLD_ADMIN_PASSWORD in your environment before starting.
    streamlit run primeworld_news.py

Private administrator entry:
    https://YOUR-APP-URL/?admin=1

Security:
- The public website contains no admin link or dashboard controls.
- Admin login is shown only at the private URL above.
- Set PRIMEWORLD_ADMIN_PASSWORD as an environment variable, or add it to
  Streamlit secrets. Never publish your password in this source file.
- For Streamlit Community Cloud, local SQLite/media files may not be durable
  across restarts/redeployments. Use persistent storage for a production site.
"""

from __future__ import annotations

import os
import re
import uuid
import sqlite3
import hashlib
import hmac
import html
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote

import streamlit as st

# ----------------------------- APP CONFIG -----------------------------

APP_DIR = Path(__file__).resolve().parent
MEDIA_DIR = APP_DIR / "primeworld_media"
DB_PATH = APP_DIR / "primeworld_news.db"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)

APP_NAME = "PrimeWorldNews"
WAT = ZoneInfo("Africa/Lagos")
CATEGORIES = [
    "Breaking News", "Politics", "Nigeria", "World News", "Education",
    "Business", "Economy", "Sports", "Technology", "Entertainment",
    "Health", "Lifestyle", "Opinion"
]
IMAGE_TYPES = ["jpg", "jpeg", "png", "webp"]
VIDEO_TYPES = ["mp4", "mov", "webm"]
MAX_UPLOAD_MB = 200

st.set_page_config(
    page_title="PrimeWorldNews | Latest News",
    page_icon="📰",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ----------------------------- STYLING -------------------------------

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');
    html, body, [class*="css"] { font-family: Inter, sans-serif; }
    .stApp { background: #f4f6f9; color: #172033; }
    .block-container { max-width: 1180px; padding-top: 1rem; }
    .masthead {
        background: #101c35; color: white; padding: 22px 24px;
        border-radius: 12px; margin-bottom: 16px;
        border-bottom: 5px solid #d51f35;
    }
    .brand { font-size: clamp(27px, 5vw, 43px); font-weight: 900;
             letter-spacing: -1.5px; line-height: 1.1; }
    .brand span { color: #ef3348; }
    .tagline { color: #dce3ee; font-size: 12px; letter-spacing: 2px;
               margin-top: 7px; text-transform: uppercase; }
    .ticker { background:#d51f35; color:white; padding:9px 14px;
              border-radius:7px; font-size:13px; font-weight:800;
              margin: 10px 0 20px; }
    .section-title { border-left:5px solid #d51f35; padding-left:11px;
                     font-size:23px; font-weight:900; margin:18px 0 12px; }
    .article-card {
        background:white; border:1px solid #e5e9f0; border-radius:11px;
        padding:15px; margin-bottom:14px;
    }
    .category { color:#d51f35; font-size:11px; font-weight:900;
                text-transform:uppercase; letter-spacing:1px; }
    .headline { font-size:21px; line-height:1.25; font-weight:850;
                color:#14213a; margin:7px 0; }
    .meta { color:#718096; font-size:12px; }
    .article-body { font-size:16px; line-height:1.8; color:#283449; }
    .footer { text-align:center; color:#7b8798; font-size:12px;
              padding:28px 0 12px; border-top:1px solid #e2e7ef; margin-top:35px; }
    div.stButton > button, div.stDownloadButton > button {
        border-radius:8px; font-weight:700;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ----------------------------- DATABASE ------------------------------

def db_connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def initialise_database():
    with db_connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS articles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                summary TEXT,
                body TEXT NOT NULL,
                category TEXT NOT NULL,
                media_path TEXT,
                media_type TEXT,
                media_caption TEXT,
                author TEXT,
                status TEXT NOT NULL DEFAULT 'Draft',
                featured INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def now_wat():
    return datetime.now(WAT)


def display_date(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(WAT).strftime("%d %B %Y • %I:%M %p WAT")
    except Exception:
        return value


def get_articles(status="Published", search_term="", category="All"):
    sql = "SELECT * FROM articles WHERE status = ?"
    params = [status]
    if category != "All":
        sql += " AND category = ?"
        params.append(category)
    if search_term.strip():
        sql += " AND (title LIKE ? OR summary LIKE ? OR body LIKE ?)"
        term = f"%{search_term.strip()}%"
        params.extend([term, term, term])
    sql += " ORDER BY featured DESC, created_at DESC"
    with db_connect() as conn:
        return conn.execute(sql, params).fetchall()


def get_article(article_id):
    with db_connect() as conn:
        return conn.execute(
            "SELECT * FROM articles WHERE id = ?", (article_id,)
        ).fetchone()


def save_article(data, article_id=None):
    timestamp = now_wat().isoformat()
    with db_connect() as conn:
        if article_id is None:
            conn.execute(
                """INSERT INTO articles
                (title, summary, body, category, media_path, media_type,
                 media_caption, author, status, featured, created_at, updated_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    data["title"], data["summary"], data["body"],
                    data["category"], data["media_path"], data["media_type"],
                    data["media_caption"], data["author"], data["status"],
                    data["featured"], timestamp, timestamp
                ),
            )
        else:
            conn.execute(
                """UPDATE articles SET title=?, summary=?, body=?, category=?,
                media_path=?, media_type=?, media_caption=?, author=?, status=?,
                featured=?, updated_at=? WHERE id=?""",
                (
                    data["title"], data["summary"], data["body"],
                    data["category"], data["media_path"], data["media_type"],
                    data["media_caption"], data["author"], data["status"],
                    data["featured"], timestamp, article_id
                ),
            )
        conn.commit()


def delete_article(article_id):
    article = get_article(article_id)
    if article and article["media_path"]:
        old_file = APP_DIR / article["media_path"]
        try:
            if old_file.exists() and MEDIA_DIR in old_file.parents:
                old_file.unlink()
        except OSError:
            pass
    with db_connect() as conn:
        conn.execute("DELETE FROM articles WHERE id=?", (article_id,))
        conn.commit()


initialise_database()

# -------------------------- ADMIN SECURITY ---------------------------

def configured_admin_password():
    password = os.environ.get("PRIMEWORLD_ADMIN_PASSWORD", "")
    try:
        password = password or st.secrets.get("PRIMEWORLD_ADMIN_PASSWORD", "")
    except Exception:
        pass
    return str(password)


def admin_password_is_valid(candidate):
    expected = configured_admin_password()
    if not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def is_admin_url():
    try:
        return st.query_params.get("admin") == "1"
    except Exception:
        return False


def render_admin_login():
    st.markdown('<div class="section-title">Administrator sign in</div>',
                unsafe_allow_html=True)
    st.caption("Private publishing access. This page is not linked from the public website.")
    if not configured_admin_password():
        st.error(
            "Administrator access is disabled because no password is configured. "
            "Set PRIMEWORLD_ADMIN_PASSWORD in your hosting environment or Streamlit secrets."
        )
        st.code(
            '[secrets.toml]\nPRIMEWORLD_ADMIN_PASSWORD = "Use-A-Long-Unique-Password"',
            language="toml",
        )
        return
    with st.form("admin_login_form"):
        password = st.text_input("Administrator password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary", use_container_width=True)
    if submitted:
        if admin_password_is_valid(password):
            st.session_state["pwn_admin_authenticated"] = True
            st.rerun()
        else:
            st.error("Incorrect password.")


# ---------------------------- BRAND HEADER ---------------------------

def render_header():
    st.markdown(
        """
        <div class="masthead">
          <div class="brand">PRIME<span>WORLD</span>NEWS</div>
          <div class="tagline">Independent reporting • Nigeria • Africa • The World</div>
        </div>
        <div class="ticker">● PRIMEWORLD NEWS  &nbsp; | &nbsp; INFORMING YOU. CONNECTING THE WORLD.</div>
        """,
        unsafe_allow_html=True,
    )


def safe_media_path(relative_path):
    if not relative_path:
        return None
    path = (APP_DIR / relative_path).resolve()
    try:
        path.relative_to(MEDIA_DIR.resolve())
    except ValueError:
        return None
    return path if path.is_file() else None


def render_media(article, width="stretch"):
    media_path = safe_media_path(article["media_path"])
    if not media_path:
        return
    media_type = article["media_type"] or ""
    if media_type == "image":
        st.image(str(media_path), caption=article["media_caption"] or None, use_container_width=True)
    elif media_type == "video":
        st.video(str(media_path), subtitles=None)
        if article["media_caption"]:
            st.caption(article["media_caption"])


def share_links(article):
    page_url = ""
    try:
        page_url = st.context.url
    except Exception:
        pass
    text = f'{article["title"]} — PrimeWorldNews'
    wa_url = "https://wa.me/?text=" + quote(text + (" " + page_url if page_url else ""))
    fb_url = "https://www.facebook.com/sharer/sharer.php?u=" + quote(page_url or text)
    x_url = "https://twitter.com/intent/tweet?text=" + quote(text)
    c1, c2, c3 = st.columns(3)
    with c1:
        st.link_button("Share on WhatsApp", wa_url, use_container_width=True)
    with c2:
        st.link_button("Facebook", fb_url, use_container_width=True)
    with c3:
        st.link_button("Share on X", x_url, use_container_width=True)


# ----------------------------- PUBLIC SITE ---------------------------

def render_article_detail(article):
    if st.button("← Back to latest news"):
        st.query_params.clear()
        st.rerun()
    st.markdown(f'<div class="category">{html.escape(article["category"])}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="headline" style="font-size:32px">{html.escape(article["title"])}</div>',
                unsafe_allow_html=True)
    st.markdown(
        f'<div class="meta">By {article["author"] or APP_NAME} &nbsp; • &nbsp; '
        f'{display_date(article["created_at"])}</div>',
        unsafe_allow_html=True,
    )
    if article["summary"]:
        st.markdown(f"**{article['summary']}**")
    render_media(article)
    st.markdown(
        f'<div class="article-body">{html.escape(article["body"]).replace(chr(10), "<br><br>")}</div>',
        unsafe_allow_html=True,
    )
    st.divider()
    share_links(article)


def render_public_site():
    render_header()
    try:
        article_id = st.query_params.get("article")
    except Exception:
        article_id = None

    if article_id:
        try:
            article = get_article(int(article_id))
        except (TypeError, ValueError):
            article = None
        if article and article["status"] == "Published":
            render_article_detail(article)
        else:
            st.warning("This news article could not be found.")
        return

    all_articles = get_articles()
    categories = ["All"] + CATEGORIES
    f1, f2 = st.columns([2, 1])
    with f1:
        search_term = st.text_input("Search news", placeholder="Search headlines and stories...")
    with f2:
        selected_category = st.selectbox("News category", categories)

    articles = get_articles(search_term=search_term, category=selected_category)
    if not articles:
        st.info("No published stories found. Please check again later.")
    else:
        featured = next((a for a in articles if a["featured"]), None)
        if featured and not search_term and selected_category == "All":
            st.markdown('<div class="section-title">TOP STORY</div>', unsafe_allow_html=True)
            with st.container(border=True):
                st.markdown(f'<div class="category">{html.escape(featured["category"])}</div>',
                            unsafe_allow_html=True)
                st.markdown(f'<div class="headline">{html.escape(featured["title"])}</div>',
                            unsafe_allow_html=True)
                st.markdown(
                    f'<div class="meta">By {featured["author"] or APP_NAME} • '
                    f'{display_date(featured["created_at"])}</div>',
                    unsafe_allow_html=True,
                )
                render_media(featured)
                if featured["summary"]:
                    st.write(featured["summary"])
                if st.button("Read full story", key=f"featured_{featured['id']}"):
                    st.query_params["article"] = str(featured["id"])
                    st.rerun()
            st.markdown('<div class="section-title">LATEST NEWS</div>',
                        unsafe_allow_html=True)

        for article in articles:
            if featured and article["id"] == featured["id"] and not search_term and selected_category == "All":
                continue
            with st.container(border=True):
                st.markdown(f'<div class="category">{html.escape(article["category"])}</div>',
                            unsafe_allow_html=True)
                st.markdown(f'<div class="headline">{html.escape(article["title"])}</div>',
                            unsafe_allow_html=True)
                st.markdown(
                    f'<div class="meta">By {article["author"] or APP_NAME} • '
                    f'{display_date(article["created_at"])}</div>',
                    unsafe_allow_html=True,
                )
                render_media(article)
                if article["summary"]:
                    st.write(article["summary"])
                if st.button("Read more", key=f"read_{article['id']}"):
                    st.query_params["article"] = str(article["id"])
                    st.rerun()

    st.markdown(
        '<div class="footer">© ' + str(now_wat().year) +
        ' PrimeWorldNews. All rights reserved. <br>Report responsibly. Verify before sharing.</div>',
        unsafe_allow_html=True,
    )


# --------------------------- ADMIN DASHBOARD -------------------------

def store_uploaded_file(uploaded_file, allowed_types):
    if uploaded_file is None:
        return None, None
    extension = Path(uploaded_file.name).suffix.lower().lstrip(".")
    if extension not in allowed_types:
        raise ValueError("Unsupported file format.")
    if uploaded_file.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(f"File is larger than {MAX_UPLOAD_MB} MB.")
    unique_name = f"{uuid.uuid4().hex}.{extension}"
    destination = MEDIA_DIR / unique_name
    destination.write_bytes(uploaded_file.getbuffer())
    media_type = "image" if extension in IMAGE_TYPES else "video"
    return str(destination.relative_to(APP_DIR)), media_type


def article_editor(existing=None):
    existing = existing or {}
    st.markdown('<div class="section-title">Write or edit a news story</div>',
                unsafe_allow_html=True)
    with st.form("article_editor_form", clear_on_submit=False):
        title = st.text_input("News headline *", value=existing.get("title", ""))
        summary = st.text_area(
            "Short introduction / summary",
            value=existing.get("summary", ""),
            height=90,
            help="A short description shown before readers open the full story.",
        )
        body = st.text_area(
            "Full news article *",
            value=existing.get("body", ""),
            height=300,
            help="Write the full report. Use clear paragraphs and verify facts before publishing.",
        )
        c1, c2 = st.columns(2)
        with c1:
            current_category = existing.get("category", CATEGORIES[0])
            category = st.selectbox(
                "Category",
                CATEGORIES,
                index=CATEGORIES.index(current_category) if current_category in CATEGORIES else 0,
            )
        with c2:
            author = st.text_input("Author / reporter", value=existing.get("author") or APP_NAME)

        st.markdown("**Add a picture or video**")
        uploaded = st.file_uploader(
            "Choose one image or video from your device",
            type=IMAGE_TYPES + VIDEO_TYPES,
            accept_multiple_files=False,
            help=f"Maximum file size: {MAX_UPLOAD_MB} MB.",
        )
        media_caption = st.text_input(
            "Picture/video caption",
            value=existing.get("media_caption") or "",
        )
        if existing.get("media_path"):
            st.caption("An existing media file is attached. Upload a new file to replace it.")
        c3, c4 = st.columns(2)
        with c3:
            status = st.selectbox(
                "Publication status",
                ["Draft", "Published"],
                index=0 if existing.get("status", "Draft") == "Draft" else 1,
            )
        with c4:
            featured = st.checkbox("Mark as top / featured story", value=bool(existing.get("featured", 0)))
        submitted = st.form_submit_button("Save news article", type="primary", use_container_width=True)

    if submitted:
        if not title.strip() or not body.strip():
            st.error("A headline and full article are required.")
            return
        media_path = existing.get("media_path")
        media_type = existing.get("media_type")
        if uploaded is not None:
            try:
                media_path, media_type = store_uploaded_file(uploaded, IMAGE_TYPES + VIDEO_TYPES)
            except (ValueError, OSError) as exc:
                st.error(str(exc))
                return
        data = {
            "title": title.strip(),
            "summary": summary.strip(),
            "body": body.strip(),
            "category": category,
            "media_path": media_path,
            "media_type": media_type,
            "media_caption": media_caption.strip(),
            "author": author.strip() or APP_NAME,
            "status": status,
            "featured": 1 if featured else 0,
        }
        save_article(data, existing.get("id"))
        st.success("Article saved successfully.")
        st.rerun()


def render_admin_dashboard():
    st.markdown('<div class="masthead"><div class="brand">PRIME<span>WORLD</span>NEWS</div>'
                '<div class="tagline">PRIVATE ADMINISTRATOR DASHBOARD</div></div>',
                unsafe_allow_html=True)
    top1, top2 = st.columns([4, 1])
    with top1:
        st.success("Administrator authenticated")
    with top2:
        if st.button("Log out", use_container_width=True):
            st.session_state["pwn_admin_authenticated"] = False
            st.rerun()

    with db_connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        published = conn.execute("SELECT COUNT(*) FROM articles WHERE status='Published'").fetchone()[0]
        drafts = conn.execute("SELECT COUNT(*) FROM articles WHERE status='Draft'").fetchone()[0]
    m1, m2, m3 = st.columns(3)
    m1.metric("Total articles", total)
    m2.metric("Published", published)
    m3.metric("Drafts", drafts)

    tabs = st.tabs(["＋ Write news", "Manage articles", "Website information"])
    with tabs[0]:
        article_editor()
    with tabs[1]:
        rows = []
        with db_connect() as conn:
            rows = conn.execute("SELECT * FROM articles ORDER BY updated_at DESC").fetchall()
        if not rows:
            st.info("You have not created any articles yet.")
        for row in rows:
            with st.expander(f'{row["status"]} — {row["title"]}'):
                st.caption(
                    f'{row["category"]} • Created {display_date(row["created_at"])}'
                )
                if row["media_path"]:
                    render_media(row)
                action1, action2 = st.columns(2)
                with action1:
                    if st.button("Edit this article", key=f"edit_{row['id']}", use_container_width=True):
                        st.session_state["pwn_edit_id"] = row["id"]
                with action2:
                    if st.button("Delete article", key=f"delete_{row['id']}", use_container_width=True):
                        st.session_state["pwn_confirm_delete"] = row["id"]
        if st.session_state.get("pwn_confirm_delete"):
            delete_id = st.session_state["pwn_confirm_delete"]
            st.warning("Are you sure you want to permanently delete this article?")
            yes, no = st.columns(2)
            with yes:
                if st.button("Yes, delete permanently", type="primary"):
                    delete_article(delete_id)
                    st.session_state.pop("pwn_confirm_delete", None)
                    st.rerun()
            with no:
                if st.button("Cancel deletion"):
                    st.session_state.pop("pwn_confirm_delete", None)
                    st.rerun()
        edit_id = st.session_state.get("pwn_edit_id")
        if edit_id:
            st.divider()
            selected = get_article(edit_id)
            if selected:
                st.markdown("### Editing selected article")
                article_editor(dict(selected))
            if st.button("Close editor"):
                st.session_state.pop("pwn_edit_id", None)
                st.rerun()
    with tabs[2]:
        st.write("Public website: the normal app URL without `?admin=1`.")
        st.write("Private administrator URL: append `?admin=1` to your app URL.")
        st.write(f"Media folder: `{MEDIA_DIR}`")
        st.write(f"Database file: `{DB_PATH}`")
        st.warning(
            "For a live hosted news site, configure persistent database and media storage. "
            "Temporary hosting disks can be reset during restarts or redeployments."
        )


# ------------------------------- ROUTER ------------------------------

if is_admin_url():
    if st.session_state.get("pwn_admin_authenticated", False):
        render_admin_dashboard()
    else:
        render_header()
        render_admin_login()
else:
    # Public visitors only ever receive the public news interface.
    render_public_site()
