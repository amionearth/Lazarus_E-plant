"""TLS Certificate generation and LAN IP detection for SPROUT."""

from __future__ import annotations

import datetime
import ipaddress
import logging
import socket
import subprocess
from pathlib import Path

from sprout.core.paths import CERTS_DIR

logger = logging.getLogger("sprout.certs")


def detect_lan_ip() -> str:
    """Return the primary non-loopback LAN IPv4 address."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if not ipaddress.ip_address(ip).is_loopback:
            return ip
    except Exception:
        pass

    try:
        hostname = socket.gethostname()
        for addr in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = addr[4][0]
            obj = ipaddress.ip_address(ip)
            if not obj.is_loopback and obj.is_private:
                return ip
    except Exception:
        pass

    return "127.0.0.1"


def ensure_certificates(lan_ip: str | None = None) -> tuple[Path, Path]:
    """Ensure valid TLS certificates exist covering localhost and LAN IP."""
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    cert_file = CERTS_DIR / "sprout_server.crt"
    key_file = CERTS_DIR / "sprout_server.key"

    if cert_file.exists() and key_file.exists():
        return cert_file, key_file

    if not lan_ip:
        lan_ip = detect_lan_ip()

    # Try mkcert first if available on system
    try:
        subprocess.run(["mkcert", "-install"], check=True, capture_output=True)
        res = subprocess.run(
            ["mkcert", "-key-file", str(key_file), "-cert-file", str(cert_file), lan_ip, "localhost", "127.0.0.1"],
            check=True,
            capture_output=True,
        )
        if cert_file.exists() and key_file.exists():
            logger.info("Generated trusted TLS cert using mkcert for %s", lan_ip)
            return cert_file, key_file
    except Exception:
        pass

    # Fall back to cryptography self-signed cert
    logger.info("Generating self-signed certificate for %s and localhost...", lan_ip)
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, lan_ip),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Sprout Robot"),
    ])

    san_entries = [
        x509.DNSName("localhost"),
        x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
    ]
    try:
        san_entries.append(x509.IPAddress(ipaddress.ip_address(lan_ip)))
    except ValueError:
        san_entries.append(x509.DNSName(lan_ip))

    san = x509.SubjectAlternativeName(san_entries)
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(san, critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    logger.info("Self-signed TLS certificate written to %s and %s", cert_file, key_file)
    return cert_file, key_file
