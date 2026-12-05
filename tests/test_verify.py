"""Core validation tests using an in-process CA (no real Aadhaar, no network)."""

from __future__ import annotations

import sys
import tempfile
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest import mock

from support import REPO_ROOT

APP = str(REPO_ROOT / "app")
if APP not in sys.path:
    sys.path.insert(0, APP)

import verify  # noqa: E402

from pdf_fixtures import (  # noqa: E402
    PASSWORD,
    blank_pdf_bytes,
    encrypt_pdf_bytes,
    make_ca_and_leaf,
    make_chain,
    sign_pdf_bytes,
    sign_with_chain,
    tamper,
    TestPKI,
    add_dss_crls,
)


class VerifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name)
        cls.ca, cls.leaf_cert, cls.leaf_key = make_ca_and_leaf(cls.root)
        cls.unsigned = blank_pdf_bytes()
        cls.signed = sign_pdf_bytes(cls.unsigned, cls.leaf_cert, cls.leaf_key, cls.ca)
        cls.encrypted = encrypt_pdf_bytes(cls.signed, PASSWORD)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_valid_signature_with_test_root(self) -> None:
        with mock.patch.object(verify, "CERTS_DIR", self.root):
            result = verify.validate_uploaded_bytes(self.signed, None)
        self.assertTrue(result["valid"])
        self.assertTrue(result["reports"][0]["valid"])

    def test_tampered_bytes_are_invalid(self) -> None:
        with mock.patch.object(verify, "CERTS_DIR", self.root):
            result = verify.validate_uploaded_bytes(tamper(self.signed), None)
        self.assertFalse(result["valid"])

    def test_valid_has_no_failure_reason_and_names_anchor(self) -> None:
        with mock.patch.object(verify, "CERTS_DIR", self.root):
            report = verify.validate_uploaded_bytes(self.signed, None)["reports"][0]
        self.assertIsNone(report["failureReason"])
        self.assertIn("Test Root CA", report["trustAnchor"])

    def test_tampered_reason(self) -> None:
        with mock.patch.object(verify, "CERTS_DIR", self.root):
            result = verify.validate_uploaded_bytes(tamper(self.signed), None)
        self.assertEqual(result["reports"][0]["failureReason"], "document changed after signing")
        self.assertEqual(result["widgets"][0]["failureReason"], "document changed after signing")

    def test_untrusted_chain_reason_and_no_anchor(self) -> None:
        # Validate against a different root: the signer chains to nothing bundled.
        other = self.root / "other-root"
        other.mkdir(exist_ok=True)
        make_ca_and_leaf(other)
        with mock.patch.object(verify, "CERTS_DIR", other):
            result = verify.validate_uploaded_bytes(self.signed, None)
        report = result["reports"][0]
        self.assertFalse(result["valid"])
        self.assertTrue(report["integrityIntact"])
        # Same subject name, different key: a path is built but cannot validate.
        self.assertEqual(report["failureReason"], "certificate chain could not be validated")
        self.assertIsNone(report["trustAnchor"])

    def test_expired_signer_reason_has_date(self) -> None:
        now = datetime.now(timezone.utc)
        expired_dir = self.root / "expired"
        expired_dir.mkdir(exist_ok=True)
        not_after = now - timedelta(days=2)
        ca, leaf_cert, leaf_key = make_ca_and_leaf(
            expired_dir, leaf_not_before=now - timedelta(days=30), leaf_not_after=not_after
        )
        signed = sign_pdf_bytes(blank_pdf_bytes(), leaf_cert, leaf_key, ca)
        with mock.patch.object(verify, "CERTS_DIR", expired_dir):
            result = verify.validate_uploaded_bytes(signed, None)
        report = result["reports"][0]
        self.assertFalse(result["valid"])
        self.assertTrue(report["integrityIntact"])
        self.assertEqual(
            report["failureReason"],
            f"signer certificate expired ({not_after.astimezone().date().isoformat()})",
        )
        self.assertIn("Test Root CA", report["trustAnchor"])

    def _chain_report(self, label: str, **chain_kwargs) -> dict:
        d = self.root / label
        d.mkdir(exist_ok=True)
        root, sub, leaf, key = make_chain(d, **chain_kwargs)
        signed = sign_with_chain(blank_pdf_bytes(), leaf, key, (sub, root))
        with mock.patch.object(verify, "CERTS_DIR", d):
            result = verify.validate_uploaded_bytes(signed, None)
        report = result["reports"][0]
        self.assertTrue(report["integrityIntact"], label)
        return report

    def test_chain_all_valid(self) -> None:
        report = self._chain_report("chain-ok")
        self.assertTrue(report["valid"])
        self.assertIsNone(report["failureReason"])

    def test_expired_sub_ca_is_not_reported_as_no_chain(self) -> None:
        now = datetime.now(timezone.utc)
        sub_end = now - timedelta(days=3)
        report = self._chain_report("sub-expired", sub_validity=(now - timedelta(days=40), sub_end))
        self.assertEqual(report["failureReason"], f"a certificate in the chain expired ({sub_end.astimezone().date().isoformat()})")
        self.assertIn("Test Root CA", report["trustAnchor"])

    def test_signer_expiry_wins_over_expired_sub_ca(self) -> None:
        now = datetime.now(timezone.utc)
        leaf_end = now - timedelta(days=2)
        report = self._chain_report(
            "both-expired",
            sub_validity=(now - timedelta(days=40), now - timedelta(days=3)),
            leaf_validity=(now - timedelta(days=30), leaf_end),
        )
        self.assertEqual(report["failureReason"], f"signer certificate expired ({leaf_end.astimezone().date().isoformat()})")

    def test_not_yet_valid_signer(self) -> None:
        now = datetime.now(timezone.utc)
        report = self._chain_report("future", leaf_validity=(now + timedelta(days=2), now + timedelta(days=30)))
        self.assertEqual(report["failureReason"], "signer certificate not yet valid")

    def test_root_with_different_name_is_no_chain(self) -> None:
        # Signed under "Test Root CA"; the only bundled root has another name.
        d = self.root / "other-name"
        d.mkdir(exist_ok=True)
        root, sub, leaf, key = make_chain(d)
        signed = sign_with_chain(blank_pdf_bytes(), leaf, key, (sub, root))
        trust = self.root / "other-name-trust"
        trust.mkdir(exist_ok=True)
        make_chain(trust, root_name="Some Other Root")
        with mock.patch.object(verify, "CERTS_DIR", trust):
            report = verify.validate_uploaded_bytes(signed, None)["reports"][0]
        self.assertEqual(report["failureReason"], "certificate does not chain to a bundled CCA India root")
        self.assertIsNone(report["trustAnchor"])

    def test_preview_with_inherited_media_box(self) -> None:
        # /MediaBox on the Pages node instead of the page (allowed by the spec);
        # this used to raise KeyError('/MediaBox') and fail the preview.
        import pikepdf
        from io import BytesIO

        pdf = pikepdf.open(BytesIO(blank_pdf_bytes()))
        pdf.Root.Pages.MediaBox = pikepdf.Array([0, 0, 300, 400])
        del pdf.pages[0].obj["/MediaBox"]
        buf = BytesIO()
        pdf.save(buf)
        signed = sign_pdf_bytes(buf.getvalue(), self.leaf_cert, self.leaf_key, self.ca)
        widget = verify.preview_pdf_bytes(signed, None)["widgets"][0]
        self.assertEqual(widget["mediaBox"], [0.0, 0.0, 300.0, 400.0])

    def test_signer_cn_with_comma_is_read_from_the_certificate(self) -> None:
        d = self.root / "comma-cn"
        d.mkdir(exist_ok=True)
        ca, leaf, key = make_ca_and_leaf(d, leaf_cn="Doe, John")
        signed = sign_pdf_bytes(blank_pdf_bytes(), leaf, key, ca)
        with mock.patch.object(verify, "CERTS_DIR", d):
            result = verify.validate_uploaded_bytes(signed, None)
        self.assertEqual(result["reports"][0]["signerCn"], "Doe, John")
        self.assertEqual(result["widgets"][0]["signerCn"], "Doe, John")

    def test_missing_password(self) -> None:
        with self.assertRaises(ValueError) as cm:
            verify.preview_pdf_bytes(self.encrypted, None)
        self.assertIn("password-protected", str(cm.exception))

    def test_owner_password_only_needs_no_password(self) -> None:
        # Encrypted for permissions only (empty open password): the viewer
        # doesn't show a password field, so the server must open it without one.
        import pikepdf
        from io import BytesIO

        buf = BytesIO()
        pikepdf.open(BytesIO(self.signed)).save(buf, encryption=pikepdf.Encryption(owner="owner-only", user="", R=6))
        widgets = verify.preview_pdf_bytes(buf.getvalue(), None)["widgets"]
        self.assertEqual(len(widgets), 1)
        # A typed (unneeded) password must not turn into "Incorrect password":
        # pikepdf ignores it, and pyHanko must agree.
        for typed in ("", "junk", "owner-only"):
            with self.subTest(typed=typed):
                self.assertEqual(len(verify.preview_pdf_bytes(buf.getvalue(), typed)["widgets"]), 1)

    def test_real_user_password_still_enforced(self) -> None:
        for typed, message in ((None, "password-protected"), ("", "password-protected"), ("wrong", "Incorrect password")):
            with self.subTest(typed=typed):
                with self.assertRaises(ValueError) as cm:
                    verify.preview_pdf_bytes(self.encrypted, typed)
                self.assertIn(message, str(cm.exception))
        self.assertEqual(len(verify.preview_pdf_bytes(self.encrypted, PASSWORD)["widgets"]), 1)

    def test_not_a_pdf_gives_a_plain_message(self) -> None:
        # qpdf's raw message names internal objects; users get a plain sentence.
        for junk in (b"this is not a pdf at all\n", b"%PDF-1.7\ngarbage"):
            with self.subTest(junk=junk[:10]):
                with self.assertRaises(ValueError) as cm:
                    verify.preview_pdf_bytes(junk, None)
                self.assertEqual(str(cm.exception), verify.NOT_A_PDF)
                self.assertNotIn("0x", str(cm.exception))

    def test_wrong_password(self) -> None:
        with self.assertRaises(ValueError) as cm:
            verify.preview_pdf_bytes(self.encrypted, "nope")
        self.assertIn("Incorrect password", str(cm.exception))

    def test_no_signature(self) -> None:
        with mock.patch.object(verify, "CERTS_DIR", self.root):
            with self.assertRaises(ValueError) as cm:
                verify.validate_uploaded_bytes(self.unsigned, None)
        self.assertIn("No digital signature", str(cm.exception))

    def test_missing_cca_files(self) -> None:
        empty = self.root / "empty"
        empty.mkdir(exist_ok=True)
        with mock.patch.object(verify, "CERTS_DIR", empty):
            with self.assertRaises(FileNotFoundError):
                verify.load_trust_roots()


def _stub(**overrides):
    base = dict(
        bottom_line=False, intact=True, valid=True, docmdp_ok=True, trust_problem_indic=None,
        validation_path=object(), validation_time=None, signing_cert=None,
        timestamp_validity=None, seed_value_ok=True,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


class TrustAndTimeTests(unittest.TestCase):
    """Timestamp rescue, embedded revocation data, the UIDAI hint and mixed results."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)
        cls.pki = TestPKI(cls.dir)
        now = cls.pki.now
        cls.expired = (now - timedelta(days=30), now - timedelta(days=2))
        cls.expired_leaf, cls.expired_key = cls.pki.issue("Test Signer", validity=cls.expired)
        cls.tsa, cls.tsa_key = cls.pki.issue("Test TSA", time_stamping=True)
        cls.good_leaf, cls.good_key = cls.pki.issue("Good Signer")
        cls.good_signed = cls.pki.sign(blank_pdf_bytes(), cls.good_leaf, cls.good_key)
        other_dir = cls.dir / "other"
        other_dir.mkdir()
        cls.other = TestPKI(other_dir, root_name="Other Root", write_root=False)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def _validate(self, pdf: bytes) -> dict:
        with mock.patch.object(verify, "CERTS_DIR", self.dir):
            return verify.validate_uploaded_bytes(pdf, None)

    def _report(self, pdf: bytes) -> dict:
        return self._validate(pdf)["reports"][0]

    def _expired_with_timestamp(self, timestamper) -> bytes:
        return self.pki.sign(blank_pdf_bytes(), self.expired_leaf, self.expired_key, timestamper=timestamper)

    def _expiry(self) -> str:
        return f"signer certificate expired ({self.expired[1].astimezone().date().isoformat()})"

    def test_trusted_timestamp_rescues_expired_signer(self) -> None:
        at = self.pki.now - timedelta(days=10)
        report = self._report(self._expired_with_timestamp(self.pki.timestamper(self.tsa, self.tsa_key, at=at)))
        self.assertTrue(report["valid"])
        self.assertIsNone(report["failureReason"])
        self.assertEqual(report["timeSource"], "timestamp")
        self.assertEqual(report["timestampAuthority"], "Test TSA")
        self.assertIsNotNone(report["checkedAsOf"])

    def test_no_timestamp_stays_expired(self) -> None:
        # Every e-Aadhaar: no timestamp, so checked as of now, exactly as before.
        report = self._report(self.pki.sign(blank_pdf_bytes(), self.expired_leaf, self.expired_key))
        self.assertFalse(report["valid"])
        self.assertEqual(report["failureReason"], self._expiry())
        self.assertEqual(report["timeSource"], "current time")

    def test_untrusted_timestamp_does_not_rescue(self) -> None:
        tsa, key = self.other.issue("Other TSA", time_stamping=True)
        stamper = self.other.timestamper(tsa, key, at=self.pki.now - timedelta(days=10))
        report = self._report(self._expired_with_timestamp(stamper))
        self.assertFalse(report["valid"])
        self.assertEqual(report["failureReason"], f"{self._expiry()}; {verify.UNTRUSTED_TIMESTAMP_NOTE}")

    def test_timestamp_after_expiry_does_not_rescue(self) -> None:
        stamper = self.pki.timestamper(self.tsa, self.tsa_key, at=self.pki.now - timedelta(days=1))
        report = self._report(self._expired_with_timestamp(stamper))
        self.assertFalse(report["valid"])
        self.assertEqual(report["failureReason"], self._expiry())

    def test_revocation_not_checked_without_embedded_data(self) -> None:
        self.assertEqual(self._report(self.good_signed)["revocation"], "not-checked")

    def test_embedded_crl_checked(self) -> None:
        report = self._report(add_dss_crls(self.good_signed, [self.pki.crl()]))
        self.assertTrue(report["valid"])
        self.assertEqual(report["revocation"], "embedded")

    def test_embedded_crl_revoked_is_invalid(self) -> None:
        result = self._validate(add_dss_crls(self.good_signed, [self.pki.crl(revoked=[self.good_leaf])]))
        self.assertFalse(result["valid"])
        self.assertFalse(result["widgets"][0]["valid"])
        self.assertEqual(result["reports"][0]["failureReason"], "signer certificate revoked")
        self.assertEqual(result["reports"][0]["revocation"], "revoked")

    def test_stale_embedded_crl_never_flips_a_valid_verdict(self) -> None:
        now = self.pki.now
        stale = self.pki.crl(this_update=now - timedelta(days=20), next_update=now - timedelta(days=10))
        report = self._report(add_dss_crls(self.good_signed, [stale]))
        self.assertTrue(report["valid"])
        self.assertEqual(report["revocation"], "embedded-unusable")

    def test_uidai_hint_for_trusted_expired_uidai_signer(self) -> None:
        leaf, key = self.pki.issue(
            "DS Unique Identification Authority of India 06",
            org="UNIQUE IDENTIFICATION AUTHORITY OF INDIA",
            validity=self.expired,
        )
        result = self._validate(self.pki.sign(blank_pdf_bytes(), leaf, key))
        self.assertEqual(result["reports"][0]["hint"], verify.UIDAI_HINT)
        self.assertEqual(result["widgets"][0]["hint"], verify.UIDAI_HINT)

    def test_no_uidai_hint_for_lookalike_or_other_reasons(self) -> None:
        # Same name, but the chain goes to a root we don't bundle.
        leaf, key = self.other.issue("DS Unique Identification Authority of India 06", validity=self.expired)
        self.assertIsNone(self._report(self.other.sign(blank_pdf_bytes(), leaf, key))["hint"])
        # Genuine-looking UIDAI signer, but the file was changed: no hint.
        leaf, key = self.pki.issue("DS Unique Identification Authority of India 06", validity=self.expired)
        self.assertIsNone(self._report(tamper(self.pki.sign(blank_pdf_bytes(), leaf, key)))["hint"])
        # A non-UIDAI expired signer: no hint.
        self.assertIsNone(self._report(self.pki.sign(blank_pdf_bytes(), self.expired_leaf, self.expired_key))["hint"])

    def test_mixed_results_are_per_signature(self) -> None:
        first = self.pki.sign(blank_pdf_bytes(), self.good_leaf, self.good_key, field_name="Sig1")
        leaf, key = self.other.issue("Other Signer")
        result = self._validate(self.other.sign(first, leaf, key, field_name="Sig2"))
        self.assertFalse(result["valid"])
        self.assertEqual([w["valid"] for w in result["widgets"]], [True, False])
        self.assertIsNone(result["reports"][0]["failureReason"])
        self.assertEqual(result["reports"][1]["failureReason"], verify.NO_CHAIN_REASON)


class ReviewRoundOneTests(unittest.TestCase):
    """Regressions from the PR #8 review (expired roots, forged UIDAI, revocation rules)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.now = datetime.now(timezone.utc)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _validate(self, pdf: bytes) -> dict:
        with mock.patch.object(verify, "CERTS_DIR", self.dir):
            return verify.validate_uploaded_bytes(pdf, None)

    def test_expired_root_never_validates_now(self) -> None:
        # The root expired yesterday; the leaf is still in date. pyHanko does
        # not check a plain root's dates, so this used to come back VALID.
        old = TestPKI(self.dir, root_validity=(self.now - timedelta(days=60), self.now - timedelta(days=1)))
        leaf, key = old.issue("Test Signer", validity=(self.now - timedelta(days=30), self.now + timedelta(days=30)))
        report = self._validate(old.sign(blank_pdf_bytes(), leaf, key))["reports"][0]
        self.assertFalse(report["valid"])
        self.assertTrue(report["failureReason"].startswith("a certificate in the chain expired"))

    def test_expired_root_with_trusted_timestamp_from_current_root(self) -> None:
        old = TestPKI(
            self.dir, root_file="CCAIndia2014.cer",
            root_validity=(self.now - timedelta(days=60), self.now - timedelta(days=5)),
        )
        current = TestPKI(self.dir, root_name="Current Root")
        leaf, key = old.issue("Test Signer", validity=(self.now - timedelta(days=50), self.now - timedelta(days=6)))
        tsa, tsa_key = current.issue("Test TSA", time_stamping=True)
        stamper = current.timestamper(tsa, tsa_key, at=self.now - timedelta(days=20))
        report = self._validate(old.sign(blank_pdf_bytes(), leaf, key, timestamper=stamper))["reports"][0]
        self.assertTrue(report["valid"])
        self.assertEqual(report["timeSource"], "timestamp")

    def test_forged_uidai_certificate_gets_no_hint_or_anchor(self) -> None:
        TestPKI(self.dir)  # the bundled root, "Test Root CA"
        # Same issuer *name*, different key: a forgery, and expired.
        forger = TestPKI(self.dir / "x" if (self.dir / "x").mkdir() is None else self.dir, write_root=False)
        leaf, key = forger.issue(
            "DS Unique Identification Authority of India 06",
            validity=(self.now - timedelta(days=30), self.now - timedelta(days=2)),
        )
        report = self._validate(forger.sign(blank_pdf_bytes(), leaf, key))["reports"][0]
        self.assertFalse(report["valid"])
        self.assertIsNone(report["hint"])
        self.assertIsNone(report["trustAnchor"])

    def test_uidai_hint_matches_regardless_of_case(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue(
            "SOME SIGNER", org="UNIQUE IDENTIFICATION AUTHORITY OF INDIA",
            validity=(self.now - timedelta(days=30), self.now - timedelta(days=2)),
        )
        report = self._validate(pki.sign(blank_pdf_bytes(), leaf, key))["reports"][0]
        self.assertEqual(report["hint"], verify.UIDAI_HINT)
        self.assertIn("Test Root CA", report["trustAnchor"])

    def test_tampering_wins_over_embedded_revocation(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Good Signer")
        pdf = add_dss_crls(pki.sign(blank_pdf_bytes(), leaf, key), [pki.crl(revoked=[leaf])])
        report = self._validate(tamper(pdf))["reports"][0]
        self.assertEqual(report["failureReason"], "document changed after signing")
        self.assertEqual(report["revocation"], "not-checked")

    def _timestamped(self, pki, leaf, key, at):
        tsa, tsa_key = pki.issue("Test TSA", time_stamping=True)
        return pki.sign(blank_pdf_bytes(), leaf, key, timestamper=pki.timestamper(tsa, tsa_key, at=at))

    def test_revocation_after_trusted_timestamp_is_not_revoked(self) -> None:
        # One rule: a trusted timestamp proves the signing time, so
        # revocation is judged as of it (in date or rescued alike).
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Good Signer")
        pdf = self._timestamped(pki, leaf, key, self.now - timedelta(days=10))
        later = pki.crl(revoked=[leaf], revoked_at=self.now - timedelta(days=1))
        report = self._validate(add_dss_crls(pdf, [later]))["reports"][0]
        self.assertTrue(report["valid"])
        self.assertEqual(report["revocation"], "embedded")

    def test_revocation_before_trusted_timestamp_is_revoked(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Good Signer")
        pdf = self._timestamped(pki, leaf, key, self.now - timedelta(days=10))
        earlier = pki.crl(revoked=[leaf], revoked_at=self.now - timedelta(days=20))
        report = self._validate(add_dss_crls(pdf, [earlier]))["reports"][0]
        self.assertFalse(report["valid"])
        self.assertEqual(report["revocation"], "revoked")

    def test_stale_crl_that_lists_the_signer_still_revokes(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Good Signer")
        stale = pki.crl(
            revoked=[leaf], this_update=self.now - timedelta(days=20),
            next_update=self.now - timedelta(days=10), revoked_at=self.now - timedelta(days=25),
        )
        result = self._validate(add_dss_crls(pki.sign(blank_pdf_bytes(), leaf, key), [stale]))
        self.assertFalse(result["valid"])
        self.assertEqual(result["reports"][0]["revocation"], "revoked")
        # pyHanko's own text would say VALID; the details say it was overridden.
        self.assertIn("Overridden: INVALID", result["details"])

    def test_stale_crl_entry_dated_at_this_update_still_revokes(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Good Signer")
        issued = self.now - timedelta(days=20)
        stale = pki.crl(revoked=[leaf], this_update=issued, next_update=self.now - timedelta(days=10), revoked_at=issued)
        report = self._validate(add_dss_crls(pki.sign(blank_pdf_bytes(), leaf, key), [stale]))["reports"][0]
        self.assertFalse(report["valid"])
        self.assertEqual(report["revocation"], "revoked")

    def test_rescued_validated_at_is_the_real_check_time(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Old Signer", validity=(self.now - timedelta(days=30), self.now - timedelta(days=2)))
        report = self._validate(self._timestamped(pki, leaf, key, self.now - timedelta(days=10)))["reports"][0]
        self.assertEqual(report["timeSource"], "timestamp")
        self.assertNotEqual(report["validatedAt"], report["checkedAsOf"])
        self.assertTrue(report["validatedAt"].startswith(self.now.date().isoformat()))

    def test_adobe_revocation_archive_is_read(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Good Signer")
        report = self._validate(pki.sign_with_adobe_revinfo(blank_pdf_bytes(), leaf, key, [pki.crl()]))["reports"][0]
        self.assertTrue(report["valid"])
        self.assertEqual(report["revocation"], "embedded")

    def test_document_timestamp_does_not_break_validation(self) -> None:
        pki = TestPKI(self.dir)
        leaf, key = pki.issue("Good Signer")
        tsa, tsa_key = pki.issue("Test TSA", time_stamping=True)
        pdf = pki.add_document_timestamp(pki.sign(blank_pdf_bytes(), leaf, key), tsa, tsa_key)
        result = self._validate(pdf)
        self.assertEqual(len(result["reports"]), 1)
        self.assertTrue(result["valid"])
        with mock.patch.object(verify, "CERTS_DIR", self.dir):
            self.assertEqual(len(verify.preview_pdf_bytes(pdf, None)["widgets"]), 1)


class BundledRootTests(unittest.TestCase):
    def _readme_fingerprints(self) -> dict:
        import re

        text = (REPO_ROOT / "certs" / "README.md").read_text(encoding="utf-8")
        return dict(re.findall(r"`(CCAIndia\w+\.cer)`[^\n]*?`([0-9a-f]{64})`", text))

    def test_every_root_matches_its_recorded_fingerprint(self) -> None:
        import hashlib

        from asn1crypto import pem

        recorded = self._readme_fingerprints()
        self.assertEqual(sorted(recorded), sorted(verify.CCA_ROOTS))
        for name in verify.CCA_ROOTS:
            with self.subTest(name):
                data = (REPO_ROOT / "certs" / name).read_bytes()
                if pem.detect(data):
                    _, _, data = pem.unarmor(data)
                self.assertEqual(hashlib.sha256(data).hexdigest(), recorded[name])

    def test_at_least_one_bundled_root_is_valid_now(self) -> None:
        # Catches the 2042 cliff (CCA India 2022) years ahead.
        now = datetime.now(timezone.utc)
        roots = verify.load_trust_roots()
        self.assertEqual(len(roots), len(verify.CCA_ROOTS))
        self.assertTrue(any(r.not_valid_before <= now < r.not_valid_after for r in roots))


class FailureReasonPrecedenceTests(unittest.TestCase):
    """Pin the order of _failure_reason with stub statuses (pure function)."""

    def test_table(self) -> None:
        indic = lambda name: SimpleNamespace(name=name)  # noqa: E731
        bad_ts = SimpleNamespace(valid=False, intact=True, trusted=True)
        cases = [
            (_stub(bottom_line=True), None),
            (_stub(intact=False, valid=False, trust_problem_indic=indic("NO_CERTIFICATE_CHAIN_FOUND")), "document changed after signing"),
            (_stub(valid=False, docmdp_ok=False), "signature does not match the document"),
            (_stub(docmdp_ok=False, trust_problem_indic=indic("NO_CERTIFICATE_CHAIN_FOUND")), "file modified after signing"),
            (_stub(trust_problem_indic=indic("REVOKED_NO_POE")), "signer certificate revoked"),
            (_stub(trust_problem_indic=indic("REVOKED_CA_NO_POE")), "a certificate in the chain was revoked"),
            (_stub(trust_problem_indic=indic("NO_CERTIFICATE_CHAIN_FOUND")), "certificate does not chain to a bundled CCA India root"),
            (_stub(validation_path=None), "certificate does not chain to a bundled CCA India root"),
            (_stub(trust_problem_indic=indic("CERTIFICATE_CHAIN_GENERAL_FAILURE")), "certificate chain could not be validated"),
            (_stub(trust_problem_indic=indic("CRYPTO_CONSTRAINTS_FAILURE")), "validation failed (crypto_constraints_failure)"),
            (_stub(timestamp_validity=bad_ts), "signature timestamp is not valid"),
            (_stub(seed_value_ok=False), "signature field constraints not met"),
            (_stub(), "validation failed"),
        ]
        for status, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(verify._failure_reason(status), expected)


class GeometryHelperTests(unittest.TestCase):
    """Field/widget shapes that real signers produce but e-Aadhaar doesn't."""

    def test_widget_is_the_merged_field(self) -> None:
        from pyhanko.pdf_utils.generic import ArrayObject, DictionaryObject, FloatObject, NameObject

        field = DictionaryObject({NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (1, 2, 3, 4)])})
        self.assertIs(verify._widget_annot(field), field)
        self.assertEqual(verify._rect(field), [1.0, 2.0, 3.0, 4.0])

    def test_widget_is_a_kid(self) -> None:
        from pyhanko.pdf_utils.generic import ArrayObject, DictionaryObject, FloatObject, NameObject

        widget = DictionaryObject({NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (10, 20, 60, 50)])})
        field = DictionaryObject({NameObject("/Kids"): ArrayObject([widget])})
        self.assertIs(verify._widget_annot(field), widget)
        self.assertEqual(verify._rect(verify._widget_annot(field)), [10.0, 20.0, 60.0, 50.0])

    def test_no_widget_is_an_invisible_rect(self) -> None:
        from pyhanko.pdf_utils.generic import DictionaryObject

        self.assertEqual(verify._rect(verify._widget_annot(DictionaryObject())), [0.0, 0.0, 0.0, 0.0])

    def test_inherited_lookup_walks_parents_and_stops_on_cycles(self) -> None:
        from pyhanko.pdf_utils.generic import ArrayObject, DictionaryObject, NameObject, NumberObject

        root = DictionaryObject({NameObject("/MediaBox"): ArrayObject([NumberObject(v) for v in (0, 0, 10, 20)])})
        mid = DictionaryObject({NameObject("/Parent"): root})
        page = DictionaryObject({NameObject("/Parent"): mid})
        self.assertEqual([float(v) for v in verify._inherited(page, "/MediaBox")], [0.0, 0.0, 10.0, 20.0])
        loop = DictionaryObject()
        loop[NameObject("/Parent")] = loop  # malformed self-parent
        self.assertIsNone(verify._inherited(loop, "/MediaBox"))


if __name__ == "__main__":
    unittest.main()
