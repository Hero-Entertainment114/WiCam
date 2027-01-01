"""TLS with exact certificate pinning for WiCam peers using self-signed certificates."""
from __future__ import annotations

import datetime
import hashlib
import http.client
import ipaddress
import os
import ssl
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional

_opener: Optional[urllib.request.OpenerDirector] = None
pinned: bytes = b""


def code_for(der: bytes) -> str:
    digest = hashlib.sha256(der).hexdigest().upper()[:16]
    return "-".join(digest[i:i + 4] for i in range(0, 16, 4))


def fetch_cert(url: str, timeout: float = 6.0) -> bytes:
    parts = urllib.parse.urlsplit(url)
    pem = ssl.get_server_certificate((parts.hostname, parts.port or 443), timeout=timeout)
    return ssl.PEM_cert_to_DER_cert(pem)


def pin(der: bytes) -> None:
    """From now on only this exact certificate is accepted. No proxy is ever used."""
    global _opener, pinned
    pinned = der
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # exact leaf-certificate pinning is enforced below

    class Pinned(http.client.HTTPSConnection):
        def connect(self) -> None:
            super().connect()
            if self.sock.getpeercert(binary_form=True) != der:  # checked before any request is sent
                self.close()
                raise ssl.SSLError("Chứng chỉ của thiết bị đã thay đổi. Hãy ghép đôi lại.")

    class Handler(urllib.request.HTTPSHandler):
        def https_open(self, request):
            return self.do_open(Pinned, request, context=context)

    _opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), Handler())



def load_certificate_der(folder: Path | None = None) -> bytes:
    """Read this sender instance's certificate bytes for per-session challenges."""
    folder = folder or Path.home() / ".wicam-tls"
    cert_path = folder / "cert.pem"
    if not cert_path.is_file():
        raise RuntimeError("Không tìm thấy chứng chỉ TLS của WiCam.")
    return ssl.PEM_cert_to_DER_cert(cert_path.read_text(encoding="ascii"))

def open(request: Any, timeout: float) -> Any:  # noqa: A001
    if _opener is None:
        raise RuntimeError("Chưa xác minh chứng chỉ của thiết bị.")
    return _opener.open(request, timeout=timeout)


def server_context(folder: Path | None = None) -> tuple[ssl.SSLContext, str]:
    """Create (once) this computer's key and certificate. Returns its TLS context and fingerprint."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
    except ModuleNotFoundError as error:
        if error.name == "cryptography" or (error.name or "").startswith("cryptography."):
            raise RuntimeError(
                "Thiếu thư viện cryptography nên WiCam chưa thể tạo chứng chỉ TLS để phát từ Windows. "
                "Hãy chạy windows/install.bat hoặc cài bằng lệnh: "
                f'"{sys.executable}" -m pip install "cryptography>=42"'
            ) from error
        raise

    folder = folder or Path.home() / ".wicam-tls"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    cert_path, key_path = folder / "cert.pem", folder / "key.pem"
    if not (cert_path.exists() and key_path.exists()):
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "WiCam")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=3650))
                .add_extension(x509.SubjectAlternativeName(
                    [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
                .sign(key, hashes.SHA256()))
        descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as output:
            output.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_path, key_path)
    return context, code_for(ssl.PEM_cert_to_DER_cert(cert_path.read_text()))
