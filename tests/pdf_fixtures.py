"""In-process test CA and signed PDFs. No real Aadhaar, no network."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import pikepdf
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.sign.signers import PdfSignatureMetadata, SimpleSigner, sign_pdf

PASSWORD = "secret"


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def make_ca_and_leaf(
    tmp: Path,
    *,
    leaf_not_before: datetime | None = None,
    leaf_not_after: datetime | None = None,
    leaf_cn: str = "Test Signer",
) -> tuple[Path, Path, Path]:
    """Write a test root CA and a signing leaf into `tmp`.

    Pass `leaf_not_before`/`leaf_not_after` to make an already-expired (or
    not-yet-valid) signer certificate; the CA stays valid either way.
    """
    now = datetime.now(timezone.utc)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(_name("Test Root CA"))
        .issuer_name(_name("Test Root CA"))
        .public_key(ca_key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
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
        .sign(ca_key, hashes.SHA256())
    )
    leaf = (
        x509.CertificateBuilder()
        .subject_name(_name(leaf_cn))
        .issuer_name(ca_cert.subject)
        .public_key(leaf_key.public_key())
        .serial_number(2)
        .not_valid_before(leaf_not_before or now - timedelta(days=1))
        .not_valid_after(leaf_not_after or now + timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=True,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    ca_path = tmp / "CCAIndia2022.cer"
    leaf_cert = tmp / "leaf.crt"
    leaf_key_path = tmp / "leaf.key"
    ca_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    leaf_cert.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    leaf_key_path.write_bytes(
        leaf_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    return ca_path, leaf_cert, leaf_key_path


def _key_usage(*, ca: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=not ca,
        content_commitment=not ca,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=ca,
        crl_sign=ca,
        encipher_only=False,
        decipher_only=False,
    )


def _cert(subject, issuer, public_key, signing_key, serial, not_before, not_after, *, ca: bool):
    return (
        x509.CertificateBuilder()
        .subject_name(_name(subject))
        .issuer_name(_name(issuer))
        .public_key(public_key)
        .serial_number(serial)
        .not_valid_before(not_before)
        .not_valid_after(not_after)
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
        .add_extension(_key_usage(ca=ca), critical=True)
        .sign(signing_key, hashes.SHA256())
    )


def make_chain(
    tmp: Path,
    *,
    root_name: str = "Test Root CA",
    sub_validity: tuple[datetime, datetime] | None = None,
    leaf_validity: tuple[datetime, datetime] | None = None,
) -> tuple[Path, Path, Path, Path]:
    """Root -> sub-CA -> signer, like UIDAI's real chain (CCA -> sub-CA -> DS).

    Returns (root_path, sub_path, leaf_cert, leaf_key). The root is written as
    CCAIndia2022.cer so load_trust_roots() picks it up when CERTS_DIR is `tmp`.
    Each validity is (not_before, not_after); the default is valid now.
    """
    now = datetime.now(timezone.utc)
    default = (now - timedelta(days=1), now + timedelta(days=30))
    root_key, sub_key, leaf_key = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(3))
    root = _cert(root_name, root_name, root_key.public_key(), root_key, 1, now - timedelta(days=60), now + timedelta(days=60), ca=True)
    sub = _cert("Test Sub CA", root_name, sub_key.public_key(), root_key, 2, *(sub_validity or default), ca=True)
    leaf = _cert("Test Signer", "Test Sub CA", leaf_key.public_key(), sub_key, 3, *(leaf_validity or default), ca=False)
    paths = (tmp / "CCAIndia2022.cer", tmp / "sub.crt", tmp / "leaf.crt", tmp / "leaf.key")
    for path, cert in zip(paths[:3], (root, sub, leaf)):
        path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    paths[3].write_bytes(
        leaf_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        )
    )
    return paths


def sign_with_chain(raw: bytes, leaf_cert: Path, leaf_key: Path, chain: tuple[Path, ...]) -> bytes:
    signer = SimpleSigner.load(str(leaf_key), str(leaf_cert), ca_chain_files=tuple(str(c) for c in chain))
    writer = IncrementalPdfFileWriter(BytesIO(raw))
    out = sign_pdf(writer, PdfSignatureMetadata(field_name="Sig1"), signer)
    return out.getvalue() if hasattr(out, "getvalue") else out.read()


def blank_pdf_bytes() -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(200, 200))
    buf = BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def sign_pdf_bytes(raw: bytes, leaf_cert: Path, leaf_key: Path, ca_path: Path) -> bytes:
    signer = SimpleSigner.load(str(leaf_key), str(leaf_cert), ca_chain_files=(str(ca_path),))
    writer = IncrementalPdfFileWriter(BytesIO(raw))
    out = sign_pdf(writer, PdfSignatureMetadata(field_name="Sig1"), signer)
    return out.getvalue() if hasattr(out, "getvalue") else out.read()


def encrypt_pdf_bytes(raw: bytes, password: str = PASSWORD) -> bytes:
    buf = BytesIO()
    pikepdf.open(BytesIO(raw)).save(
        buf,
        encryption=pikepdf.Encryption(owner=password, user=password, R=6),
    )
    return buf.getvalue()


def tamper(raw: bytes) -> bytes:
    """Keep the PDF parseable but change signed page geometry."""
    match = re.search(rb"/MediaBox\s*\[[^\]]*\]", raw)
    if not match:
        raise RuntimeError("cannot locate MediaBox to tamper")
    old = match.group(0)
    new = old.replace(b"200", b"201", 1)
    if new == old:
        new = old[:-1] + b"1]"
    return raw[: match.start()] + new + raw[match.end() :]


class TestPKI:
    """A root CA kept in memory, for timestamp, revocation and UIDAI cases.

    The root is valid from 60 days ago (so a 10-day-old timestamp still sits
    inside its validity) and is written as CCAIndia2022.cer in `tmp`, so
    load_trust_roots() picks it up when CERTS_DIR is `tmp`.
    """

    __test__ = False  # not a unittest case

    def __init__(
        self,
        tmp: Path,
        *,
        root_name: str = "Test Root CA",
        write_root: bool = True,
        root_file: str = "CCAIndia2022.cer",
        root_validity: tuple[datetime, datetime] | None = None,
    ):
        self.now = datetime.now(timezone.utc)
        self.root_name = root_name
        self.root_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        not_before, not_after = root_validity or (self.now - timedelta(days=60), self.now + timedelta(days=60))
        self.root = _cert(root_name, root_name, self.root_key.public_key(), self.root_key, 1, not_before, not_after, ca=True)
        self._serial = 100
        if write_root:
            (tmp / root_file).write_bytes(self.root.public_bytes(serialization.Encoding.PEM))

    def _next_serial(self) -> int:
        self._serial += 1
        return self._serial

    def issue(self, cn: str, *, org: str | None = None, validity=None, time_stamping: bool = False):
        """A leaf signed by the root: (cryptography cert, private key)."""
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        not_before, not_after = validity or (self.now - timedelta(days=30), self.now + timedelta(days=30))
        attrs = [x509.NameAttribute(NameOID.COMMON_NAME, cn)]
        if org:
            attrs.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, org))
        builder = (
            x509.CertificateBuilder()
            .subject_name(x509.Name(attrs))
            .issuer_name(_name(self.root_name))
            .public_key(key.public_key())
            .serial_number(self._next_serial())
            .not_valid_before(not_before)
            .not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(_key_usage(ca=False), critical=True)
        )
        if time_stamping:
            builder = builder.add_extension(
                x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.TIME_STAMPING]), critical=True
            )
        return builder.sign(self.root_key, hashes.SHA256()), key

    def crl(self, *, revoked=(), this_update=None, next_update=None, revoked_at=None) -> bytes:
        """A DER CRL from the root. `revoked` holds certificates to list,
        revoked at `revoked_at` (default: this_update)."""
        this_update = this_update or self.now - timedelta(hours=1)
        next_update = next_update or self.now + timedelta(days=7)
        builder = (
            x509.CertificateRevocationListBuilder()
            .issuer_name(_name(self.root_name))
            .last_update(this_update)
            .next_update(next_update)
        )
        for cert in revoked:
            builder = builder.add_revoked_certificate(
                x509.RevokedCertificateBuilder()
                .serial_number(cert.serial_number)
                .revocation_date(revoked_at or this_update)
                .build()
            )
        return builder.sign(self.root_key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)

    def timestamper(self, tsa_cert, tsa_key, *, at: datetime):
        from pyhanko.sign.timestamps.dummy_client import DummyTimeStamper
        from pyhanko_certvalidator.registry import SimpleCertificateStore

        return DummyTimeStamper(
            tsa_cert=_asn1_cert(tsa_cert),
            tsa_key=_asn1_key(tsa_key),
            certs_to_embed=SimpleCertificateStore.from_certs([_asn1_cert(self.root)]),
            fixed_dt=at,
        )

    def sign(self, raw: bytes, cert, key, *, field_name: str = "Sig1", timestamper=None, meta=None) -> bytes:
        from pyhanko_certvalidator.registry import SimpleCertificateStore

        signer = SimpleSigner(
            signing_cert=_asn1_cert(cert),
            signing_key=_asn1_key(key),
            cert_registry=SimpleCertificateStore.from_certs([_asn1_cert(self.root)]),
        )
        writer = IncrementalPdfFileWriter(BytesIO(raw))
        meta = meta or PdfSignatureMetadata(field_name=field_name)
        out = sign_pdf(writer, meta, signer, timestamper=timestamper)
        return out.getvalue() if hasattr(out, "getvalue") else out.read()

    def sign_with_adobe_revinfo(self, raw: bytes, cert, key, crls: list[bytes]) -> bytes:
        """Sign with the CRLs in Adobe's revocation-info-archival attribute."""
        from asn1crypto import crl as asn1_crl
        from pyhanko_certvalidator import ValidationContext

        vc = ValidationContext(
            trust_roots=[_asn1_cert(self.root)],
            crls=[asn1_crl.CertificateList.load(c) for c in crls],
            allow_fetching=False,
        )
        meta = PdfSignatureMetadata(field_name="Sig1", embed_validation_info=True, validation_context=vc)
        return self.sign(raw, cert, key, meta=meta)

    def add_document_timestamp(self, signed: bytes, tsa_cert, tsa_key) -> bytes:
        """Append a /DocTimeStamp (not a /Sig) as an incremental update."""
        from pyhanko.sign.signers.pdf_signer import PdfTimeStamper

        stamper = PdfTimeStamper(self.timestamper(tsa_cert, tsa_key, at=self.now))
        out = stamper.timestamp_pdf(IncrementalPdfFileWriter(BytesIO(signed)), md_algorithm="sha256")
        return out.getvalue() if hasattr(out, "getvalue") else out.read()


def _asn1_cert(cert):
    from asn1crypto import x509 as asn1_x509

    return asn1_x509.Certificate.load(cert.public_bytes(serialization.Encoding.DER))


def _asn1_key(key):
    from asn1crypto import keys as asn1_keys

    return asn1_keys.PrivateKeyInfo.load(
        key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )


def add_dss_crls(signed: bytes, crls: list[bytes]) -> bytes:
    """Append a DSS holding `crls` as an incremental update (no re-signing)."""
    from asn1crypto import crl as asn1_crl
    from pyhanko.sign.validation.dss import DocumentSecurityStore

    buf = BytesIO(signed)
    DocumentSecurityStore.add_dss(
        buf, None, crls=[asn1_crl.CertificateList.load(c) for c in crls], embed_roots=False
    )
    return buf.getvalue()
