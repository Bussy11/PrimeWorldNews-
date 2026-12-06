"""
PrimeWorld News — Streamlit news publishing website
--------------------------------------------------
Run:
    pip install streamlit pillow
    streamlit run primeworld_news.py

Optional live RSS feed support:
    pip install feedparser

Admin login:
    Set PRIMEWORLD_ADMIN_PASSWORD in your environment before running.
    If unset, the demo password is: PrimeWorld@2026
    CHANGE IT before deploying publicly.

This is a single-file starter application. It stores articles, comments and
newsletter subscribers in a local SQLite database, and uploaded images in
./primeworld_uploads. For production, use HTTPS, a proper secrets manager,
cloud/object storage, backups, moderation, and a production database.
"""

from __future__ import annotations

import os
import re
import html
import uuid
import sqlite3
import hashlib
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import quote

import streamlit as st

try:
    from PIL import Image
    from io import BytesIO
except Exception:
    Image = None
    BytesIO = None

APP_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = APP_DIR / "primeworld_uploads"
DB_PATH = APP_DIR / "primeworld_news.db"
UPLOAD_DIR.mkdir(exist_ok=True)

SITE_NAME = "PrimeWorld News"
TAGLINE = "Trusted News, Global Perspective"
ADMIN_PASSWORD = os.getenv("PRIMEWORLD_ADMIN_PASSWORD", "PrimeWorld@2026")
TZ_NAME = os.getenv("PRIMEWORLD_TIMEZONE", "Africa/Lagos")

st.set_page_config(
    page_title=SITE_NAME,
    page_icon="🌐",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ----------------------------- STYLE / BRAND ----------------------------- #
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700;800&family=Libre+Baskerville:wght@700&display=swap');
:root { --navy:#071b3b; --navy2:#102c58; --red:#e51d2a; --gold:#e7b84b; }
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
.stApp { background:#f3f5f8; }
.block-container { padding-top:1.1rem; padding-bottom:2rem; max-width:1450px; }
.pwn-masthead {
  background:linear-gradient(115deg,#06152f,#0c2b58 70%,#071b3b);
  border-radius:16px; padding:22px 26px; color:white; margin-bottom:12px;
  box-shadow:0 8px 25px rgba(7,27,59,.16); border-bottom:4px solid var(--red);
}
.pwn-brand { display:flex; align-items:center; gap:14px; }
.pwn-logo {
 width:66px;height:66px;border-radius:50%;display:flex;align-items:center;justify-content:center;
 background:radial-gradient(circle at 35% 30%,#ffffff,#9bd5ff 25%,#1460a8 55%,#06152f 80%);
 border:3px solid #8ac9ff; box-shadow:0 0 0 4px rgba(255,255,255,.08);
 font-size:34px; flex-shrink:0;
}
.pwn-wordmark { font-size:clamp(27px,4vw,43px);font-weight:800;letter-spacing:-1.8px;line-height:1.05; }
.pwn-wordmark span { color:#fff;background:var(--red);padding:1px 9px;border-radius:7px;font-style:italic; }
.pwn-tagline { color:#d7e5f7;font-size:13px;letter-spacing:2px;margin-top:6px; }
.pwn-date { color:#d7e5f7;text-align:right;font-size:13px;line-height:1.7; }
.pwn-breaking { background:var(--red);color:white;padding:9px 13px;border-radius:8px;font-weight:800;
 letter-spacing:.5px;margin:10px 0 17px; }
.pwn-breaking small {font-weight:500;letter-spacing:0;margin-left:12px;}
.pwn-card {background:white;border:1px solid #e2e7ef;border-radius:13px;padding:15px;
 box-shadow:0 3px 12px rgba(20,40,70,.05);margin-bottom:13px;}
.pwn-kicker {color:var(--red);font-size:11px;font-weight:800;letter-spacing:1.2px;text-transform:uppercase;}
.pwn-headline {font-family:'Libre Baskerville',Georgia,serif;font-size:24px;line-height:1.3;color:#10213b;margin:7px 0;}
.pwn-meta {font-size:12px;color:#778398;margin:7px 0;}
.pwn-section {font-weight:800;color:#10213b;border-left:5px solid var(--red);padding-left:10px;margin:8px 0 14px;}
.pwn-small-title {font-weight:800;color:#142744;font-size:16px;line-height:1.3;}
.pwn-footer {background:#071b3b;color:#dce7f7;padding:20px;border-radius:12px;text-align:center;margin-top:25px;}
div[data-testid="stButton"] button {border-radius:8px;font-weight:700;}
a {color:#c91827;}
</style>
""", unsafe_allow_html=True)


def now_local() -> datetime:
    try:
        return datetime.now(ZoneInfo(TZ_NAME))
    except Exception:
        return datetime.now()


def stamp(dt_value: str | None = None) -> str:
    if not dt_value:
        return now_local().strftime("%d %b %Y, %I:%M %p WAT")
    try:
        return datetime.fromisoformat(dt_value).astimezone(ZoneInfo(TZ_NAME)).strftime(
            "%d %b %Y, %I:%M %p WAT"
        )
    except Exception:
        return dt_value


def db():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            summary TEXT,
            body TEXT NOT NULL,
            category TEXT NOT NULL,
            author TEXT,
            image_path TEXT,
            image_caption TEXT,
            tags TEXT,
            status TEXT NOT NULL DEFAULT 'Published',
            featured INTEGER NOT NULL DEFAULT 0,
            views INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            article_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(article_id) REFERENCES articles(id)
        );
        CREATE TABLE IF NOT EXISTS subscribers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL
        );
        """)
        count = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        if count == 0:
            demo = [
                ("Government announces new development priorities",
                 "A look at the policies and public projects shaping the national conversation.",
                 "This is a sample article. Sign in to the Admin Desk to replace it with verified reporting. "
                 "PrimeWorld News is committed to accuracy, context, fairness and responsible journalism.",
                 "Politics", "PrimeWorld Desk", None, "", "government,policy", 1),
                ("Markets and businesses watch key economic indicators",
                 "Businesses are assessing new economic data and what it could mean for households.",
                 "This is a sample business report. Add confirmed facts, named sources and relevant context "
                 "before publishing. Do not publish unverified claims.",
                 "Business", "Business Desk", None, "", "economy,business", 0),
            ]
            for title, summary, body, cat, author, img, cap, tags, feat in demo:
                t = now_local().isoformat()
                con.execute("""INSERT INTO articles
                    (title,summary,body,category,author,image_path,image_caption,tags,status,featured,created_at,updated_at)
                    VALUES (?,?,?,?,?,?,?,?, 'Published',?,?,?)""",
                    (title, summary, body, cat, author, img, cap, tags, feat, t, t))


init_db()

CATEGORIES = ["Politics", "World", "Business", "Sports", "Technology",
              "Health", "Entertainment", "Education", "Lifestyle", "Opinion", "Africa"]


def brand_header():
    current = now_local().strftime("%A, %d %B %Y • %I:%M:%S %p WAT")
    st.markdown(f"""
    <div class="pwn-masthead">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:18px;flex-wrap:wrap">
        <div class="pwn-brand">
          <div class="pwn-logo">🌐</div>
          <div>
            <div class="pwn-wordmark">PrimeWorld <span>News</span></div>
            <div class="pwn-tagline">{TAGLINE}</div>
          </div>
        </div>
        <div class="pwn-date">📅 {current}<br>Independent • Timely • Responsible</div>
      </div>
    </div>
    """, unsafe_allow_html=True)
    st.markdown(
        '<div class="pwn-breaking">⚡ BREAKING NEWS '
        '<small>Follow developing stories • Verify information • Read beyond the headline</small></div>',
        unsafe_allow_html=True
    )


def fetch_articles(status="Published", category=None, search=None, limit=None):
    sql = "SELECT * FROM articles WHERE status=?"
    params = [status]
    if category and category != "All":
        sql += " AND category=?"
        params.append(category)
    if search:
        sql += " AND (title LIKE ? OR summary LIKE ? OR body LIKE ? OR tags LIKE ?)"
        term = f"%{search}%"
        params.extend([term, term, term, term])
    sql += " ORDER BY featured DESC, datetime(created_at) DESC"
    if limit:
        sql += " LIMIT ?"
        params.append(limit)
    with db() as con:
        return con.execute(sql, params).fetchall()


def get_article(article_id):
    with db() as con:
        return con.execute("SELECT * FROM articles WHERE id=?", (article_id,)).fetchone()


def save_uploaded_image(uploaded):
    if not uploaded:
        return None
    suffix = Path(uploaded.name).suffix.lower()
    if suffix not in [".jpg", ".jpeg", ".png", ".webp"]:
        raise ValueError("Use JPG, JPEG, PNG or WEBP image files.")
    # Limit upload size to 8 MB.
    data = uploaded.getvalue()
    if len(data) > 8 * 1024 * 1024:
        raise ValueError("Image is too large. Maximum upload size is 8 MB.")
    filename = f"{uuid.uuid4().hex}{suffix}"
    target = UPLOAD_DIR / filename
    target.write_bytes(data)
    return str(target)


def safe_image(path, caption=None):
    if path and Path(path).exists():
        st.image(path, caption=caption, use_container_width=True)


def share_panel(article):
    base_url = st.text_input(
        "Public article URL (set your deployed website URL here)",
        value=st.session_state.get("public_base_url", ""),
        key=f"baseurl_{article['id']}"
    )
    st.session_state["public_base_url"] = base_url
    if base_url.strip():
        link = base_url.rstrip("/") + f"/?article={article['id']}"
    else:
        link = f"Article ID: {article['id']} — deploy the app and add its public URL above."
    encoded_title = quote(article["title"])
    encoded_link = quote(link)
    st.markdown("**Share this report**")
    c1, c2, c3, c4 = st.columns(4)
    c1.link_button("WhatsApp", f"https://wa.me/?text={encoded_title}%20{encoded_link}", use_container_width=True)
    c2.link_button("Facebook", f"https://www.facebook.com/sharer/sharer.php?u={encoded_link}", use_container_width=True)
    c3.link_button("X / Twitter", f"https://twitter.com/intent/tweet?text={encoded_title}&url={encoded_link}", use_container_width=True)
    c4.link_button("Telegram", f"https://t.me/share/url?url={encoded_link}&text={encoded_title}", use_container_width=True)
    st.code(link, language=None)


def render_article_card(article, compact=False):
    with st.container(border=True):
        if article["image_path"]:
            safe_image(article["image_path"], article["image_caption"])
        st.markdown(f'<div class="pwn-kicker">{html.escape(article["category"])}'
                    f'{"  •  FEATURED" if article["featured"] else ""}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="pwn-small-title">{html.escape(article["title"])}</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="pwn-meta">🕒 {stamp(article["created_at"])} &nbsp; • &nbsp; '
                    f'✍ {html.escape(article["author"] or "PrimeWorld Desk")} &nbsp; • &nbsp; '
                    f'👁 {article["views"]:,} views</div>', unsafe_allow_html=True)
        if article["summary"]:
            st.write(article["summary"][:220] + ("…" if len(article["summary"]) > 220 else ""))
        if st.button("Read full story →", key=f"read_{article['id']}", use_container_width=True):
            st.session_state["selected_article"] = article["id"]
            st.rerun()


def render_article_page(article_id):
    article = get_article(article_id)
    if not article or article["status"] != "Published":
        st.error("This article is unavailable.")
        return
    if st.session_state.get("viewed_article") != article_id:
        with db() as con:
            con.execute("UPDATE articles SET views=views+1 WHERE id=?", (article_id,))
        st.session_state["viewed_article"] = article_id
        article = get_article(article_id)

    if st.button("← Back to headlines"):
        st.session_state.pop("selected_article", None)
        st.rerun()

    st.markdown(f'<div class="pwn-kicker">{html.escape(article["category"])}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="pwn-headline">{html.escape(article["title"])}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="pwn-meta">Published {stamp(article["created_at"])} • '
                f'Updated {stamp(article["updated_at"])} • By {html.escape(article["author"] or "PrimeWorld Desk")} '
                f'• {article["views"]:,} views</div>', unsafe_allow_html=True)
    if article["image_path"]:
        safe_image(article["image_path"], article["image_caption"])
    if article["summary"]:
        st.markdown(f"**{article['summary']}**")
    st.markdown(article["body"])
    if article["tags"]:
        st.caption("Topics: " + article["tags"])
    st.divider()
    share_panel(article)
    st.divider()
    st.subheader("Reader comments")
    with db() as con:
        comments = con.execute(
            "SELECT * FROM comments WHERE article_id=? ORDER BY id DESC", (article_id,)
        ).fetchall()
    for item in comments:
        with st.container(border=True):
            st.markdown(f"**{html.escape(item['name'])}** · {stamp(item['created_at'])}")
            st.write(item["comment"])
    with st.form(f"comment_form_{article_id}", clear_on_submit=True):
        name = st.text_input("Your name")
        comment = st.text_area("Add a respectful comment", max_chars=1000)
        submitted = st.form_submit_button("Post comment")
        if submitted:
            if not name.strip() or not comment.strip():
                st.warning("Enter your name and comment.")
            else:
                with db() as con:
                    con.execute("INSERT INTO comments(article_id,name,comment,created_at) VALUES(?,?,?,?)",
                                (article_id, name.strip()[:80], comment.strip(), now_local().isoformat()))
                st.success("Comment submitted.")
                st.rerun()


def admin_login():
    st.subheader("🔐 Editorial Admin Desk")
    st.caption("For authorised editors only. Use a strong password and deploy behind HTTPS.")
    if st.session_state.get("admin_logged_in"):
        st.success("You are signed in as an editor.")
        if st.button("Sign out"):
            st.session_state["admin_logged_in"] = False
            st.rerun()
        return True
    with st.form("admin_login_form"):
        password = st.text_input("Admin password", type="password")
        ok = st.form_submit_button("Sign in")
    if ok:
        if hashlib.sha256(password.encode()).hexdigest() == hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest():
            st.session_state["admin_logged_in"] = True
            st.rerun()
        else:
            st.error("Incorrect password.")
    return False


def editor_form(existing=None):
    st.subheader("Edit article" if existing else "Create a news report")
    with st.form("article_editor", clear_on_submit=not existing):
        title = st.text_input("Headline *", value=existing["title"] if existing else "")
        summary = st.text_area("Short summary / standfirst", value=existing["summary"] or "" if existing else "")
        category = st.selectbox("Category", CATEGORIES,
                                index=CATEGORIES.index(existing["category"]) if existing and existing["category"] in CATEGORIES else 0)
        author = st.text_input("Reporter / desk", value=existing["author"] or "PrimeWorld News Desk" if existing else "PrimeWorld News Desk")
        body = st.text_area("Full story *", height=300, value=existing["body"] if existing else "",
                            help="Use clear paragraphs. Include verified facts, dates, sources and context.")
        tags = st.text_input("Tags (comma separated)", value=existing["tags"] or "" if existing else "")
        caption = st.text_input("Photo caption / credit", value=existing["image_caption"] or "" if existing else "")
        image = st.file_uploader("Upload story photograph (JPG, PNG or WEBP; max 8 MB)",
                                 type=["jpg", "jpeg", "png", "webp"])
        featured = st.checkbox("Feature this story on the homepage", value=bool(existing["featured"]) if existing else False)
        status = st.selectbox("Publication status", ["Published", "Draft"],
                              index=0 if not existing or existing["status"] == "Published" else 1)
        submitted = st.form_submit_button("Save and publish" if status == "Published" else "Save draft",
                                          use_container_width=True)
    if submitted:
        if not title.strip() or not body.strip():
            st.error("Headline and full story are required.")
            return
        try:
            image_path = save_uploaded_image(image) if image else (existing["image_path"] if existing else None)
        except ValueError as exc:
            st.error(str(exc))
            return
        now = now_local().isoformat()
        with db() as con:
            if existing:
                con.execute("""UPDATE articles SET title=?,summary=?,body=?,category=?,author=?,
                    image_path=?,image_caption=?,tags=?,status=?,featured=?,updated_at=? WHERE id=?""",
                    (title.strip(), summary.strip(), body.strip(), category, author.strip(), image_path,
                     caption.strip(), tags.strip(), status, int(featured), now, existing["id"]))
            else:
                con.execute("""INSERT INTO articles
                    (title,summary,body,category,author,image_path,image_caption,tags,status,featured,created_at,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (title.strip(), summary.strip(), body.strip(), category, author.strip(), image_path,
                     caption.strip(), tags.strip(), status, int(featured), now, now))
        st.success("Article saved successfully.")
        st.rerun()


def admin_dashboard():
    if not admin_login():
        return
    st.divider()
    tab_new, tab_manage, tab_stats, tab_subs = st.tabs(
        ["✍️ New article", "📰 Manage stories", "📊 Analytics", "📧 Subscribers"]
    )
    with tab_new:
        editor_form()
    with tab_manage:
        with db() as con:
            rows = con.execute("SELECT * FROM articles ORDER BY datetime(created_at) DESC").fetchall()
        if not rows:
            st.info("No articles yet.")
        for row in rows:
            with st.expander(f"{row['status']} · {row['category']} · {row['title']}"):
                st.write(f"Published: {stamp(row['created_at'])} | Views: {row['views']}")
                a, b, c = st.columns(3)
                if a.button("Edit", key=f"edit_{row['id']}"):
                    st.session_state["editing_id"] = row["id"]
                if b.button("Publish / draft toggle", key=f"toggle_{row['id']}"):
                    new_status = "Draft" if row["status"] == "Published" else "Published"
                    with db() as con:
                        con.execute("UPDATE articles SET status=?,updated_at=? WHERE id=?",
                                    (new_status, now_local().isoformat(), row["id"]))
                    st.rerun()
                if c.button("Delete", key=f"delete_{row['id']}"):
                    st.session_state["confirm_delete"] = row["id"]
                if st.session_state.get("confirm_delete") == row["id"]:
                    st.warning("Confirm permanent deletion?")
                    yes, no = st.columns(2)
                    if yes.button("Yes, delete", key=f"yesdel_{row['id']}"):
                        with db() as con:
                            con.execute("DELETE FROM comments WHERE article_id=?", (row["id"],))
                            con.execute("DELETE FROM articles WHERE id=?", (row["id"],))
                        st.session_state.pop("confirm_delete", None)
                        st.rerun()
                    if no.button("Cancel", key=f"nodel_{row['id']}"):
                        st.session_state.pop("confirm_delete", None)
                        st.rerun()
        edit_id = st.session_state.get("editing_id")
        if edit_id:
            st.divider()
            current = get_article(edit_id)
            if current:
                editor_form(current)
            if st.button("Close editor"):
                st.session_state.pop("editing_id", None)
                st.rerun()
    with tab_stats:
        with db() as con:
            total = con.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
            published = con.execute("SELECT COUNT(*) FROM articles WHERE status='Published'").fetchone()[0]
            views = con.execute("SELECT COALESCE(SUM(views),0) FROM articles").fetchone()[0]
            comments = con.execute("SELECT COUNT(*) FROM comments").fetchone()[0]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total stories", total)
        m2.metric("Published", published)
        m3.metric("Article views", f"{views:,}")
        m4.metric("Comments", comments)
        with db() as con:
            popular = con.execute("SELECT title,views FROM articles ORDER BY views DESC LIMIT 10").fetchall()
        if popular:
            st.bar_chart({r["title"][:34]: r["views"] for r in popular})
    with tab_subs:
        with db() as con:
            subs = con.execute("SELECT email,created_at FROM subscribers ORDER BY id DESC").fetchall()
        st.write(f"Newsletter subscribers: **{len(subs)}**")
        for sub in subs:
            st.write(f"✉️ {sub['email']} — {stamp(sub['created_at'])}")


def newsletter():
    with st.container(border=True):
        st.markdown("### 📩 PrimeWorld Newsletter")
        st.write("Get a concise selection of headlines and important updates.")
        with st.form("newsletter_form", clear_on_submit=True):
            email = st.text_input("Email address", placeholder="you@example.com")
            submit = st.form_submit_button("Subscribe", use_container_width=True)
        if submit:
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()):
                st.warning("Enter a valid email address.")
            else:
                try:
                    with db() as con:
                        con.execute("INSERT INTO subscribers(email,created_at) VALUES(?,?)",
                                    (email.strip().lower(), now_local().isoformat()))
                    st.success("You have been added to the newsletter list.")
                except sqlite3.IntegrityError:
                    st.info("That email is already subscribed.")


def external_news():
    st.markdown('<div class="pwn-section">News from selected publishers</div>', unsafe_allow_html=True)
    st.caption("External headlines are links to their original publishers. PrimeWorld News does not own these reports.")
    feeds = {
        "BBC World": "https://feeds.bbci.co.uk/news/world/rss.xml",
        "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
        "The Guardian World": "https://www.theguardian.com/world/rss",
    }
    try:
        import feedparser
        selected = st.selectbox("Choose a news source", list(feeds))
        if st.button("Load external headlines"):
            parsed = feedparser.parse(feeds[selected])
            if not parsed.entries:
                st.info("No feed items are currently available.")
            for item in parsed.entries[:8]:
                st.markdown(f"**[{item.get('title','Untitled')}]({item.get('link','#')})**")
                if item.get("published"):
                    st.caption(item["published"])
    except ImportError:
        st.info("Install the optional feed reader with: pip install feedparser")
    except Exception as exc:
        st.warning(f"Could not load external feed: {exc}")


def homepage():
    all_articles = fetch_articles()
    if not all_articles:
        st.info("No published stories yet. Editors can add the first report from the Admin Desk.")
        return
    featured = next((a for a in all_articles if a["featured"]), all_articles[0])
    left, right = st.columns([2.1, 1])
    with left:
        st.markdown('<div class="pwn-section">Top headline</div>', unsafe_allow_html=True)
        with st.container(border=True):
            if featured["image_path"]:
                safe_image(featured["image_path"], featured["image_caption"])
            st.markdown(f'<div class="pwn-kicker">{html.escape(featured["category"])}</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="pwn-headline">{html.escape(featured["title"])}</div>', unsafe_allow_html=True)
            st.markdown(f'<div class="pwn-meta">🕒 {stamp(featured["created_at"])} • 👁 {featured["views"]:,} views</div>', unsafe_allow_html=True)
            st.write(featured["summary"] or "")
            if st.button("Read full top story →", key=f"hero_{featured['id']}", type="primary"):
                st.session_state["selected_article"] = featured["id"]
                st.rerun()
    with right:
        st.markdown('<div class="pwn-section">Top stories</div>', unsafe_allow_html=True)
        for item in all_articles[:6]:
            with st.container(border=True):
                st.markdown(f'<div class="pwn-kicker">{html.escape(item["category"])}</div>', unsafe_allow_html=True)
                st.markdown(f'<div class="pwn-small-title">{html.escape(item["title"])}</div>', unsafe_allow_html=True)
                st.caption(stamp(item["created_at"]))
                if st.button("Open story", key=f"side_{item['id']}"):
                    st.session_state["selected_article"] = item["id"]
                    st.rerun()

    st.markdown('<div class="pwn-section">Latest reports</div>', unsafe_allow_html=True)
    for start in range(0, len(all_articles), 3):
        cols = st.columns(3)
        for col, article in zip(cols, all_articles[start:start+3]):
            with col:
                render_article_card(article)

    newsletter()
    external_news()


def main():
    brand_header()
    # Query-string deep links can open an article on supported Streamlit versions.
    try:
        q = st.query_params.get("article")
        if q and str(q).isdigit() and not st.session_state.get("selected_article"):
            st.session_state["selected_article"] = int(q)
    except Exception:
        pass

    with st.sidebar:
        st.markdown("## 🌐 PrimeWorld News")
        st.caption("Trusted News, Global Perspective")
        page = st.radio("Navigate", ["Home", "Latest News", "Categories", "Search", "Admin Desk", "About"])
        st.divider()
        st.markdown("**Newsroom principles**")
        st.caption("Accuracy • Independence • Fairness • Accountability")
        st.caption(f"Local time: {now_local().strftime('%d %b %Y, %I:%M %p')} WAT")

    selected = st.session_state.get("selected_article")
    if selected and page != "Admin Desk":
        render_article_page(int(selected))
    elif page == "Home":
        homepage()
    elif page == "Latest News":
        st.markdown('<div class="pwn-section">Latest news</div>', unsafe_allow_html=True)
        for article in fetch_articles():
            render_article_card(article)
    elif page == "Categories":
        category = st.selectbox("Choose a news category", ["All"] + CATEGORIES)
        articles = fetch_articles(category=category)
        if not articles:
            st.info("No published reports in this category yet.")
        for article in articles:
            render_article_card(article)
    elif page == "Search":
        term = st.text_input("Search headlines, topics and reports", placeholder="e.g. economy, education, sports")
        if term:
            results = fetch_articles(search=term)
            st.write(f"Found **{len(results)}** result(s).")
            for article in results:
                render_article_card(article)
    elif page == "Admin Desk":
        admin_dashboard()
    elif page == "About":
        st.markdown("## About PrimeWorld News")
        st.write("PrimeWorld News is an independent digital news publishing platform designed for timely, "
                 "responsible reporting across Nigeria, Africa and the world.")
        st.write("Our editorial standard: verify claims, identify sources, distinguish fact from opinion, "
                 "correct errors transparently and respect the dignity and privacy of people.")
        st.info("This starter site is not automatically connected to a newsroom or newswire. Editors must "
                "write, verify and approve stories before publishing.")

    st.markdown(f"""
    <div class="pwn-footer">
      <div style="font-size:20px;font-weight:800">🌐 PrimeWorld <span style="color:#ff5964">News</span></div>
      <div>{TAGLINE}</div>
      <div style="font-size:12px;margin-top:10px">About • Contact • Privacy • Editorial Policy • Advertise</div>
      <div style="font-size:11px;margin-top:8px">© {now_local().year} PrimeWorld News. All rights reserved.</div>
    </div>
    """, unsafe_allow_html=True)


if __name__ == "__main__":
    main()
