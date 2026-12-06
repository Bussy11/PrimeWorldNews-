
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

        # Automatically migrate older databases.
        existing_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(articles)").fetchall()
        }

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

        conn.commit()
