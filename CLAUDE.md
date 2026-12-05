# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

**PDF Signature Verifier** (repo `offline-pdf-signature-verifier`, previously `eaadhaar-pdf-signature-verifier`; the local folder keeps the old name). A local-only tool that validates the digital signatures in e-Aadhaar and other CCA India-signed PDFs (DigiLocker, eSign, DSC) against bundled CCA India trust roots (`certs/`), then draws an Acrobat-style green "Signature valid" stamp on a canvas overlay. Python stdlib HTTP server + pyHanko on the backend, vanilla JS + vendored pdf.js 3.11.174 on the frontend. No build step, no npm, no framework.

## Commands

```bash
./setup.sh                      # one-time: creates .venv, installs requirements.txt (pinned), checks certs/
./everify-app [PORT]            # runs app/server.py on 127.0.0.1:8765 (or PORT); opens a browser
.venv/bin/python verify_pdf.py file.pdf -p PASSWORD   # CLI; exits 0 only if VALID

# Full test suite (stdlib unittest; no pytest)
.venv/bin/python -m unittest discover -s tests -v

# Single file / class / test: tests import `support` and `pdf_fixtures` as top-level
# modules, so run from inside tests/ (or keep -s tests with -p)
.venv/bin/python -m unittest discover -s tests -p test_http.py
cd tests && ../.venv/bin/python -m unittest test_http.ParseHelpersTests.test_content_length_rejects_negative
```

There is no linter or formatter configured.

## Architecture

**Two-phase flow, two different byte streams.** This is the core design constraint:

1. `POST /api/preview` (multipart `pdf` + `password`) → `verify.preview_pdf_bytes` decrypts with pikepdf into `viewBytes` for pdf.js to render, and returns signature-widget geometry. The server stores both `viewBytes` and the **original** upload in an in-memory session (`SESSIONS`, mutex-guarded, 30-min TTL, keyed by uuid).
2. `GET /api/pdf/<sid>` serves the decrypted `viewBytes` to pdf.js.
3. User clicks a `?` widget or the panel's **Verify** button (ticked signatures) → `POST /api/validate {sessionId}` → `verify.validate_uploaded_bytes` runs pyHanko on the **original encrypted bytes** (decrypting in pyHanko's reader only).

Validation must never run on pikepdf-resaved bytes: re-saving breaks signature byte-range coverage (an unused `validate_decrypted_bytes` that did this was removed in 2.3.5; don't bring it back). `/api/verify` is a legacy one-shot (preview + validate together).

**Widget geometry for the stamp.** `verify._appearance` regex-parses the Acrobat n0–n4 signature appearance layers (`/AP /N /FRM /n1 /n2 /n4`) to extract transform matrices, bbox, font sizes and n2 text lines, with hardcoded fallbacks when parsing fails. The frontend uses this plus `rect`/`pageIndex` to position its own rendering over the native `?` stamp, converting PDF to canvas coordinates with pdf.js's viewport transform (`mediaBox` is still returned but only informational). `verify._widget_annot` handles a field whose widget is a separate `/Kids` entry, and a signature with no visible box is verified by clicking anywhere on its page.

**Frontend.** `app/static/viewer.js` (ES module) drives upload → preview → verify (stamp click or the panel's Verify button for the ticked signatures; never automatic) → result applied at once (`applyValidation`: panel, per-signature ticks, Print) → popup → print (re-renders at 600 DPI into a hidden print store). The **Signatures panel** (`#sigpanel`, rendered by `renderPanel`/`renderSigList`) replaced the document bar in 3.0.0: a 300px sticky column on the right, stacked above the pages below 900px (`display: contents`, only the result card pinned). Each signature has a checkbox (with Select all when two or more are left; a single-signature PDF has none) and one Verify button verifies the ticked ones (`runValidation(indices)`; the server checks all, only those are marked in `app.verified`); clicking a `?` stamp verifies that one. Rows navigate to their stamp and, once verified, say "Click to see details" and reopen the popup from `app.lastValidation`; the Verify button stays in place and greys out once nothing is left to verify (there is no Details button), and rows are a fixed three lines with ellipses, so nothing shifts when results arrive. The list scrolls past 44vh so Verify and Print stay in view. Ticks need `shownValid(i)` (verified and valid). Print uses `aria-disabled`, not `disabled`, so a premature click explains itself; it turns green once a verified signature is valid. A signer's name is shown in the list only for a signature that passed (before verifying, the name is unverified). `stamp-render.js` is a tiny PDF content-stream interpreter (`execPdfStream`) plus the green tick/stamp drawing (`drawStamp`). `index.html` loads `viewer.js?v=N`; bump the query string when changing frontend JS so browsers don't serve a stale copy.

**Stamp config is duplicated on purpose.** The locked layout is `STAMP_CONFIG` in `viewer.js`; `app/stamp-config.default.json` is the reference export. `tests/test_stamp_config.py` extracts `STAMP_CONFIG` with a brace-matching regex and asserts key overlap matches the JSON, so keep that object a plain JSON-like literal and update both together. `prototype/` (the stamp tuning lab, served at `/prototype/` if present) is gitignored and local-only. The CSP applies there too, so any inline `<script>`/`<style>`/`style=` in the lab must live in files under `prototype/`.

**Errors and verdicts.** After a PDF is open, `showError` in `viewer.js` routes every app error to the amber `#messages` box in the panel, and the result card's colour/title stay reserved for the signature verdict. No toasts. Before that, errors go to `#error` on the upload screen. INVALID reasons are computed server-side by `verify._failure_reason` (exposed as `failureReason`), and `trustAnchor` is `None` unless a chain was established.

**Trust and time** (`_validate_signature` in `verify.py`). Roots are passed as `CertTrustAnchor(..., derive_default_quals_from_cert=True)` (`_anchors`): as plain certificates pyhanko-certvalidator ignores a root's own dates, and expired CCA roots are bundled. Each signature gets a fresh `ValidationContext` per pass (it caches paths). If the first pass fails only on certificate expiry (`_expiry_only`) and the signature timestamp is intact, valid and trusted *as of now*, it is re-validated with `moment` = the timestamp time (`timeSource: "timestamp"`). No timestamp, as with every e-Aadhaar, means checked as of now. Embedded revocation data (DSS, Adobe revocation archive, CMS crls; never fetched) is only used by a separate probe of the signer (`_revocation_probe` → `revocation`: embedded / not-checked / embedded-unusable / revoked). The main pass never sees it, so stale data can't turn a valid signature invalid; only `revoked` flips the verdict. Revocation is only probed for an intact, valid signature (integrity reasons win), and as of a trusted timestamp when there is one; a correctly signed CRL listing the signer revokes even when stale. A path built by issuer name is not proof of a chain: `_chain_established` checks each certificate's signature when validation stopped on dates, and both `trustAnchor` and the UIDAI `hint` require it. Only regular signatures are validated (`embedded_regular_signatures`; document timestamps are skipped). Bundled roots and their fingerprints are listed in `certs/README.md` (a test checks them).

**CLI** (`verify_pdf.py`, renamed from `verify_aadhaar.py` in 3.0.0) puts `app/` on `sys.path` and calls the same `validate_uploaded_bytes`; there is deliberately only one validation path.

## Tests

The suite is hermetic: no network, no real `.venv`, no real Aadhaar.

- `tests/pdf_fixtures.py` builds an in-process RSA CA + leaf, signs a blank PDF with pyHanko, encrypts it, and can `tamper()` it. Tests point validation at the synthetic CA with `mock.patch.object(verify, "CERTS_DIR", tmp)`; the fake root is written as `CCAIndia2022.cer` so `load_trust_roots` picks it up.
- HTTP tests bind a real `ThreadingHTTPServer` on `127.0.0.1:0`.
- Shell launcher tests (`test_setup_sh.py`, `test_everify_app.py`) run the real scripts under a stripped `PATH` with a fake `python`/`python3` (`tests/python_stub.sh`, controlled by `PYTHON_STUB_VERSION`/`_LOG`/`_EXIT`) so they can check interpreter selection and version gating.
- Windows `.bat` files are checked statically (`test_windows_scripts.py`), not executed.

## Invariants enforced by tests

- `setup.sh` and `everify-app` must be LF; `.bat` files must be CRLF (`.gitattributes` enforces this; editors that rewrite line endings will fail `test_line_endings.py`).
- Launchers try `python3` then `python` (sh) / `python.exe` then `python3.exe` (bat), require 3.10+, and the `.bat` launcher must propagate the exit code outside the `if` block (no `%ERRORLEVEL%` inside parentheses).
- No CDN references: pdf.js must load from `/static/pdfjs/` (`test_pdfjs.py`).
- `getDocument` must keep `isEvalSupported: false`. The CSP added in `Handler.end_headers`, which covers every response including `send_error` pages, must keep `script-src`/`style-src` at `'self'`, with no `unsafe-eval`/`unsafe-inline` (`test_pdfjs.py`, `test_http.py`). Together these close CVE-2024-4367, a forged PDF faking the green tick.
- No inline styles in `app/static/*.js` or `index.html`: no `<style>` blocks, no `style=` attributes, no `setAttribute("style")`. The CSP silently drops them. Use CSSOM (`el.style.x`) or a static stylesheet; the print iframe loads `app/static/print-frame.css` and refuses to print if that file fails to load.
- Upload `Content-Length` must be `0..20 MiB`; `/api/validate` JSON bodies are capped at 64 KiB.
- `server.APP_VERSION` is filled into `index.html` (`__APP_VERSION__`, every occurrence) for the "v3.0.0 · by danted4" byline, whose version links to its GitHub release page, and must equal README's "Current release" (`test_http.py`); bump it with README and CHANGELOG at release time.
- The upload card is a fixed-slot form: the password field and Preview are always in the layout and only enabled/disabled (`setPasswordState` in `viewer.js`); whether a password is needed is detected in the browser with pdf.js before upload. Don't show/hide these elements, it makes the layout jump.
- Every GET/POST must pass `Handler._host_allowed` (Host name `127.0.0.1` or `localhost`, any port); `test_http.py` covers foreign hosts.
- Ticks are per signature: `drawValidityMark` gets `shownValid(index)` (verified by the user and `valid === true`), never the overall verdict (`test_pdfjs.py`); a failing or unverified signature keeps the PDF's own `?`.
- Stamp geometry: unrotated pages (every e-Aadhaar) must stay on the original `drawValidityMark` path, which is pixel-identical to the tuned stamp; only rotated pages use `drawRotatedValidityMark`. The `bodyLines` fallback must name the real signer, never UIDAI (`test_pdfjs.py`).

## Privacy

`*.pdf` is gitignored because real e-Aadhaar files sit in the working tree during local testing. Never commit, attach, or quote real e-Aadhaar PDFs, passwords, or Aadhaar numbers; use `pdf_fixtures` for anything test-related. Server must stay bound to `127.0.0.1`.

## Releases

Version lives in four places: the README header line, the README "Changelog" section, `CHANGELOG.md` (Keep a Changelog format with link refs at the bottom) and `APP_VERSION` in `app/server.py` (the header pill). Update all four together; `test_http.py` checks APP_VERSION against the README and the newest CHANGELOG release.
