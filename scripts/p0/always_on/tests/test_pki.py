"""Tests for scripts/p0/always_on/pki.py — Task 3 (TDD)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.p0.always_on.common import utc_now
from scripts.p0.always_on.pki import (
    build_bundle,
    ceremony,
    days_remaining,
    issue_server,
    verify_chain,
)


# ---------------------------------------------------------------------------
# Local test helper — not production code
# ---------------------------------------------------------------------------

def make_self_signed_fixture(out_path: Path, valid_days: int = 365) -> Path:
    """Create a minimal self-signed CA cert for test fixture purposes only."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import datetime

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fixture-ca")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=valid_days))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    out_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return out_path


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def material(tmp_path):
    root, pki = tmp_path / "root", tmp_path / "pki"
    ceremony(root, pki)
    issue_server(pki, tmp_path / "issued")
    old = make_self_signed_fixture(tmp_path / "old-ca.pem")  # local test helper, 365 days
    bundle = tmp_path / "bundle.pem"
    build_bundle(old, pki / "issuing.pem", bundle)
    return SimpleNamespace(
        root=root,
        pki=pki,
        cert=tmp_path / "issued" / "server.pem",
        bundle=bundle,
        other=make_self_signed_fixture(tmp_path / "other-ca.pem"),
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_chain_verifies_with_old_and_new_ca(material):
    assert verify_chain(material.cert, material.bundle).ok


def test_ca_and_server_certs_carry_key_identifiers(material):
    """Schannel/OpenSSL chain building needs SKI on CAs and AKI on leaves."""
    from cryptography import x509

    issuing = x509.load_pem_x509_certificate((material.pki / "issuing.pem").read_bytes())
    server = x509.load_pem_x509_certificate(material.cert.read_bytes())
    issuing.extensions.get_extension_for_class(x509.SubjectKeyIdentifier)
    issuing.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier)
    server.extensions.get_extension_for_class(x509.AuthorityKeyIdentifier)


def test_untrusted_ca_and_hostname_mismatch_rejected(tmp_path, material):
    untrusted = tmp_path / "untrusted.pem"
    untrusted.write_text(material.other.read_text())
    assert not verify_chain(material.cert, untrusted, san_ip="127.0.0.1").ok
    assert not verify_chain(material.cert, material.bundle, san_ip="127.0.0.2").ok


def test_bundle_contains_no_private_key(material):
    assert "PRIVATE KEY" not in material.bundle.read_text()


def test_root_key_stays_in_ceremony_dir(material):
    assert not (material.pki / "root.key").exists()
    assert (material.root / "root.key").exists()


def test_days_remaining_uses_utc(material):
    assert days_remaining(material.cert, now=utc_now()) in range(89, 91)


def test_ceremony_returns_fingerprints_not_key_bytes(tmp_path):
    result = ceremony(tmp_path / "root", tmp_path / "pki")
    assert "root_fp" in result and "issuing_fp" in result
    assert "root_key_path" in result
    for v in result.values():
        assert "PRIVATE KEY" not in v
        assert "BEGIN" not in v or "CERTIFICATE" not in v  # no PEM cert blocks either


def test_ceremony_idempotent_no_new_ca(tmp_path):
    root, pki = tmp_path / "root", tmp_path / "pki"
    r1 = ceremony(root, pki)
    r2 = ceremony(root, pki)
    # Second call must not regenerate — same fingerprints
    assert r1["issuing_fp"] == r2["issuing_fp"]


def test_server_cert_has_correct_san(material):
    from cryptography import x509
    cert = x509.load_pem_x509_certificate(material.cert.read_bytes())
    sans = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
    ips = [str(ip) for ip in sans.value.get_values_for_type(x509.IPAddress)]
    assert "127.0.0.1" in ips


def test_key_match_verification(material):
    from scripts.p0.always_on.pki import issue_server
    issued_dir = material.pki.parent / "issued"
    key_path = issued_dir / "server.key"
    # Correct key → ok
    result = verify_chain(material.cert, material.bundle, key=key_path)
    assert result.ok
    # Wrong key (new one) → not ok
    wrong_dir = material.pki.parent / "wrong"
    issue_server(material.pki, wrong_dir)
    wrong_key = wrong_dir / "server.key"
    result_bad = verify_chain(material.cert, material.bundle, key=wrong_key)
    assert not result_bad.ok


def test_verify_chain_returns_reasons_on_failure(material):
    result = verify_chain(material.cert, material.bundle, san_ip="10.0.0.1")
    assert not result.ok
    assert len(result.reasons) > 0
