"""Validate PDF signatures (e-Aadhaar and other CCA India-signed PDFs) and
collect widget geometry for the overlay."""

from __future__ import annotations

import asyncio
import io
import re
from datetime import timedelta
from pathlib import Path

import pikepdf
from pyhanko.keys import load_cert_from_pemder
from pyhanko.pdf_utils.crypt import AuthStatus
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.general import (
    MultivaluedAttributeError,
    NonexistentAttributeError,
    find_unique_cms_attribute,
)
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko.sign.validation.dss import DocumentSecurityStore
from pyhanko.sign.validation.errors import NoDSSFoundError
from pyhanko_certvalidator import ValidationContext
from pyhanko_certvalidator.authority import CertTrustAnchor
from pyhanko_certvalidator.errors import (
    CRLNoMatchesError,
    CRLValidationError,
    OCSPNoMatchesError,
    OCSPValidationError,
    RevokedError,
)
from pyhanko_certvalidator.revinfo.validate_crl import verify_crl
from pyhanko_certvalidator.revinfo.validate_ocsp import verify_ocsp_response
from pyhanko_certvalidator.sig_validate import DefaultSignatureValidator

REPO_ROOT = Path(__file__).resolve().parent.parent
CERTS_DIR = REPO_ROOT / "certs"
# Current roots first. The expired ones (2014, 2011) only matter for a
# timestamped signature made while they were valid, and so that an old
# document gets "a certificate in the chain expired" instead of "does not
# chain". CCA India 2015 SPL is left out: the copy cca.gov.in serves fails its
# own self-signature check (see certs/README.md).
CCA_ROOTS = ["CCAIndia2022.cer", "CCAIndia2022SPL.cer", "CCAIndia2014.cer", "CCAIndia2011.cer"]


def _anchors(roots):
    """Trust anchors that enforce the root's own validity dates.

    Passed as plain certificates, pyhanko-certvalidator never checks a root's
    dates, so an expired root (CCA India 2014, 2011) would still validate a
    chain "now". Deriving the qualifiers from the certificate makes its
    notBefore/notAfter count at the validation moment.
    """
    return [CertTrustAnchor(root, derive_default_quals_from_cert=True) for root in roots]


def load_trust_roots():
    roots = []
    for name in CCA_ROOTS:
        path = CERTS_DIR / name
        if path.exists():
            roots.append(load_cert_from_pemder(str(path)))
    if not roots:
        raise FileNotFoundError("CCA root certificates missing from certs/")
    return roots


def _deref(obj):
    return obj.get_object() if hasattr(obj, "get_object") else obj


def _walk_pages(node, acc):
    node = _deref(node)
    kids = node.get("/Kids")
    if kids:
        for kid in _deref(kids):
            _walk_pages(kid, acc)
        return
    acc.append(node)


def _page_index(reader, field) -> int:
    target = _deref(field.get("/P"))
    pages = []
    _walk_pages(reader.root["/Pages"], pages)
    for i, page in enumerate(pages):
        if page is target:
            return i
        annots = page.get("/Annots")
        if not annots:
            continue
        for annot in _deref(annots):
            annot = _deref(annot)
            if annot is field:
                return i
    return 0


def _widget_annot(field):
    """The widget annotation of a signature field.

    Usually the field and its widget are one merged dictionary (e-Aadhaar is);
    otherwise the widget is a /Kids entry carrying /Rect, /P and /AP.
    """
    field = _deref(field)
    if "/Rect" in field:
        return field
    kids = field.get("/Kids")
    for kid in _deref(kids) if kids is not None else []:
        kid = _deref(kid)
        if "/Rect" in kid:
            return kid
    return field


def _rect(widget) -> list[float]:
    rect = widget.get("/Rect")
    if rect is None:  # no widget at all: treat as an invisible signature
        return [0.0, 0.0, 0.0, 0.0]
    return [float(x) for x in _deref(rect)]


def _inherited(node, key: str):
    """Look up an inheritable page attribute (e.g. /MediaBox) via /Parent."""
    node = _deref(node)
    for _ in range(64):  # guard against /Parent cycles in malformed files
        if node is None:
            return None
        if key in node:
            return _deref(node[key])
        parent = node.get("/Parent")
        node = _deref(parent) if parent is not None else None
    return None


# US Letter, the usual default when a malformed file has no MediaBox at all.
_DEFAULT_MEDIA_BOX = [0.0, 0.0, 612.0, 792.0]


def _media_box(reader, page_index: int) -> list[float]:
    pages = []
    _walk_pages(reader.root["/Pages"], pages)
    box = _inherited(pages[page_index], "/MediaBox")
    return [float(x) for x in box] if box is not None else list(_DEFAULT_MEDIA_BOX)


def _appearance(field) -> dict:
    """Read Acrobat n0–n4 signature layers so the viewer can swap ? → valid."""
    info = {
        "formWidth": 50.0,
        "formHeight": 30.0,
        "n1": {"a": 0.27, "b": 0.0, "c": 0.0, "d": 0.27, "e": 11.5, "f": 1.5, "bbox": [0, 0, 100, 100]},
        "n4": {"x": 2.0, "y": 23.3, "fontSize": 4.7, "height": 9.0},
    }
    try:
        ap = _deref(field["/AP"])
        n = _deref(ap["/N"])
        bbox = _deref(n.get("/BBox", [0, 0, 50, 30]))
        info["formWidth"] = float(bbox[2]) - float(bbox[0])
        info["formHeight"] = float(bbox[3]) - float(bbox[1])
        frm = _deref(_deref(_deref(n["/Resources"])["/XObject"])["/FRM"])
        data = frm.data.decode("latin1", "replace")
        match = re.search(
            r"([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+cm\s+/n1\s+Do",
            data,
        )
        if match:
            info["n1"].update(
                {
                    "a": float(match.group(1)),
                    "b": float(match.group(2)),
                    "c": float(match.group(3)),
                    "d": float(match.group(4)),
                    "e": float(match.group(5)),
                    "f": float(match.group(6)),
                }
            )
        xos = _deref(_deref(frm["/Resources"])["/XObject"])
        n1 = _deref(xos["/n1"])
        info["n1"]["bbox"] = [float(x) for x in _deref(n1["/BBox"])]
        n4 = _deref(xos["/n4"])
        n4_data = n4.data.decode("latin1", "replace")
        tm = re.search(r"1 0 0 1\s+([-\d.]+)\s+([-\d.]+)\s+Tm", n4_data)
        tf = re.search(r"/F1\s+([-\d.]+)\s+Tf", n4_data)
        if tm:
            info["n4"]["x"] = float(tm.group(1))
            info["n4"]["y"] = float(tm.group(2))
        if tf:
            info["n4"]["fontSize"] = float(tf.group(1))
        n4_box = _deref(n4["/BBox"])
        info["n4"]["height"] = float(n4_box[3]) - float(n4_box[1])
        n2 = _deref(xos["/n2"])
        n2_data = n2.data.decode("latin1", "replace")
        info["n2Lines"] = [
            line.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
            for line in re.findall(r"\(((?:\\.|[^\\)])*)\)Tj", n2_data)
        ]
        tms = re.findall(r"1 0 0 1\s+([-\d.]+)\s+([-\d.]+)\s+Tm", n2_data)
        tfs = re.findall(r"/F1\s+([-\d.]+)\s+Tf", n2_data)
        info["n2"] = {
            "x": float(tms[0][0]) if tms else 2.0,
            "ys": [float(t[1]) for t in tms],
            "fontSize": float(tfs[0]) if tfs else 3.4,
        }
    except Exception:
        pass
    return info


NOT_A_PDF = "This file isn't a readable PDF."


def decrypt_bytes(pdf_bytes: bytes, password: str | None) -> bytes:
    bio = io.BytesIO(pdf_bytes)
    try:
        pdf = pikepdf.open(bio)
    except pikepdf.PasswordError:
        if not password:
            raise ValueError("PDF is password-protected") from None
        try:
            pdf = pikepdf.open(io.BytesIO(pdf_bytes), password=password)
        except pikepdf.PasswordError:
            raise ValueError("Incorrect password") from None
    except pikepdf.PdfError:
        # qpdf's own message names internal objects ("stream <_io.BytesIO
        # object at 0x...>"); the user only needs to know the file is unusable.
        raise ValueError(NOT_A_PDF) from None
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def _widget_base(reader, field) -> dict:
    widget = _widget_annot(field)
    page_index = _page_index(reader, widget)
    return {
        "field": str(_deref(field.get("/T", "Signature"))),
        "pageIndex": page_index,
        "rect": _rect(widget),
        "mediaBox": _media_box(reader, page_index),
        "appearance": _appearance(widget),
    }


def preview_pdf_bytes(pdf_bytes: bytes, password: str | None) -> dict:
    """Decrypt for display and return widget geometry (no signature validation yet)."""
    view_bytes = decrypt_bytes(pdf_bytes, password)
    reader = _open_reader(pdf_bytes, password)
    signatures = list(reader.embedded_regular_signatures)
    if not signatures:
        raise ValueError("No digital signature found in this PDF")
    widgets = [_widget_base(reader, sig.sig_field) for sig in signatures]
    return {"widgets": widgets, "viewBytes": view_bytes}


def _open_reader(pdf_bytes: bytes, password: str | None) -> PdfFileReader:
    reader = PdfFileReader(io.BytesIO(pdf_bytes), strict=False)
    if reader.encrypted:
        if not password:
            # Owner-password-only PDFs (permissions, no open password) decrypt
            # with an empty user password; the viewer doesn't ask for one then.
            if reader.decrypt("").status == AuthStatus.FAILED:
                raise ValueError("PDF is password-protected")
            return reader
        if reader.decrypt(password).status == AuthStatus.FAILED:
            # An owner-only PDF needs no open password, so a typed one is just
            # unneeded (pikepdf's decrypt_bytes already ignores it): open it with
            # the empty password like any reader would, on a fresh reader.
            fallback = PdfFileReader(io.BytesIO(pdf_bytes), strict=False)
            if fallback.decrypt("").status != AuthStatus.FAILED:
                return fallback
            raise ValueError("Incorrect password")
    return reader


def _signer_cn(cert, subject: str) -> str:
    """The signer's common name, read from the certificate itself.

    Parsing the human-friendly subject string breaks on a CN containing a
    comma ("Doe, John"), so that is only the fallback.
    """
    if cert is not None:
        cn = cert.subject.native.get("common_name")
        if isinstance(cn, list):  # multi-valued RDN
            cn = ", ".join(str(part) for part in cn)
        if cn:
            return str(cn)
    return _cn_from_subject(subject)


def _cn_from_subject(subject: str) -> str:
    if "Common Name: " in subject:
        return subject.split("Common Name: ")[1].split(",")[0].strip()
    return subject.split(",")[0].strip() if subject else "Unknown"


NO_CHAIN_REASON = "certificate does not chain to a bundled CCA India root"
CHAIN_INVALID_REASON = "certificate chain could not be validated"
# Reasons that mean no trustworthy chain to a bundled root exists, so the
# report must not name a trust anchor.
_NO_ANCHOR_REASONS = {NO_CHAIN_REASON, CHAIN_INVALID_REASON}


def _local_date(dt) -> str:
    # The server runs on the user's own machine, so its local date matches the
    # local times the viewer shows (an e-Aadhaar expiring late UTC is next day IST).
    return dt.astimezone().date().isoformat()


def _validity_reason(status) -> str | None:
    """Date problem in the signer certificate or anywhere in its chain.

    pyHanko only reports an expired *signer* specifically (OUT_OF_BOUNDS_NO_POE);
    an expired sub-CA or a not-yet-valid certificate all come back as
    CERTIFICATE_CHAIN_GENERAL_FAILURE, so check the dates directly.
    """
    moment = status.validation_time
    if moment is None:
        return None
    cert = status.signing_cert
    if cert is not None:
        if cert.not_valid_after <= moment:
            return f"signer certificate expired ({_local_date(cert.not_valid_after)})"
        if cert.not_valid_before > moment:
            return "signer certificate not yet valid"
    path = status.validation_path
    if path is not None:
        for chain_cert in path.iter_certs(include_root=True):
            if chain_cert.not_valid_after <= moment:
                return f"a certificate in the chain expired ({_local_date(chain_cert.not_valid_after)})"
            if chain_cert.not_valid_before > moment:
                return "a certificate in the chain is not yet valid"
    return None


def _failure_reason(status) -> str | None:
    """One short, factual reason for an INVALID result (None when valid).

    Integrity problems win over trust problems: a modified file is reported as
    modified even if its certificate is also untrusted.
    """
    if status.bottom_line:
        return None
    if not status.intact:
        return "document changed after signing"
    if not status.valid:
        return "signature does not match the document"
    if getattr(status, "docmdp_ok", None) is False:
        return "file modified after signing"

    indic = status.trust_problem_indic
    name = getattr(indic, "name", "") if indic is not None else ""
    if name.startswith("REVOKED"):
        # REVOKED / REVOKED_NO_POE: the signer; REVOKED_CA_NO_POE: a CA above it.
        return "a certificate in the chain was revoked" if "_CA_" in name else "signer certificate revoked"
    if indic is not None or status.validation_path is None:
        if status.validation_path is None or name == "NO_CERTIFICATE_CHAIN_FOUND":
            return NO_CHAIN_REASON
        date_reason = _validity_reason(status)
        if date_reason:
            return date_reason
        if name == "CERTIFICATE_CHAIN_GENERAL_FAILURE":
            return CHAIN_INVALID_REASON
        return f"validation failed ({name.lower()})"

    ts = getattr(status, "timestamp_validity", None)
    if ts is not None and not (ts.valid and ts.intact and ts.trusted):
        return "signature timestamp is not valid"
    if getattr(status, "seed_value_ok", True) is False:
        return "signature field constraints not met"
    return "validation failed"


UNTRUSTED_TIMESTAMP_NOTE = "it has a timestamp, but the timestamp could not be verified"
UIDAI_NAME = "Unique Identification Authority of India"
UIDAI_HINT = (
    "Download a fresh copy of your e-Aadhaar from UIDAI (myaadhaar.uidai.gov.in); "
    "it will be signed with the current certificate."
)


def _expiry_only(status) -> bool:
    """True when the signature itself is sound and only certificate dates fail.

    Revocation, a missing chain, a broken signature or a modified file never
    count: those are not rescued by a timestamp.
    """
    if not (status.intact and status.valid) or getattr(status, "docmdp_ok", None) is False:
        return False
    if status.validation_path is None:
        return False
    indic = status.trust_problem_indic
    name = getattr(indic, "name", "") if indic is not None else ""
    if indic is None or name.startswith("REVOKED") or name == "NO_CERTIFICATE_CHAIN_FOUND":
        return False
    reason = _validity_reason(status)
    return bool(reason) and "expired" in reason


def _trusted_timestamp(status):
    """The signature timestamp's status, if it is intact, valid and trusted."""
    ts = getattr(status, "timestamp_validity", None)
    if ts is not None and ts.intact and ts.valid and ts.trusted:
        return ts
    return None


def _subject_has(cert, text: str) -> bool:
    if cert is None:
        return False
    native = cert.subject.native
    values = []
    for key in ("common_name", "organization_name"):
        value = native.get(key)
        values.extend(value if isinstance(value, list) else [value])
    needle = text.casefold()
    return any(needle in str(v).casefold() for v in values if v)


def _chain_established(status) -> bool:
    """True when the signer's chain to a bundled root holds up cryptographically.

    A path is built by issuer *name*, and a date error fires before the
    signatures on the certificates are checked, so "has a path" alone does
    not mean the chain is genuine: a forged certificate that names the right
    issuer gets a path too. So when validation stopped on a date problem,
    check each certificate's signature against its issuer's key ourselves
    (dates are deliberately ignored here; they are what failed).
    """
    path = status.validation_path
    if path is None:
        return False
    if status.trust_problem_indic is None:
        return True  # the full chain validated at the validation moment
    certs = list(path.iter_certs(include_root=True))
    if status.signing_cert is not None and (not certs or certs[-1].dump() != status.signing_cert.dump()):
        certs.append(status.signing_cert)
    if len(certs) < 2:
        return False
    validator = DefaultSignatureValidator()
    try:
        for issuer, cert in zip(certs, certs[1:]):
            if cert.issuer != issuer.subject:
                return False
            validator.validate_signature(
                cert["signature_value"].native,
                cert["tbs_certificate"].dump(),
                issuer.public_key,
                cert["signature_algorithm"],
            )
    except Exception:
        return False
    return True


def _uidai_hint(status, failure_reason: str | None, chain_established: bool) -> str | None:
    """Re-download hint for a genuine UIDAI signature whose certificate expired.

    Only when the signer names UIDAI *and* its chain to a bundled CCA root
    validates (a lookalike or forged certificate never gets the friendly hint)
    *and* the reason is an expiry.
    """
    if not failure_reason or "expired" not in failure_reason:
        return None
    if not chain_established or failure_reason in _NO_ANCHOR_REASONS:
        return None
    if not _subject_has(status.signing_cert, UIDAI_NAME):
        return None
    return UIDAI_HINT


def _embedded_revinfo(reader, sig) -> dict:
    """Revocation data carried inside the PDF: the DSS, Adobe's
    revocation-info-archival attribute and the CMS crls field. Nothing is
    fetched."""
    crls, ocsps, certs = [], [], []
    try:
        dss = DocumentSecurityStore.read_dss(reader)
    except NoDSSFoundError:
        dss = None
    except Exception:  # a malformed DSS must not break validation
        dss = None
    if dss is not None:
        try:
            certs.extend(dss.load_certs())
            vc = dss.as_validation_context({"trust_roots": []})
            crls.extend(vc.crls)
            ocsps.extend(vc.ocsps)
        except Exception:
            pass
    # Attacker-controlled DER: a garbage attribute must not abort validation.
    try:
        ria = find_unique_cms_attribute(sig.signer_info["signed_attrs"], "adobe_revocation_info_archival")
    except (NonexistentAttributeError, MultivaluedAttributeError):
        ria = None
    except Exception:
        ria = None
    if ria is not None:
        for key, bucket in (("crl", crls), ("ocsp", ocsps)):
            try:
                values = ria[key]
                if values.native is not None:
                    bucket.extend(values)
            except Exception:
                continue
    try:
        choices = sig.signed_data["crls"]
        if choices.native is not None:
            for choice in choices:
                if choice.name == "crl":
                    crls.append(choice.chosen)
                elif choice.name == "other" and choice.chosen["other_rev_info_format"].native == "ocsp_response":
                    ocsps.append(choice.chosen["other_rev_info"])
    except Exception:
        pass
    return {"crls": crls, "ocsps": ocsps, "certs": certs}


def _probe_context(roots, revinfo, moment, *, crls=None):
    return ValidationContext(
        trust_roots=_anchors(roots),
        other_certs=revinfo["certs"],
        crls=revinfo["crls"] if crls is None else crls,
        ocsps=revinfo["ocsps"] if crls is None else [],
        moment=moment,
        retroactive_revinfo=True,
    )


def _revoked_by_stale_crl(cert, path, revinfo, roots, moment) -> bool:
    """A correctly signed CRL that lists the signer is not made wrong by age.

    Each embedded CRL is checked as of its own thisUpdate (so freshness can't
    fail); if it lists the signer as revoked on or before `moment`, the
    signer was revoked.
    """
    for crl in revinfo["crls"]:
        try:
            # One second past thisUpdate: pyhanko-certvalidator only counts an
            # entry revoked strictly before the check time, and an entry may be
            # dated exactly at thisUpdate.
            this_update = crl["tbs_cert_list"]["this_update"].native
            check_at = this_update + timedelta(seconds=1)
            asyncio.run(verify_crl(cert, path, _probe_context(roots, revinfo, check_at, crls=[crl])))
        except RevokedError as exc:
            if exc.revocation_dt is not None and exc.revocation_dt <= moment:
                return True
        except Exception:
            continue
    return False


def _revocation_probe(status, revinfo: dict, roots, moment=None) -> str:
    """Check the signer against embedded revocation data only.

    Returns "embedded" (checked, not revoked), "not-checked" (no matching
    data), "embedded-unusable" (present but unusable: stale or unverifiable)
    or "revoked". Only "revoked" changes a verdict: the main validation runs
    without this data, so unusable embedded data cannot turn a valid
    signature invalid. `moment` is when revocation is judged: a trusted
    timestamp's time when there is one, otherwise the validation time.
    """
    path = status.validation_path
    cert = status.signing_cert
    if path is None or cert is None or not (revinfo["crls"] or revinfo["ocsps"]):
        return "not-checked"
    moment = moment or status.validation_time
    vc = _probe_context(roots, revinfo, moment)
    outcome = "not-checked"
    for check, no_match, unusable in (
        (verify_ocsp_response, OCSPNoMatchesError, OCSPValidationError),
        (verify_crl, CRLNoMatchesError, CRLValidationError),
    ):
        try:
            asyncio.run(check(cert, path, vc))
            return "embedded"
        except RevokedError:
            return "revoked"
        except no_match:
            continue
        except unusable:
            outcome = "embedded-unusable"
        except Exception:
            outcome = "embedded-unusable"
    if outcome == "embedded-unusable" and _revoked_by_stale_crl(cert, path, revinfo, roots, moment):
        return "revoked"
    return outcome


def _validate_signature(reader, sig, roots):
    """Validate one signature; returns (status, extras for the report).

    A fresh ValidationContext per pass: it caches validated paths. Roots are
    trust anchors that enforce their own dates (see _anchors).
    """
    status = validate_pdf_signature(
        sig, signer_validation_context=ValidationContext(trust_roots=_anchors(roots))
    )
    extras = {
        "timeSource": "current time",
        "timestampAuthority": None,
        "checkedAsOf": None,
        "note": None,
        # The real check time, even when a rescue re-validates in the past.
        "validatedAt": str(status.validation_time or ""),
    }

    if not status.bottom_line and _expiry_only(status):
        ts = _trusted_timestamp(status)
        if ts is not None:
            # Check the certificates (root included) as of the trusted
            # timestamp; the timestamp itself is still checked as of now.
            rescued = validate_pdf_signature(
                sig,
                signer_validation_context=ValidationContext(
                    trust_roots=_anchors(roots), moment=ts.timestamp, best_signature_time=ts.timestamp
                ),
                ts_validation_context=ValidationContext(trust_roots=_anchors(roots)),
            )
            if rescued.bottom_line:
                status = rescued
                extras["timeSource"] = "timestamp"
                extras["checkedAsOf"] = str(ts.timestamp)
        elif getattr(status, "timestamp_validity", None) is not None:
            extras["note"] = UNTRUSTED_TIMESTAMP_NOTE

    ts = _trusted_timestamp(status)
    if ts is not None and ts.signing_cert is not None:
        extras["timestampAuthority"] = _signer_cn(ts.signing_cert, ts.signing_cert.subject.human_friendly)
    extras["chainEstablished"] = _chain_established(status)

    # Revocation is only judged for a sound signature: integrity problems are
    # reported first and are never replaced by "revoked". A trusted timestamp
    # is proof of signing time, so revocation is judged as of it.
    sound = status.intact and status.valid and getattr(status, "docmdp_ok", None) is not False
    if sound:
        moment = ts.timestamp if ts is not None else status.validation_time
        extras["revocation"] = _revocation_probe(status, _embedded_revinfo(reader, sig), roots, moment)
    else:
        extras["revocation"] = "not-checked"
    return status, extras


def _signature_report(status, extras: dict | None = None) -> dict:
    extras = extras or {}
    cert = status.signing_cert
    signer = cert.subject.human_friendly if cert else "Unknown"
    # Name a trust anchor only when a chain to it was actually established: no
    # path, or a path that failed the chain check, means "Not established".
    failure_reason = _failure_reason(status)
    chain_established = extras.get("chainEstablished")
    if chain_established is None:  # called without extras
        chain_established = status.validation_path is not None and status.trust_problem_indic is None
    trust_anchor = None
    if (
        failure_reason not in _NO_ANCHOR_REASONS
        and chain_established
        and status.validation_path
        and status.validation_path.trust_anchor
    ):
        anchor = status.validation_path.trust_anchor.certificate
        if anchor:
            trust_anchor = anchor.subject.human_friendly

    coverage = getattr(status.coverage, "name", str(status.coverage or ""))
    report = {
        "valid": bool(status.bottom_line),
        "signer": signer,
        "signerCn": _signer_cn(cert, signer),
        "signingTime": str(status.signer_reported_dt or "Unknown"),
        "validatedAt": extras.get("validatedAt") or str(status.validation_time or ""),
        "trustAnchor": trust_anchor,
        "certificateTrusted": bool(status.trusted),
        "integrityIntact": bool(status.intact),
        "coversEntireFile": coverage == "ENTIRE_FILE",
        "digestAlgorithm": status.md_algorithm or "",
        "signatureMechanism": status.pkcs7_signature_mechanism or "",
        "sha256": cert.sha256.hex() if cert else "",
        "sha1": cert.sha1.hex() if cert else "",
        "bottomLine": "VALID" if status.bottom_line else "INVALID",
        "failureReason": failure_reason,
        "timeSource": extras.get("timeSource", "current time"),
        "timestampAuthority": extras.get("timestampAuthority"),
        "checkedAsOf": extras.get("checkedAsOf"),
        "revocation": extras.get("revocation", "not-checked"),
        "hint": _uidai_hint(status, failure_reason, bool(chain_established)),
    }
    if extras.get("note") and failure_reason:
        report["failureReason"] = f"{failure_reason}; {extras['note']}"
    if report["revocation"] == "revoked":
        # Embedded revocation data says the signer was revoked: never valid.
        report.update(
            {
                "valid": False,
                "bottomLine": "INVALID",
                "certificateTrusted": False,
                "failureReason": "signer certificate revoked",
                "hint": None,
            }
        )
    return report


def _apply_signature_status(widget: dict, status, extras: dict | None = None) -> dict:
    report = _signature_report(status, extras)
    widget.update(
        {
            "valid": report["valid"],
            "signer": report["signer"],
            "signerCn": report["signerCn"],
            "signingTime": report["signingTime"],
            "trustAnchor": report["trustAnchor"],
            "failureReason": report["failureReason"],
            "hint": report["hint"],
            "sha256": report["sha256"],
            "report": report,
        }
    )
    return widget


def validate_uploaded_bytes(pdf_bytes: bytes, password: str | None) -> dict:
    """Validate signatures on the original uploaded bytes (decrypt in-memory only)."""
    roots = load_trust_roots()
    reader = _open_reader(pdf_bytes, password)

    signatures = list(reader.embedded_regular_signatures)
    if not signatures:
        raise ValueError("No digital signature found in this PDF")

    widgets = []
    reports = []
    all_valid = True
    details = []

    for sig in signatures:
        status, extras = _validate_signature(reader, sig, roots)
        detail = status.pretty_print_details()

        widget = _widget_base(reader, sig.sig_field)
        _apply_signature_status(widget, status, extras)
        if widget["report"]["revocation"] == "revoked":
            # pyHanko's own text says VALID here; the embedded revocation data
            # overrides it, so say so instead of contradicting the report.
            detail += "\n\nOverridden: INVALID. Revocation data embedded in the PDF lists the signer certificate as revoked."
        details.append(detail)
        all_valid = all_valid and widget["valid"]
        widgets.append(widget)
        reports.append(widget["report"])

    return {
        "valid": all_valid,
        "details": "\n\n".join(details),
        "reports": reports,
        "widgets": widgets,
    }


def verify_pdf_bytes(pdf_bytes: bytes, password: str | None) -> dict:
    result = validate_uploaded_bytes(pdf_bytes, password)
    result["viewBytes"] = decrypt_bytes(pdf_bytes, password)
    return result
