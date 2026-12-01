"""Offline Self-Signed SSL Certificate Generator for LAN Mobile Camera (HTTPS).

Chrome Android requires a Secure Context (HTTPS) to open getUserMedia() camera on LAN IPs.
This module generates a local self-signed X.509 certificate with Subject Alternative Names
covering localhost, 127.0.0.1, and the machine's detected LAN IPv4 address — 100% offline.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import socket
from pathlib import Path
from typing import Tuple

from .config import BASE_DIR


def detect_lan_ip() -> str:
    """Detect the primary LAN IPv4 address without requiring internet connectivity."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                return ip
        finally:
            s.close()
    except Exception:
        pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass
    return "127.0.0.1"


def ensure_local_ssl_cert(cert_dir: Path | None = None, lan_ip: str | None = None) -> Tuple[Path, Path, str]:
    """Generate (or reuse) local cert.pem & key.pem with SAN for localhost + LAN IP."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    cdir = cert_dir or (BASE_DIR / "certs")
    cdir.mkdir(parents=True, exist_ok=True)
    cert_path = cdir / "local_lan_cert.pem"
    key_path = cdir / "local_lan_key.pem"
    ip_str = lan_ip or detect_lan_ip()

    # Regenerate if missing or if LAN IP changed
    ip_marker = cdir / "lan_ip.txt"
    if cert_path.exists() and key_path.exists() and ip_marker.exists():
        if ip_marker.read_text(encoding="utf-8").strip() == ip_str:
            return cert_path, key_path, ip_str

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Inventory & Archive Local LAN"),
        x509.NameAttribute(NameOID.COMMON_NAME, ip_str),
    ])
    now = dt.datetime.now(dt.timezone.utc)
    san_entries = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    try:
        lan_obj = ipaddress.ip_address(ip_str)
        if ip_str != "127.0.0.1":
            san_entries.append(x509.IPAddress(lan_obj))
    except ValueError:
        pass

    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san_entries), critical=False)
        .sign(key, hashes.SHA256())
    )

    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    ip_marker.write_text(ip_str, encoding="utf-8")
    return cert_path, key_path, ip_str


if __name__ == "__main__":
    cert_p, key_p, ip = ensure_local_ssl_cert()
    url = f"https://{ip}:8443"
    print("================================================================")
    print(f"  LAN HTTPS Ready for Android Mobile Camera Scanner!")
    print(f"  Mobile URL : {url}")
    print(f"  Local URL  : https://localhost:8443")
    print(f"  Cert File  : {cert_p}")
    print("================================================================")
