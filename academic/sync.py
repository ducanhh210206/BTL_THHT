import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from ssl import SSLCertVerificationError
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

from common import connect, list_students
from local_tls import LMS_CERTIFICATE_ERROR


ACCEPTED_STATUSES = ("CREATED", "UPDATED", "UNCHANGED")
LOCAL_TIMEZONE = timezone(timedelta(hours=7))


def sync_students(database, lms_url, timeout, *, student_id=None, tls_context=None):
    students = list_students(database, student_id=student_id)
    run_id = uuid4().hex
    with closing(connect(database)) as connection:
        pending_deletions = ()
        if student_id is None:
            pending_deletions = connection.execute(
                "SELECT student_id FROM pending_deletions ORDER BY student_id"
            ).fetchall()
        if not students and not pending_deletions:
            return None

        for student in students:
            code = student["student_id"]
            previous_ids = [
                row["previous_id"] for row in connection.execute(
                    "SELECT previous_id FROM pending_renames WHERE student_id = ? ORDER BY previous_id",
                    (code,),
                )
            ]
            status, detail = send_profile(
                student, lms_url, timeout, previous_ids=previous_ids, tls_context=tls_context
            )
            with connection:
                record_result(connection, run_id, code, status, detail)
                if status != "FAILED" and previous_ids:
                    connection.execute("DELETE FROM pending_renames WHERE student_id = ?", (code,))

        for deleted in pending_deletions:
            code = deleted["student_id"]
            request = Request(profile_url(lms_url, code), method="DELETE")
            status, detail = send_request(
                request, timeout, ("DELETED", "UNCHANGED"), tls_context=tls_context
            )
            with connection:
                record_result(connection, run_id, code, status, detail)
                if status != "FAILED":
                    connection.execute("DELETE FROM pending_deletions WHERE student_id = ?", (code,))

    return run_id


def record_result(connection, run_id, student_id, status, detail):
    connection.execute(
        """
        INSERT INTO sync_logs (run_id, student_id, happened_at, status, detail)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            run_id,
            student_id,
            datetime.now(LOCAL_TIMEZONE).isoformat(sep=" ", timespec="seconds"),
            status,
            detail,
        ),
    )


def profile_url(lms_url, student_id):
    return f"{lms_url.rstrip('/')}/api/students/{quote(student_id, safe='')}/profile"


def send_profile(student, lms_url, timeout, *, previous_ids=(), tls_context=None):
    payload = {"full_name": student["full_name"], "email": student["email"]}
    if previous_ids:
        payload["previous_student_ids"] = previous_ids
    request = Request(
        profile_url(lms_url, student["student_id"]),
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="PUT",
    )
    return send_request(request, timeout, ACCEPTED_STATUSES, tls_context=tls_context)


def send_request(request, timeout, accepted_statuses, *, tls_context=None):
    try:
        with urlopen(request, timeout=timeout, context=tls_context) as response:
            result = json.load(response)
    except HTTPError as error:
        with error:
            if error.code == 422:
                try:
                    result = json.load(error)
                    if isinstance(result, dict) and isinstance(result.get("error"), str):
                        return "FAILED", f"LMS từ chối (HTTP 422). {result['error']}"
                except (ValueError, OSError, HTTPException):
                    pass
            return "FAILED", f"LMS trả về HTTP {error.code}."
    except (OSError, HTTPException) as error:
        if isinstance(error, URLError) and isinstance(error.reason, SSLCertVerificationError):
            return "FAILED", LMS_CERTIFICATE_ERROR
        return "FAILED", "Không kết nối được với LMS hoặc đã hết thời gian chờ."
    except ValueError:
        return "FAILED", "LMS trả về dữ liệu sai định dạng."

    if not isinstance(result, dict) or result.get("status") not in accepted_statuses:
        return "FAILED", "LMS trả về trạng thái đồng bộ không hợp lệ."
    return result["status"], None
