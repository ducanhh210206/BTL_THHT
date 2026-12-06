import re
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Flask


PROJECT_ROOT = Path(__file__).resolve().parent
STUDENT_NAMES = (
    "Nguyễn Minh Anh",
    "Trần Gia Bảo",
    "Lê Khánh Chi",
    "Phạm Tuấn Dũng",
    "Võ Thùy Dương",
    "Đặng Quang Huy",
    "Bùi Ngọc Linh",
    "Đỗ Hoàng Nam",
    "Phan Hà Phương",
    "Vũ Đức Thành",
)
LOCAL_ACADEMIC_URL = "https://127.0.0.1:8000"
LOCAL_LMS_URL = "https://127.0.0.1:8001"
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+")


def connect(database):
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    return connection


def init_students(database):
    Path(database).parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        initialized = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'students'"
        ).fetchone()
        if initialized:
            return

        connection.execute("""
            CREATE TABLE students (
                student_id TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL
            )
        """)
        connection.executemany(
            "INSERT INTO students VALUES (?, ?, ?)",
            (
                (f"SV{index:03d}", name, f"sv{index:03d}@example.com")
                for index, name in enumerate(STUDENT_NAMES, start=1)
            ),
        )


def list_students(database, *, student_id=None):
    query = "SELECT student_id, full_name, email FROM students"
    params = ()
    if student_id is not None:
        query += " WHERE student_id = ?"
        params = (student_id,)

    with closing(connect(database)) as connection:
        return connection.execute(f"{query} ORDER BY student_id", params).fetchall()


def valid_email(email):
    return (
        isinstance(email, str)
        and len(email) <= 254
        and EMAIL_PATTERN.fullmatch(email) is not None
    )


def create_web_app(import_name):
    return Flask(
        import_name,
        template_folder=str(PROJECT_ROOT / "templates"),
        static_folder=str(PROJECT_ROOT / "static"),
    )
