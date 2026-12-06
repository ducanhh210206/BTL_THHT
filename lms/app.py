import os
from contextlib import closing

from flask import render_template, request

from common import LOCAL_ACADEMIC_URL, PROJECT_ROOT, connect, create_web_app, init_students, list_students, valid_email


def create_app(config=None):
    app = create_web_app(__name__)
    app.config.from_mapping(
        DATABASE=PROJECT_ROOT / "data" / "lms.db",
        ACADEMIC_BROWSER_URL=os.environ.get("ACADEMIC_BROWSER_URL", LOCAL_ACADEMIC_URL),
    )
    app.config.update(config or {})
    database = app.config["DATABASE"]
    init_students(database)

    @app.get("/")
    def students():
        return render_template("students.html", system="lms", students=list_students(database))

    @app.get("/api/students")
    def student_profiles():
        return {"students": [dict(student) for student in list_students(database)]}

    @app.put("/api/students/<student_id>/profile")
    def update_profile(student_id):
        profile = request.get_json(silent=True)
        if not isinstance(profile, dict):
            return {"error": "Cần gửi hồ sơ dưới dạng JSON."}, 422

        full_name = profile.get("full_name")
        email = profile.get("email")
        previous_ids = profile.get("previous_student_ids", [])
        if not isinstance(previous_ids, list) or not all(
            isinstance(code, str) and code for code in previous_ids
        ):
            return {"error": "Danh sách mã sinh viên cũ không hợp lệ."}, 422

        if not isinstance(full_name, str) or not full_name.strip() or len(full_name) > 120:
            return {"error": "Họ tên phải có từ 1 đến 120 ký tự."}, 422
        if not valid_email(email):
            return {"error": "Email sai định dạng."}, 422

        with closing(connect(database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT full_name, email FROM students WHERE student_id = ?", (student_id,)
            ).fetchone()
            if existing is None:
                connection.execute(
                    "INSERT INTO students (student_id, full_name, email) VALUES (?, ?, ?)",
                    (student_id, full_name, email),
                )
                status = "CREATED"
            elif (existing["full_name"], existing["email"]) == (full_name, email):
                status = "UNCHANGED"
            else:
                connection.execute(
                    "UPDATE students SET full_name = ?, email = ? WHERE student_id = ?",
                    (full_name, email, student_id),
                )
                status = "UPDATED"

            if previous_ids:
                removed = connection.executemany(
                    "DELETE FROM students WHERE student_id = ? AND student_id != ?",
                    ((previous, student_id) for previous in previous_ids),
                ).rowcount
                if removed:
                    status = "UPDATED"

        return {"status": status}, 201 if status == "CREATED" else 200

    @app.delete("/api/students/<student_id>/profile")
    def delete_profile(student_id):
        with closing(connect(database)) as connection, connection:
            removed = connection.execute(
                "DELETE FROM students WHERE student_id = ?", (student_id,)
            ).rowcount
        return {"status": "DELETED" if removed else "UNCHANGED"}

    return app
