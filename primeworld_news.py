from __future__ import annotations
import os
import re
import uuid
import sqlite3
import hmac
import html
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote

import streamlit as st

# ============================================================
# PRIMEWORLDNEWS
# Professional news publishing and administration platform
# ============================================================

APP_DIR = Path(__file__).resolve().parent
MEDIA_DIR = APP_DIR / "primeworld_media"
DB_PATH = APP_DIR / "primeworld_news.db"

MEDIA_DIR.mkdir(parents=True, exist_ok=True)

APP_NAME = "PrimeWorldNews"
WAT = ZoneInfo("Africa/Lagos")

IMAGE_TYPES = ["jpg", "jpeg", "png", "webp"]
VIDEO_TYPES = ["mp4", "mov", "webm"]
MAX_UPLOAD_MB = 200
PAGE_SIZE = 8

CATEGORIES = [
    "Breaking News", "Politics", "Nigeria", "World News",
    "Africa", "Education", "Business", "Economy", "Sports",
    "Technology", "Entertainment", "Health", "Lifestyle",
    "Opinion"
]

st.set_page_config(
    page_title="PrimeWorldNews | Latest News",
    page_icon="📰",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# ============================================================
# DESIGN AND STYLING
# ============================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap');

html, body, [class*="css"] {
    font-family: Inter, sans-serif;
}

.stApp {
    background: #f3f5f8;
    color: #182338;
}

.block-container {
    max-width: 1150px;
    padding-top: 1.3rem;
    padding-bottom: 2rem;
}

.masthead {
    background: #101c35;
    color: white;
    padding: 25px;
    border-radius: 12px;
    border-bottom: 5px solid #e32942;
    margin-bottom: 15px;
}

.brand {
    font-size: clamp(27px, 5vw, 43px);
    font-weight: 900;
    letter-spacing: -1.5px;
}

.brand span {
    color: #ef3348;
}

.tagline {
    color: #dce3ee;
    font-size: 11px;
    letter-spacing: 2px;
    margin-top: 8px;
}

.ticker {
    background: #d51f35;
    color: white;
    padding: 11px 14px;
    border-radius: 6px;
    font-weight: 800;
    font-size: 12px;
    margin-bottom: 22px;
}

.section-title {
    border-left: 5px solid #d51f35;
    padding-left: 12px;
    font-size: 22px;
    font-weight: 900;
    margin: 22px 0 15px;
}

.headline {
    font-size: 22px;
    line-height: 1.3;
    font-weight: 850;
    color: #14213a;
    margin: 8px 0;
}

.category {
    color: #d51f35;
    font-size: 11px;
    font-weight: 900;
    text-transform: uppercase;
    letter-spacing: 1px;
}

.meta {
    color: #788497;
    font-size: 12px;
    margin-bottom: 12px;
}

.article-body {
    font-size: 16px;
    line-height: 1.9;
    color: #283449;
    overflow-wrap: anywhere;
}

.footer {
    text-align: center;
    color: #7b8798;
    font-size: 12px;
    padding: 30px 0;
    border-top: 1px solid #e2e7ef;
    margin-top: 40px;
}

div.stButton > button,
div.stDownloadButton > button {
    border-radius: 8px;
    font-weight: 700;
}

div[data-testid="stMetric"] {
    background: white;
    padding: 15px;
    border-radius: 10px;
    border: 1px solid #e5e9f0;
}

@media(max-width:600px) {
    .masthead { padding: 19px; }
    .headline { font-size: 19px; }
    .section-title { font-size: 20px; }
}
</style>
""", unsafe_allow_html=True)


# ============================================================
# DATABASE CONNECTION
# ============================================================

def db_connect():
    conn = sqlite3.connect(
        DB_PATH,
        timeout=30,
        check_same_thread=False
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def initialise_database():

    with db_connect() as conn:

        conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT '',
            summary TEXT DEFAULT '',
            body TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT 'Nigeria',
            media_path TEXT,
            media_type TEXT,
            media_caption TEXT,
            author TEXT,
            status TEXT NOT NULL DEFAULT 'Draft',
            featured INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT ''
        )
        """)

        # Check existing database columns.
        existing_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(articles)"
            ).fetchall()
        }

        # Automatically update older databases.
        missing_columns = {
            "title": "TEXT NOT NULL DEFAULT ''",
            "summary": "TEXT DEFAULT ''",
            "body": "TEXT NOT NULL DEFAULT ''",
            "category": "TEXT NOT NULL DEFAULT 'Nigeria'",
            "media_path": "TEXT",
            "media_type": "TEXT",
            "media_caption": "TEXT",
            "author": "TEXT",
            "status": "TEXT NOT NULL DEFAULT 'Draft'",
            "featured": "INTEGER NOT NULL DEFAULT 0",
            "created_at": "TEXT NOT NULL DEFAULT ''",
            "updated_at": "TEXT NOT NULL DEFAULT ''"
        }

        for column, definition in missing_columns.items():
            if column not in existing_columns:
                conn.execute(
                    f"ALTER TABLE articles ADD COLUMN {column} {definition}"
                )

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_articles_status
            ON articles(status)
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_articles_date
            ON articles(created_at)
        """)

        conn.commit()


def now_wat():
    return datetime.now(WAT)


def display_date(value):
    try:
        dt = datetime.fromisoformat(value)

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=WAT)

        return dt.astimezone(WAT).strftime(
            "%d %B %Y • %I:%M %p WAT"
        )
    except (ValueError, TypeError):
        return "Date unavailable"


# ============================================================
# ARTICLE DATABASE FUNCTIONS
# ============================================================

def get_articles(
    status="Published",
    search_term="",
    category="All",
    page=1,
    page_size=None
):

    sql = "SELECT * FROM articles WHERE status = ?"
    params = [status]

    if category != "All":
        sql += " AND category = ?"
        params.append(category)

    if search_term.strip():
        term = f"%{search_term.strip()}%"
        sql += """
            AND (
                title LIKE ?
                OR summary LIKE ?
                OR body LIKE ?
            )
        """
        params.extend([term, term, term])

    sql += " ORDER BY featured DESC, created_at DESC"

    if page_size:
        sql += " LIMIT ? OFFSET ?"
        params.extend([
            page_size,
            max(0, page - 1) * page_size
        ])

    with db_connect() as conn:
        return conn.execute(sql, params).fetchall()


def count_articles(
    status="Published",
    search_term="",
    category="All"
):

    sql = "SELECT COUNT(*) FROM articles WHERE status = ?"
    params = [status]

    if category != "All":
        sql += " AND category = ?"
        params.append(category)

    if search_term.strip():
        term = f"%{search_term.strip()}%"
        sql += """
            AND (
                title LIKE ?
                OR summary LIKE ?
                OR body LIKE ?
            )
        """
        params.extend([term, term, term])

    with db_connect() as conn:
        return conn.execute(sql, params).fetchone()[0]


def get_article(article_id):

    with db_connect() as conn:
        return conn.execute(
            "SELECT * FROM articles WHERE id = ?",
            (article_id,)
        ).fetchone()


def save_article(data, article_id=None):

    timestamp = now_wat().isoformat()

    with db_connect() as conn:

        if data["featured"]:
            conn.execute(
                "UPDATE articles SET featured = 0"
            )

        if article_id is None:

            cursor = conn.execute("""
                INSERT INTO articles (
                    title, summary, body, category,
                    media_path, media_type, media_caption,
                    author, status, featured,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                data["title"],
                data["summary"],
                data["body"],
                data["category"],
                data["media_path"],
                data["media_type"],
                data["media_caption"],
                data["author"],
                data["status"],
                data["featured"],
                timestamp,
                timestamp
            ))

            saved_id = cursor.lastrowid

        else:

            conn.execute("""
                UPDATE articles SET
                    title = ?,
                    summary = ?,
                    body = ?,
                    category = ?,
                    media_path = ?,
                    media_type = ?,
                    media_caption = ?,
                    author = ?,
                    status = ?,
                    featured = ?,
                    updated_at = ?
                WHERE id = ?
            """, (
                data["title"],
                data["summary"],
                data["body"],
                data["category"],
                data["media_path"],
                data["media_type"],
                data["media_caption"],
                data["author"],
                data["status"],
                data["featured"],
                timestamp,
                article_id
            ))

            saved_id = article_id

        conn.commit()

    return saved_id


# ============================================================
# MEDIA MANAGEMENT
# ============================================================

def safe_media_path(relative_path):

    if not relative_path:
        return None

    try:

        path = Path(relative_path)

        # Reject absolute paths.
        if path.is_absolute():
            return None

        resolved_path = (APP_DIR / path).resolve()
        resolved_media = MEDIA_DIR.resolve()

        # Only allow files inside the media directory.
        resolved_path.relative_to(resolved_media)

        if resolved_path.is_file():
            return resolved_path

    except (
        ValueError,
        TypeError,
        OSError,
        RuntimeError
    ):
        return None

    return None


def render_media(article, width="stretch"):

    try:

        media_path = safe_media_path(article["media_path"])

        if media_path is None:
            return

        media_type = article["media_type"] or ""
        caption = article["media_caption"] or ""

        if media_type == "image":

            st.image(
                str(media_path),
                caption=caption or None,
                use_container_width=True
            )

        elif media_type == "video":

            st.video(str(media_path))

            if caption:
                st.caption(caption)

    except (
        KeyError,
        IndexError,
        TypeError,
        OSError
    ):

        st.caption("Media currently unavailable.")


def store_uploaded_file(uploaded_file):

    if uploaded_file is None:
        return None, None

    extension = (
        Path(uploaded_file.name)
        .suffix.lower()
        .lstrip(".")
    )

    if extension not in IMAGE_TYPES + VIDEO_TYPES:
        raise ValueError("Unsupported image or video format.")

    if uploaded_file.size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError(
            f"File exceeds the {MAX_UPLOAD_MB} MB limit."
        )

    unique_name = f"{uuid.uuid4().hex}.{extension}"
    destination = MEDIA_DIR / unique_name

    destination.write_bytes(uploaded_file.getbuffer())

    media_type = (
        "image" if extension in IMAGE_TYPES else "video"
    )

    return (
        str(destination.relative_to(APP_DIR)),
        media_type
    )


def delete_article(article_id):

    article = get_article(article_id)

    if article and article["media_path"]:

        old_file = safe_media_path(article["media_path"])

        if old_file:
            try:
                old_file.unlink()
            except OSError:
                pass

    with db_connect() as conn:

        conn.execute(
            "DELETE FROM articles WHERE id = ?",
            (article_id,)
        )

        conn.commit()


# ============================================================
# ADMINISTRATOR SECURITY
# ============================================================

def configured_admin_password():

    password = os.environ.get(
        "PRIMEWORLD_ADMIN_PASSWORD",
        ""
    )

    try:
        password = password or st.secrets.get(
            "PRIMEWORLD_ADMIN_PASSWORD",
            ""
        )
    except Exception:
        pass

    return str(password)


def admin_password_is_valid(candidate):

    expected = configured_admin_password()

    if not expected:
        return False

    return hmac.compare_digest(
        candidate.encode("utf-8"),
        expected.encode("utf-8")
    )


def is_admin_url():

    try:
        return st.query_params.get("admin") == "1"
    except Exception:
        return False


def render_admin_login():

    st.markdown(
        '<div class="section-title">Administrator Login</div>',
        unsafe_allow_html=True
    )

    st.caption(
        "Private publishing access. "
        "Administrator credentials are required."
    )

    if not configured_admin_password():

        st.error(
            "Administrator access is disabled. "
            "Configure PRIMEWORLD_ADMIN_PASSWORD first."
        )

        st.code(
            'PRIMEWORLD_ADMIN_PASSWORD = "Your-Strong-Password"',
            language="toml"
        )

        return

    with st.form("admin_login_form"):

        password = st.text_input(
            "Administrator password",
            type="password"
        )

        submitted = st.form_submit_button(
            "Sign in",
            type="primary",
            use_container_width=True
        )

    if submitted:

        if admin_password_is_valid(password):

            st.session_state["pwn_admin_authenticated"] = True
            st.rerun()

        else:
            st.error("Incorrect administrator password.")


# ============================================================
# BRAND HEADER
# ============================================================

def render_header():

    st.markdown("""
    <div class="masthead">
        <div class="brand">
            PRIME<span>WORLD</span>NEWS
        </div>
        <div class="tagline">
            INDEPENDENT REPORTING • NIGERIA • AFRICA • THE WORLD
        </div>
    </div>

    <div class="ticker">
        ● PRIMEWORLD NEWS |
        INFORMING YOU. CONNECTING THE WORLD.
    </div>
    """, unsafe_allow_html=True)


# ============================================================
# SOCIAL MEDIA SHARING
# ============================================================

def share_links(article):

    page_url = ""

    try:
        page_url = st.context.url
    except Exception:
        pass

    title = f'{article["title"]} — PrimeWorldNews'

    wa_url = (
        "https://wa.me/?text="
        + quote(title + (" " + page_url if page_url else ""))
    )

    fb_url = (
        "https://www.facebook.com/sharer/sharer.php?u="
        + quote(page_url or title)
    )

    x_url = (
        "https://twitter.com/intent/tweet?text="
        + quote(title)
        + ("&url=" + quote(page_url) if page_url else "")
    )

    c1, c2, c3 = st.columns(3)

    with c1:
        st.link_button(
            "WhatsApp",
            wa_url,
            use_container_width=True
        )

    with c2:
        st.link_button(
            "Facebook",
            fb_url,
            use_container_width=True
        )

    with c3:
        st.link_button(
            "Share on X",
            x_url,
            use_container_width=True
        )


# ============================================================
# ARTICLE DETAIL PAGE
# ============================================================

def render_article_detail(article):

    if st.button("← Back to latest news"):

        st.query_params.clear()
        st.rerun()

    category = html.escape(article["category"] or "")
    title = html.escape(article["title"] or "")
    author = html.escape(article["author"] or APP_NAME)

    st.markdown(
        f'<div class="category">{category}</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        f'<div class="headline" style="font-size:32px">{title}</div>',
        unsafe_allow_html=True
    )

    st.markdown(
        f'<div class="meta">By {author} • '
        f'{display_date(article["created_at"])}</div>',
        unsafe_allow_html=True
    )

    if article["summary"]:
        st.markdown(f'**{article["summary"]}**')

    render_media(article)

    body = html.escape(article["body"] or "")
    body = body.replace("\n", "<br><br>")

    st.markdown(
        f'<div class="article-body">{body}</div>',
        unsafe_allow_html=True
    )

    st.divider()

    st.markdown("### Share this news")

    share_links(article)


# ============================================================
# PUBLIC NEWS WEBSITE
# ============================================================

def render_public_site():

    render_header()

    # Direct article viewing.
    try:
        article_id = st.query_params.get("article")
    except Exception:
        article_id = None

    if article_id:

        try:
            article = get_article(int(article_id))
        except (ValueError, TypeError):
            article = None

        if article and article["status"] == "Published":

            render_article_detail(article)

        else:

            st.warning("This article could not be found.")

        render_footer()
        return

    # Search and category filters.
    f1, f2 = st.columns([2, 1])

    with f1:

        search_term = st.text_input(
            "Search news",
            placeholder="Search headlines and stories..."
        )

    with f2:

        selected_category = st.selectbox(
            "News category",
            ["All"] + CATEGORIES
        )

    # Pagination.
    total = count_articles(
        search_term=search_term,
        category=selected_category
    )

    total_pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)

    if "pwn_public_page" not in st.session_state:
        st.session_state["pwn_public_page"] = 1

    page = min(
        st.session_state["pwn_public_page"],
        total_pages
    )

    if page < 1:
        page = 1

    articles = get_articles(
        search_term=search_term,
        category=selected_category,
        page=page,
        page_size=PAGE_SIZE
    )

    if not articles:

        st.info(
            "No published stories found. "
            "Please check again later."
        )

    else:

        featured = next(
            (
                a for a in articles
                if a["featured"]
            ),
            None
        )

        # Featured top story.
        if (
            featured
            and not search_term
            and selected_category == "All"
            and page == 1
        ):

            st.markdown(
                '<div class="section-title">TOP STORY</div>',
                unsafe_allow_html=True
            )

            with st.container(border=True):

                st.markdown(
                    f'<div class="category">'
                    f'{html.escape(featured["category"] or "")}'
                    f'</div>',
                    unsafe_allow_html=True
                )

                st.markdown(
                    f'<div class="headline">'
                    f'{html.escape(featured["title"] or "")}'
                    f'</div>',
                    unsafe_allow_html=True
                )

                st.markdown(
                    f'<div class="meta">By '
                    f'{html.escape(featured["author"] or APP_NAME)}'
                    f' • {display_date(featured["created_at"])}</div>',
                    unsafe_allow_html=True
                )

                render_media(featured)

                if featured["summary"]:
                    st.write(featured["summary"])

                if st.button(
                    "Read full story",
                    key=f'featured_{featured["id"]}'
                ):

                    st.query_params["article"] = str(featured["id"])
                    st.rerun()

            st.markdown(
                '<div class="section-title">LATEST NEWS</div>',
                unsafe_allow_html=True
            )

        # Other news articles.
        for article in articles:

            if (
                featured
                and article["id"] == featured["id"]
                and not search_term
                and selected_category == "All"
                and page == 1
            ):
                continue

            with st.container(border=True):

                if article["category"] == "Breaking News":
                    st.markdown(
                        '<span style="color:#d51f35;'
                        'font-weight:900">● BREAKING NEWS</span>',
                        unsafe_allow_html=True
                    )

                st.markdown(
                    f'<div class="category">'
                    f'{html.escape(article["category"] or "")}'
                    f'</div>',
                    unsafe_allow_html=True
                )

                st.markdown(
                    f'<div class="headline">'
                    f'{html.escape(article["title"] or "")}'
                    f'</div>',
                    unsafe_allow_html=True
                )

                st.markdown(
                    f'<div class="meta">By '
                    f'{html.escape(article["author"] or APP_NAME)}'
                    f' • {display_date(article["created_at"])}</div>',
                    unsafe_allow_html=True
                )

                render_media(article)

                if article["summary"]:
                    st.write(article["summary"])

                if st.button(
                    "Read more →",
                    key=f'read_{article["id"]}'
                ):

                    st.query_params["article"] = str(article["id"])
                    st.rerun()

        # Page navigation.
        if total_pages > 1:

            st.divider()

            p1, p2, p3 = st.columns([1, 2, 1])

            with p1:

                if st.button(
                    "← Previous",
                    disabled=page <= 1,
                    use_container_width=True
                ):

                    st.session_state["pwn_public_page"] = page - 1
                    st.rerun()

            with p2:

                st.markdown(
                    f"<div style='text-align:center;padding:8px'>"
                    f"Page {page} of {total_pages}"
                    f"</div>",
                    unsafe_allow_html=True
                )

            with p3:

                if st.button(
                    "Next →",
                    disabled=page >= total_pages,
                    use_container_width=True
                ):

                    st.session_state["pwn_public_page"] = page + 1
                    st.rerun()

    render_footer()


def render_footer():

    st.markdown(
        f"""
        <div class="footer">
            © {now_wat().year} PrimeWorldNews.
            All rights reserved.
            <br>
            Report responsibly. Verify before sharing.
            <br>
            Nigeria • Africa • World
        </div>
        """,
        unsafe_allow_html=True
    )


# ============================================================
# ADMINISTRATOR NEWS EDITOR
# ============================================================

def article_editor(existing=None):

    existing = dict(existing) if existing is not None else {}

    article_id = existing.get("id")

    st.markdown(
        '<div class="section-title">Write or edit news</div>',
        unsafe_allow_html=True
    )

    form_key = (
        f"article_editor_{article_id}"
        if article_id
        else "article_editor_new"
    )

    with st.form(form_key, clear_on_submit=False):

        title = st.text_input(
            "News headline *",
            value=existing.get("title", "")
        )

        summary = st.text_area(
            "Short introduction / summary",
            value=existing.get("summary", ""),
            height=90
        )

        body = st.text_area(
            "Full news article *",
            value=existing.get("body", ""),
            height=300
        )

        c1, c2 = st.columns(2)

        with c1:

            current_category = existing.get(
                "category",
                CATEGORIES[0]
            )

            category = st.selectbox(
                "News category",
                CATEGORIES,
                index=(
                    CATEGORIES.index(current_category)
                    if current_category in CATEGORIES
                    else 0
                )
            )

        with c2:

            author = st.text_input(
                "Author / reporter",
                value=existing.get("author") or APP_NAME
            )

        st.markdown("### Upload picture or video")

        uploaded = st.file_uploader(
            "Select an image or video",
            type=IMAGE_TYPES + VIDEO_TYPES,
            accept_multiple_files=False,
            help=f"Maximum upload size: {MAX_UPLOAD_MB} MB."
        )

        media_caption = st.text_input(
            "Image/video caption",
            value=existing.get("media_caption") or ""
        )

        if existing.get("media_path"):
            st.caption(
                "Existing media attached. "
                "Upload another file to replace it."
            )

        c3, c4 = st.columns(2)

        with c3:

            current_status = existing.get("status", "Draft")

            status = st.selectbox(
                "Publication status",
                ["Draft", "Published"],
                index=(
                    1 if current_status == "Published" else 0
                )
            )

        with c4:

            featured = st.checkbox(
                "Set as top / featured story",
                value=bool(existing.get("featured", 0))
            )

        submitted = st.form_submit_button(
            "Save news article",
            type="primary",
            use_container_width=True
        )

    if submitted:

        if not title.strip() or not body.strip():

            st.error(
                "A headline and full news article are required."
            )
            return

        media_path = existing.get("media_path")
        media_type = existing.get("media_type")

        new_upload = False

        if uploaded is not None:

            try:

                media_path, media_type = store_uploaded_file(uploaded)
                new_upload = True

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
            "featured": 1 if featured else 0
        }

        try:

            saved_id = save_article(data, article_id)

            # Remove replaced media only after successful save.
            if (
                new_upload
                and existing.get("media_path")
                and existing.get("media_path") != media_path
            ):

                old_file = safe_media_path(
                    existing.get("media_path")
                )

                if old_file:
                    try:
                        old_file.unlink()
                    except OSError:
                        pass

            st.session_state.pop("pwn_edit_id", None)

            st.success(
                f"Article #{saved_id} saved successfully."
            )

            st.rerun()

        except sqlite3.Error:

            # Remove an uploaded file if the database save fails.
            if new_upload:
                new_file = safe_media_path(media_path)
                if new_file:
                    try:
                        new_file.unlink()
                    except OSError:
                        pass

            st.error(
                "The article could not be saved. "
                "Please check the database and try again."
            )


# ============================================================
# ADMINISTRATOR DASHBOARD
# ============================================================

def render_admin_dashboard():

    st.markdown("""
    <div class="masthead">
        <div class="brand">
            PRIME<span>WORLD</span>NEWS
        </div>
        <div class="tagline">
            PRIVATE ADMINISTRATOR DASHBOARD
        </div>
    </div>
    """, unsafe_allow_html=True)

    top1, top2 = st.columns([4, 1])

    with top1:
        st.success("Administrator authenticated")

    with top2:

        if st.button(
            "Log out",
            use_container_width=True
        ):

            st.session_state["pwn_admin_authenticated"] = False
            st.session_state.pop("pwn_edit_id", None)
            st.rerun()

    # Dashboard statistics.
    with db_connect() as conn:

        total = conn.execute(
            "SELECT COUNT(*) FROM articles"
        ).fetchone()[0]

        published = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE status='Published'"
        ).fetchone()[0]

        drafts = conn.execute(
            "SELECT COUNT(*) FROM articles WHERE status='Draft'"
        ).fetchone()[0]

    m1, m2, m3 = st.columns(3)

    m1.metric("Total articles", total)
    m2.metric("Published news", published)
    m3.metric("Drafts", drafts)

    # Dashboard navigation.
    tabs = st.tabs([
        "＋ Write News",
        "Manage Articles",
        "Website Information"
    ])

    # --------------------------------------------------------
    # WRITE NEWS
    # --------------------------------------------------------

    with tabs[0]:

        article_editor()

    # --------------------------------------------------------
    # MANAGE ARTICLES
    # --------------------------------------------------------

    with tabs[1]:

        st.markdown("### Your published stories and drafts")

        search_admin = st.text_input(
            "Search your articles",
            key="admin_search"
        )

        with db_connect() as conn:

            if search_admin.strip():

                term = f"%{search_admin.strip()}%"

                rows = conn.execute("""
                    SELECT * FROM articles
                    WHERE title LIKE ?
                    OR body LIKE ?
                    ORDER BY updated_at DESC
                """, (term, term)).fetchall()

            else:

                rows = conn.execute("""
                    SELECT * FROM articles
                    ORDER BY updated_at DESC
                """).fetchall()

        if not rows:

            st.info("You have not created any articles yet.")

        for row in rows:

            with st.expander(
                f'{row["status"]} — {row["title"]}'
            ):

                st.caption(
                    f'{row["category"]} • '
                    f'Created {display_date(row["created_at"])}'
                )

                if row["media_path"]:
                    render_media(row)

                action1, action2 = st.columns(2)

                with action1:

                    if st.button(
                        "Edit article",
                        key=f'edit_{row["id"]}',
                        use_container_width=True
                    ):

                        st.session_state["pwn_edit_id"] = row["id"]

                with action2:

                    if st.button(
                        "Delete article",
                        key=f'delete_{row["id"]}',
                        use_container_width=True
                    ):

                        st.session_state["pwn_confirm_delete"] = row["id"]

        # Delete confirmation.
        delete_id = st.session_state.get(
            "pwn_confirm_delete"
        )

        if delete_id:

            st.warning(
                "Are you sure you want to permanently delete this article?"
            )

            yes, no = st.columns(2)

            with yes:

                if st.button(
                    "Yes, delete permanently",
                    type="primary"
                ):

                    delete_article(delete_id)

                    st.session_state.pop(
                        "pwn_confirm_delete",
                        None
                    )

                    st.success("Article deleted.")
                    st.rerun()

            with no:

                if st.button("Cancel deletion"):

                    st.session_state.pop(
                        "pwn_confirm_delete",
                        None
                    )

                    st.rerun()

        # Edit selected article.
        edit_id = st.session_state.get("pwn_edit_id")

        if edit_id:

            selected = get_article(edit_id)

            if selected:

                st.divider()

                st.markdown("### Editing selected article")

                article_editor(dict(selected))

            else:

                st.session_state.pop("pwn_edit_id", None)

    # --------------------------------------------------------
    # WEBSITE INFORMATION
    # --------------------------------------------------------

    with tabs[2]:

        st.markdown("### Website information")

        st.write(
            "Public website: open your normal Streamlit app URL."
        )

        st.write(
            "Private administrator URL: append `?admin=1`."
        )

        st.write(
            f"Media folder: `{MEDIA_DIR}`"
        )

        st.write(
            f"Database file: `{DB_PATH}`"
        )

        st.info(
            "Your uploaded files are stored in the media folder. "
            "For reliable production hosting, configure persistent "
            "database and media storage."
        )

        st.markdown("### Publishing advice")

        st.write(
            "- Verify news before publishing."
        )

        st.write(
            "- Use original or properly licensed photographs."
        )

        st.write(
            "- Write clear and accurate headlines."
        )

        st.write(
            "- Check your stories on mobile before sharing."
        )


# ============================================================
# APPLICATION ROUTER
# ============================================================

try:

    initialise_database()

    if is_admin_url():

        if st.session_state.get(
            "pwn_admin_authenticated",
            False
        ):

            render_admin_dashboard()

        else:

            render_header()
            render_admin_login()

            render_footer()

    else:

        render_public_site()

except Exception as error:

    st.error(
        "PrimeWorldNews encountered an unexpected error."
    )

    st.caption(
        "Please check the application logs for technical details."
    )

    # Detailed exception is available in the hosting logs.
    print(f"PrimeWorldNews error: {type(error).__name__}: {error}")
