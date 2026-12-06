import shutil
import ssl
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parent
CERT_DIRECTORY = PROJECT_ROOT / "certs"
CERTIFICATE = CERT_DIRECTORY / "localhost.pem"
PRIVATE_KEY = CERT_DIRECTORY / "localhost-key.pem"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
LMS_CERTIFICATE_ERROR = (
    "Không xác minh được chứng chỉ HTTPS của LMS. "
    "Kiểm tra chứng chỉ dùng để chạy LMS và cấu hình LMS_CA_FILE."
)
OPENSSL_CONFIG = """[req]
distinguished_name = dn
prompt = no
x509_extensions = server

[dn]
CN = localhost

[server]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:localhost,IP:127.0.0.1,IP:::1
"""


def create_client_context(url, ca_file=None):
    endpoint = urlsplit(url)
    if endpoint.scheme != "https":
        return None

    context = ssl.create_default_context()
    if ca_file:
        context.load_verify_locations(cafile=ca_file)
    elif endpoint.hostname in LOCAL_HOSTS and CERTIFICATE.is_file():
        context.load_verify_locations(cafile=CERTIFICATE)
    return context


def generate_certificate():
    if CERTIFICATE.is_file() and PRIVATE_KEY.is_file():
        print("Đang dùng chứng chỉ đã có trong certs/.")
        return
    if CERT_DIRECTORY.exists():
        raise SystemExit("Thư mục certs/ đã tồn tại. Hãy chuyển nó sang chỗ khác rồi chạy lại.")
    openssl = shutil.which("openssl")
    if openssl is None:
        raise SystemExit("Cần có lệnh openssl trong PATH để tạo chứng chỉ localhost.")

    with TemporaryDirectory(prefix=".localhost-tls-", dir=PROJECT_ROOT) as directory:
        work = Path(directory)
        pair = work / "certs"
        pair.mkdir(mode=0o700)
        configuration = work / "openssl.cnf"
        configuration.write_text(OPENSSL_CONFIG, encoding="ascii")
        key = pair / PRIVATE_KEY.name
        result = subprocess.run(
            [
                openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256", "-days", "365",
                "-config", str(configuration), "-keyout", str(key),
                "-out", str(pair / CERTIFICATE.name),
            ],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise SystemExit(f"OpenSSL không tạo được chứng chỉ.\n{result.stderr.strip()}")
        key.chmod(0o600)
        pair.rename(CERT_DIRECTORY)
    print("Đã tạo certs/localhost.pem và certs/localhost-key.pem.")


if __name__ == "__main__":
    generate_certificate()
