"""Desktop workspace display metadata, independent of study records."""


def schema(db):
    db.execute("""CREATE TABLE workspace_name(
        id INTEGER PRIMARY KEY CHECK(id=1),
        name TEXT NOT NULL
    )""")


def name(db):
    row = db.execute("SELECT name FROM workspace_name WHERE id=1").fetchone()
    return row[0] if row else None


def validate_name(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 80
        or not value.isprintable()
    ):
        raise ValueError("Enter a workspace name with 1–80 printable characters.")
    return value


def save_name(db, value):
    value = validate_name(value)
    if value is None:
        db.execute("DELETE FROM workspace_name WHERE id=1")
    else:
        db.execute("INSERT OR REPLACE INTO workspace_name VALUES (1,?)", (value,))


def details(db, root, epoch):
    custom_name = name(db)
    return {
        "name": custom_name or root.name or str(root),
        "customName": custom_name,
        "directory": str(root),
        "epoch": epoch,
    }
