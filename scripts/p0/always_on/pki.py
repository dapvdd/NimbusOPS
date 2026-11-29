"""Offline-root PKI ceremony, server-cert issuance, and chain verification.

Hierarchy
---------
root CA  (self-signed, 3650 days, stays in root_dir)
  └─ issuing CA  (signed by root, 1095 days, lives in issuing_dir)
       └─ server leaf  (signed by issuing, 90 days, SAN IP:127.0.0.1)

No private-key bytes leave their home directory; return values carry only
public fingerprints and file paths.
"""
from __future__ import annotations

import datetime
import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from scripts.p0.always_on.common import utc_now

# ---------------------------------------------------------------------------
# Public result types
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VerificationResult:
    ok: bool
    reasons: tuple[str, ...]


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _new_ec_key() -> ec.EllipticCurvePrivateKey:
    return ec.generate_private_key(ec.SECP256R1())


def _save_key(key: ec.EllipticCurvePrivateKey, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )


def _load_key(path: Path) -> ec.EllipticCurvePrivateKey:
    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def _save_cert(cert: x509.Certificate, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _load_cert(path: Path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def _fingerprint(cert: x509.Certificate) -> str:
    return cert.fingerprint(hashes.SHA256()).hex()


def _build_root_cert(
    key: ec.EllipticCurvePrivateKey,
    now: datetime.datetime,
    valid_days: int = 3650,
) -> x509.Certificate:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NimbusOps Root CA")])
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=valid_days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(key, hashes.SHA256())
    )


def _build_issuing_cert(
    root_key: ec.EllipticCurvePrivateKey,
    root_cert: x509.Certificate,
    issuing_key: ec.EllipticCurvePrivateKey,
    now: datetime.datetime,
    valid_days: int = 1095,
) -> x509.Certificate:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "NimbusOps Issuing CA")])
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(root_cert.subject)
        .public_key(issuing_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=valid_days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(issuing_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(root_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=False,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(root_key, hashes.SHA256())
    )


def _build_server_cert(
    issuing_key: ec.EllipticCurvePrivateKey,
    issuing_cert: x509.Certificate,
    server_key: ec.EllipticCurvePrivateKey,
    now: datetime.datetime,
    valid_days: int = 90,
    san_ip: str = "127.0.0.1",
) -> x509.Certificate:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, san_ip)])
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(issuing_cert.subject)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=valid_days))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuing_key.public_key()),
            critical=False,
        )
        .add_extension(
            x509.SubjectAlternativeName(
                [x509.IPAddress(ipaddress.ip_address(san_ip))]
            ),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=False,
        )
        .sign(issuing_key, hashes.SHA256())
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def ceremony(root_dir: Path, issuing_dir: Path) -> dict[str, str]:
    """Run PKI ceremony or reload existing material — never regenerates if present.

    root_dir  : receives root.key + root.pem (offline root)
    issuing_dir : receives issuing.key + issuing.pem (online issuing CA)

    Returns public fingerprints and root-key path only; no key bytes.
    """
    root_key_path = root_dir / "root.key"
    root_cert_path = root_dir / "root.pem"
    issuing_key_path = issuing_dir / "issuing.key"
    issuing_cert_path = issuing_dir / "issuing.pem"

    # Idempotent: load existing material if already generated.
    if issuing_cert_path.exists() and issuing_key_path.exists():
        if not root_cert_path.exists():
            raise FileNotFoundError(
                f"Issuing material present but root cert missing: {root_cert_path}"
            )
        root_cert = _load_cert(root_cert_path)
        issuing_cert = _load_cert(issuing_cert_path)
        return {
            "root_fp": _fingerprint(root_cert),
            "issuing_fp": _fingerprint(issuing_cert),
            "root_key_path": str(root_key_path),
        }

    now = utc_now()
    root_key = _new_ec_key()
    root_cert = _build_root_cert(root_key, now)

    issuing_key = _new_ec_key()
    issuing_cert = _build_issuing_cert(root_key, root_cert, issuing_key, now)

    _save_key(root_key, root_key_path)
    _save_cert(root_cert, root_cert_path)
    _save_key(issuing_key, issuing_key_path)
    _save_cert(issuing_cert, issuing_cert_path)

    return {
        "root_fp": _fingerprint(root_cert),
        "issuing_fp": _fingerprint(issuing_cert),
        "root_key_path": str(root_key_path),
    }


def issue_server(
    issuing_dir: Path,
    out_dir: Path,
    valid_days: int = 90,
) -> dict[str, str]:
    """Issue a server leaf certificate signed by the issuing CA.

    issuing_dir : must contain issuing.key + issuing.pem
    out_dir     : receives server.key + server.pem

    Returns the server cert fingerprint only.
    """
    issuing_key = _load_key(issuing_dir / "issuing.key")
    issuing_cert = _load_cert(issuing_dir / "issuing.pem")

    server_key = _new_ec_key()
    now = utc_now()
    server_cert = _build_server_cert(issuing_key, issuing_cert, server_key, now, valid_days)

    _save_key(server_key, out_dir / "server.key")
    _save_cert(server_cert, out_dir / "server.pem")

    return {"server_fp": _fingerprint(server_cert)}


def build_bundle(old_ca: Path, issuing_ca: Path, out: Path) -> None:
    """Concatenate old CA then issuing CA into a PEM bundle — no private keys."""
    old_text = old_ca.read_text(encoding="utf-8")
    issuing_text = issuing_ca.read_text(encoding="utf-8")
    # Defensive: strip any private key blocks that should never be in a CA cert file
    for block in ("PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY"):
        if block in old_text or block in issuing_text:
            raise ValueError("CA path contains private key material")
    bundle = old_text.rstrip() + "\n" + issuing_text.rstrip() + "\n"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(bundle, encoding="utf-8")


def verify_chain(
    cert: Path,
    bundle: Path,
    san_ip: str = "127.0.0.1",
    now: Optional[datetime.datetime] = None,
    key: Optional[Path] = None,
) -> VerificationResult:
    """Verify a server certificate against a CA bundle.

    Checks:
    - At least one CA in the bundle issued and signed the certificate.
    - Certificate validity window contains *now* (UTC).
    - SAN contains the requested IP address.
    - If *key* is provided, the certificate public key matches the private key.

    No TLS settings are relaxed; this is strict cryptographic verification.
    """
    reasons: list[str] = []
    if now is None:
        now = utc_now()
    # Ensure tz-aware for comparison with cryptography's aware datetimes.
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)

    server_cert = _load_cert(cert)

    # --- Load CA bundle (may contain multiple PEM blocks) ---
    bundle_text = bundle.read_bytes()
    ca_certs: list[x509.Certificate] = []
    pem_blocks = re.findall(
        rb"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
        bundle_text,
        re.DOTALL,
    )
    for block in pem_blocks:
        try:
            ca_certs.append(x509.load_pem_x509_certificate(block))
        except Exception:
            pass

    # --- Check issuer / signature ---
    # verify_directly_issued_by handles algorithm negotiation automatically.
    issuer_found = False
    for ca in ca_certs:
        try:
            server_cert.verify_directly_issued_by(ca)
            issuer_found = True
            break
        except Exception:
            pass

    if not issuer_found:
        reasons.append("no trusted issuer found in bundle")

    # --- Validity window ---
    not_before = server_cert.not_valid_before_utc
    not_after = server_cert.not_valid_after_utc
    if now < not_before:
        reasons.append(f"certificate not yet valid (not_before={not_before.isoformat()})")
    if now > not_after:
        reasons.append(f"certificate expired (not_after={not_after.isoformat()})")

    # --- SAN IP check ---
    try:
        san_ext = server_cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        ip_sans = [str(ip) for ip in san_ext.value.get_values_for_type(x509.IPAddress)]
        if san_ip not in ip_sans:
            reasons.append(f"SAN IP {san_ip!r} not in certificate SANs {ip_sans}")
    except x509.ExtensionNotFound:
        reasons.append("certificate has no SubjectAlternativeName extension")

    # --- Key match ---
    if key is not None:
        try:
            private_key = _load_key(key)
            cert_pub = server_cert.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            priv_pub = private_key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            if cert_pub != priv_pub:
                reasons.append("private key does not match certificate public key")
        except Exception as exc:
            reasons.append(f"key verification error: {exc}")

    return VerificationResult(ok=len(reasons) == 0, reasons=tuple(reasons))


def days_remaining(cert: Path, now: Optional[datetime.datetime] = None) -> int:
    """Return the number of whole days until *cert* expires (may be negative)."""
    if now is None:
        now = utc_now()
    if now.tzinfo is None:
        now = now.replace(tzinfo=datetime.timezone.utc)
    server_cert = _load_cert(cert)
    delta = server_cert.not_valid_after_utc - now
    return delta.days
