import os
import re
from collections import Counter
from contextlib import closing
from threading import Lock

import click
from flask import abort, redirect, render_template, request, url_for

from academic.compare import compare_students
from academic.sync import sync_students
from common import LOCAL_LMS_URL, PROJECT_ROOT, connect, create_web_app, init_students, list_students, valid_email
from local_tls import create_client_context


def student_fields(initial=None):
    initial = initial or {}
    return {
        "student_id": request.form.get("student_id", initial.get("student_id", "")).strip().upper(),
        "full_name": request.form.get("full_name", initial.get("full_name", "")).strip(),
        "email": request.form.get("email", initial.get("email", "")).strip(),
    }


def validate_student(fields):
    errors = {}
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,31}", fields["student_id"]):
        errors["student_id"] = (
            "Mã phải có 1–32 ký tự, bắt đầu bằng chữ cái không dấu hoặc số. "
            "Có thể dùng thêm dấu gạch ngang và gạch dưới."
        )
    if not 1 <= len(fields["full_name"]) <= 120:
        errors["full_name"] = "Họ tên phải có từ 1 đến 120 ký tự."
    if not valid_email(fields["email"]):
        errors["email"] = "Email sai định dạng."
    return errors


def student_id_conflict(connection, student_id, current_id=None):
    if student_id == current_id:
        return None

    if connection.execute("SELECT 1 FROM students WHERE student_id = ?", (student_id,)).fetchone():
        return "Mã sinh viên này đã tồn tại."

    rename = connection.execute(
        "SELECT student_id FROM pending_renames WHERE previous_id = ?", (student_id,)
    ).fetchone()
    if rename and rename["student_id"] != current_id:
        return "Mã này đang chờ cập nhật bên LMS. Hãy đồng bộ hồ sơ đã đổi mã trước."
    return None


def render_student_form(fields, errors, *, editing=False, status=200):
    return render_template(
        "student_form.html", fields=fields, errors=errors, editing=editing
    ), status


def create_app(config=None):
    app = create_web_app(__name__)
    app.config.from_mapping(
        DATABASE=PROJECT_ROOT / "data" / "academic.db",
        LMS_URL=os.environ.get("LMS_URL", LOCAL_LMS_URL),
        LMS_BROWSER_URL=os.environ.get("LMS_BROWSER_URL", LOCAL_LMS_URL),
        LMS_CA_FILE=os.environ.get("LMS_CA_FILE"),
        LMS_TIMEOUT=2,
    )
    app.config.update(config or {})
    lms_context = create_client_context(app.config["LMS_URL"], app.config["LMS_CA_FILE"])
    database = app.config["DATABASE"]
    init_students(database)
    with closing(connect(database)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS sync_logs (
                id INTEGER PRIMARY KEY,
                run_id TEXT NOT NULL,
                student_id TEXT NOT NULL,
                happened_at TEXT NOT NULL,
                status TEXT NOT NULL,
                detail TEXT
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS sync_logs_run ON sync_logs(run_id)")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS pending_renames (
                previous_id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS pending_deletions (student_id TEXT PRIMARY KEY)
        """)

    sync_lock = Lock()

    @app.get("/")
    def students():
        with closing(connect(database)) as connection:
            pending_deletions = connection.execute(
                "SELECT COUNT(*) FROM pending_deletions"
            ).fetchone()[0]
        return render_template(
            "students.html",
            system="academic",
            students=list_students(database),
            updated=request.args.get("updated"),
            created=request.args.get("created"),
            deleted=request.args.get("deleted", type=int),
            pending_deletions=pending_deletions,
        )

    @app.route("/students/new", methods=["GET", "POST"])
    def add_student():
        fields = student_fields()
        if request.method == "GET":
            return render_student_form(fields, {})

        errors = validate_student(fields)
        if errors:
            return render_student_form(fields, errors, status=422)

        with sync_lock, closing(connect(database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            student_id = fields["student_id"]
            conflict = student_id_conflict(connection, student_id)
            if conflict:
                return render_student_form(fields, {"student_id": conflict}, status=409)

            connection.execute(
                "INSERT INTO students (student_id, full_name, email) VALUES (:student_id, :full_name, :email)",
                fields,
            )
            connection.execute("DELETE FROM pending_deletions WHERE student_id = ?", (student_id,))

        return redirect(url_for("students", created=student_id), code=303)

    @app.route("/students/<student_id>/email", methods=["GET", "POST"])
    @app.route("/students/<student_id>/edit", methods=["GET", "POST"])
    def edit_student(student_id):
        if request.method == "GET":
            records = list_students(database, student_id=student_id)
            if not records:
                abort(404)
            return render_student_form(dict(records[0]), {}, editing=True)

        with sync_lock, closing(connect(database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            student = connection.execute(
                "SELECT student_id, full_name, email FROM students WHERE student_id = ?",
                (student_id,),
            ).fetchone()
            if student is None:
                abort(404)

            initial = None
            if request.path.endswith("/email"):
                initial = {"student_id": student_id, "full_name": student["full_name"]}
            fields = student_fields(initial)
            new_id = fields["student_id"]
            errors = validate_student(fields)
            if errors:
                return render_student_form(fields, errors, editing=True, status=422)
            conflict = student_id_conflict(connection, new_id, student_id)
            if conflict:
                return render_student_form(fields, {"student_id": conflict}, editing=True, status=409)

            connection.execute(
                """
                UPDATE students SET student_id = :student_id, full_name = :full_name, email = :email
                WHERE student_id = :old_id
                """,
                {**fields, "old_id": student_id},
            )
            if new_id != student_id:
                # A student may return to a code they used earlier before syncing.
                connection.execute("DELETE FROM pending_renames WHERE previous_id = ?", (new_id,))
                connection.execute(
                    "UPDATE pending_renames SET student_id = ? WHERE student_id = ?",
                    (new_id, student_id),
                )
                connection.execute(
                    "INSERT INTO pending_renames (previous_id, student_id) VALUES (?, ?)",
                    (student_id, new_id),
                )
                connection.execute("DELETE FROM pending_deletions WHERE student_id = ?", (new_id,))

        return redirect(url_for("students", updated=new_id), code=303)

    @app.route("/students/delete-all", methods=["GET", "POST"])
    def delete_all_students():
        if request.method == "GET":
            with closing(connect(database)) as connection:
                count = connection.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            return render_template("delete_all_students.html", count=count)

        with sync_lock, closing(connect(database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute("""
                INSERT OR IGNORE INTO pending_deletions (student_id)
                SELECT student_id FROM students
                UNION
                SELECT previous_id FROM pending_renames
            """)
            connection.execute("DELETE FROM pending_renames")
            count = connection.execute("DELETE FROM students").rowcount

        return redirect(url_for("students", deleted=count), code=303)

    @app.get("/compare")
    def compare():
        rows, error = compare_students(
            database, app.config["LMS_URL"], app.config["LMS_TIMEOUT"], tls_context=lms_context
        )
        return render_template(
            "compare.html",
            system="academic",
            rows=rows,
            error=error,
            totals=Counter(row["status"] for row in rows),
        )

    @app.post("/sync")
    @app.post("/students/<student_id>/sync")
    def sync(student_id=None):
        with sync_lock:
            run_id = sync_students(
                database, app.config["LMS_URL"], app.config["LMS_TIMEOUT"],
                student_id=student_id, tls_context=lms_context,
            )
        if run_id is None:
            if student_id is not None:
                abort(404)
            return redirect(url_for("students"), code=303)
        return redirect(url_for("logs", run=run_id), code=303)

    @app.get("/logs")
    def logs():
        with closing(connect(database)) as connection:
            runs = connection.execute("""
                SELECT run_id, MIN(happened_at) AS started_at
                FROM sync_logs
                GROUP BY run_id
                ORDER BY MAX(id) DESC
            """).fetchall()
            run_id = request.args.get("run") or (runs[0]["run_id"] if runs else None)
            entries = connection.execute(
                """
                SELECT student_id, happened_at, status, detail
                FROM sync_logs WHERE run_id = ? ORDER BY id
                """,
                (run_id,),
            ).fetchall()
        if run_id and not entries:
            abort(404)
        return render_template(
            "logs.html",
            runs=runs,
            run_id=run_id,
            entries=entries,
            totals=Counter(entry["status"] for entry in entries),
        )

    @app.cli.command("demo-invalid-email")
    def demo_invalid_email():
        """Nạp một email sai cho SV005 để kiểm thử bước kiểm tra dữ liệu của LMS."""
        with closing(connect(database)) as connection, connection:
            cursor = connection.execute(
                "UPDATE students SET email = ? WHERE student_id = ?", ("sai-email", "SV005")
            )
            if cursor.rowcount == 0:
                raise click.ClickException("Không tìm thấy SV005 trong Academic.")
        click.echo("Đã đặt email của SV005 thành sai-email trong Academic.")

    return app
