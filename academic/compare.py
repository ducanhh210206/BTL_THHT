import json
from http.client import HTTPException
from ssl import SSLCertVerificationError
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from common import list_students
from local_tls import LMS_CERTIFICATE_ERROR


PROFILE_FIELDS = ("student_id", "full_name", "email")
INVALID_RESPONSE = "LMS trả về danh sách hồ sơ sai định dạng."


def read_lms_students(lms_url, timeout, *, tls_context=None):
    try:
        with urlopen(
            f"{lms_url.rstrip('/')}/api/students", timeout=timeout, context=tls_context
        ) as response:
            payload = json.load(response)
    except HTTPError as error:
        error.close()
        return {}, f"LMS trả về HTTP {error.code}. Chưa thể so sánh hồ sơ."
    except (OSError, HTTPException) as error:
        if isinstance(error, URLError) and isinstance(error.reason, SSLCertVerificationError):
            return {}, LMS_CERTIFICATE_ERROR
        return {}, "Không kết nối được với LMS. Kiểm tra ứng dụng LMS rồi tải lại trang."
    except ValueError:
        return {}, INVALID_RESPONSE

    students = payload.get("students") if isinstance(payload, dict) else None
    if not isinstance(students, list):
        return {}, INVALID_RESPONSE

    by_id = {}
    for student in students:
        if not isinstance(student, dict) or not all(
            isinstance(student.get(field), str) for field in PROFILE_FIELDS
        ):
            return {}, INVALID_RESPONSE
        student_id = student["student_id"]
        if not student_id or student_id in by_id:
            return {}, INVALID_RESPONSE
        by_id[student_id] = student

    return by_id, None


def compare_students(database, lms_url, timeout, *, tls_context=None):
    lms_by_id, error = read_lms_students(lms_url, timeout, tls_context=tls_context)
    if error:
        return [], error

    academic_by_id = {student["student_id"]: student for student in list_students(database)}
    rows = []
    for student_id in sorted(academic_by_id.keys() | lms_by_id.keys()):
        academic = academic_by_id.get(student_id)
        lms = lms_by_id.get(student_id)
        if academic is None:
            status = "lms-only"
        elif lms is None:
            status = "academic-only"
        elif academic["full_name"] != lms["full_name"] or academic["email"] != lms["email"]:
            status = "different"
        else:
            status = "match"
        rows.append({"student_id": student_id, "academic": academic, "lms": lms, "status": status})

    return rows, None
