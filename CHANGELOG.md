# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.0] - 2026-12-05

Renamed **PDF Signature Verifier** (repository `offline-pdf-signature-verifier`, previously `eaadhaar-pdf-signature-verifier`): it now verifies any PDF signed under India's CCA, such as DigiLocker documents, eSign-signed PDFs and DSC-signed filings, as well as e-Aadhaar.

### Added

- A **Signatures panel** on the right (above the pages on narrow windows). It holds the result card (not verified yet, verifying, valid, problems, couldn't verify), the list of signatures, one **Verify** button, Print, Open another and a messages box for app errors. Verifying from the keyboard is now possible
- Each signature has a checkbox, with **Select all** when there are several; the button verifies the ticked ones ("Verify all (2)", "Verify selected (1)", or "Verify signature" for a single-signature PDF such as e-Aadhaar, which has no checkbox). Clicking a ? stamp on the page verifies just that signature. A long list scrolls so the buttons stay in view
- Each signature row scrolls to its stamp and highlights it; once verified it says "Click to see details" and opens that signature's details. The signer's name is shown only for a signature that passed
- Print turns green once a verified signature is valid. Before that, hovering it says to verify first, and clicking it highlights the signatures and the Verify button
- The popup shows each signature's result, what to do (for an expired UIDAI certificate), the time it was checked as of, and whether revocation was checked
- The danted4 byline in the top strip: "v3.0.0 · by danted4", where the version links to its release notes and danted4 to the GitHub profile
- Signatures with a trusted timestamp are checked as of the timestamp's time when the only problem is an expired certificate, so a document signed while its certificate was valid stays valid. Signatures without a timestamp (every e-Aadhaar) are still checked as of today
- Revocation data embedded in a PDF (its DSS, Adobe's revocation archive or the signature's CRLs) is used to check the signer certificate when present, without going online. Each signature reports whether revocation was checked. With a trusted timestamp, revocation is judged as of the timestamp. Data that can't be used never turns a valid signature invalid, but a correctly signed revocation list that lists the signer always does, however old it is
- For a genuine UIDAI signature whose certificate has expired, a hint to download a fresh e-Aadhaar, which is signed with the current certificate
- The CCA India 2014 and 2011 roots (both expired), so old documents say "a certificate in the chain expired" instead of "does not chain". `certs/README.md` records each root's source and SHA-256. CCA India 2015 SPL is left out because the copy CCA serves fails its own signature check
- The CLI prints a short summary for each signature: verdict, reason, hint and revocation

### Changed

- **Breaking:** the CLI `verify_aadhaar.py` is renamed `verify_pdf.py`
- Each signature in a PDF gets its own verdict in the report; one bad signature no longer hides which others are fine
- The green tick is drawn on each signature that passed, so a PDF with one failing signature still shows ticks on the good ones (screen and print). Single-signature PDFs such as e-Aadhaar look exactly as before
- The verdict applies as soon as verification finishes, not when the popup is closed; closing the popup returns focus to where you were
- Pages scale down to fit narrower windows instead of overflowing
- New name in the top strip and tab ("PDF Signature Verifier"), upload card ("Open a signed PDF") and README; the e-Aadhaar walkthrough stays. The password hint says it is the e-Aadhaar format
- The popup no longer claims every signature is RSA or that the only root is CCA India 2022

### Fixed

- An expired root certificate no longer validates anything as of today: a root's own validity dates are now enforced (this mattered once the expired roots were bundled)
- A forged certificate that only copies a trusted issuer's name no longer gets the trust anchor named or the UIDAI hint when it is also expired
- A PDF with a document timestamp (a /DocTimeStamp next to the signatures) is verified instead of failing with an internal error

### Removed

- The coloured document bar (its verdict, messages and buttons moved to the Signatures panel) and the "Local validation · original PDF unchanged" pill

## [2.3.7] - 2026-12-04

### Added

- GitHub and Discord links in the top strip ("Facing an issue? Report it on GitHub or talk about it on Discord"): GitHub opens the issues page and Discord the project server's invite, both in a new tab. On narrower windows the sentence drops and the two links stay; on phones only their icons show
- A bug report form for GitHub issues that opens with a warning never to attach or screenshot your e-Aadhaar, its password or your Aadhaar number, and asks for the app version, OS, browser and the exact message instead

## [2.3.6] - 2026-11-23

### Changed

- New look: a deep ink backdrop with soft colour glows, a solid top strip with a brand mark, a status pill and the release version (e.g. v2.3.6), richer verdict colours in the document bar (brown preview, blue valid, red invalid, a slate sheen while verifying), and a gentler verification popup. Motion is brief and turns off for people who prefer reduced motion
- The upload card is a fixed-slot form (PDF file, Password, Preview) that never moves between states: the password field is enabled only when the chosen PDF needs one, which is detected in the browser before anything is uploaded, and Preview stays disabled until there is something to open
- PDFs that only have an owner (permissions) password open without asking for one, even if a password is typed
- A file the browser can't check (damaged, or not a PDF) no longer pretends to need a password: the field becomes optional and Preview stays available
- The file picker is reachable with the keyboard, the password hint is announced to screen readers, and upload errors are announced too
- README shows screenshots of the app (personal details redacted)

### Fixed

- With a signature that has no visible box, the bar title now says to click the page instead of the `?` mark
- A file that isn't a readable PDF gets "This file isn't a readable PDF." instead of an internal qpdf message
- A chosen file restored by the browser (reload, back/forward) is picked up instead of the card showing "No file chosen"

## [2.3.5] - 2026-11-23

### Added

- The top bar and the document bar stay in place while the page preview scrolls

### Fixed

- Print never stays locked when the print stylesheet hangs (it gives up 10 seconds after the page images are ready, with an error)
- After printing in a browser that never reports the dialog closed, the tab title is restored on the next click or key press
- "Open another" while the high-resolution print copy is still being built no longer leaves the old page in it
- A print superseded by "Open another" fails quietly instead of showing an error on the upload screen; no more "unhandled rejection" console noise
- Signed PDFs other than e-Aadhaar: a page whose MediaBox is inherited from its parent, or a signature field with a separate widget, no longer fails the preview; rotated or cropped pages get the click target and the tick in the right place, and on a rotated page the tick turns with the page
- The green stamp on a non-e-Aadhaar PDF names the actual signer; it used to fall back to "DS Unique Identification Authority of India" for any signer. A signer name containing a comma ("Doe, John") is no longer cut short in the bar
- A signature without a visible box can be verified: click anywhere on its page (the bar says so)
- After printing, keyboard focus returns to the page

### Security

- The server only answers requests addressed to `127.0.0.1` or `localhost` (any port, so SSH tunnels and port forwarding still work). This blocks DNS-rebinding attacks

### Removed

- Unused `validate_decrypted_bytes()`, which validated re-saved bytes and so could never be correct

## [2.3.4] - 2026-11-23

### Fixed

- Errors after a PDF is open are now visible. Session expiry, a stopped server, validation errors, a PDF that pdf.js cannot display, and print failures show as an amber line in the top bar instead of silently resetting it. The bar keeps its verdict colour, so an app error is never mistaken for an invalid signature
- An INVALID result no longer names "CCA India 2022" as the trust anchor when no chain to it was established; it shows "Not established"
- `/api/validate` returns 400 for a body that is not a JSON object, has a non-string `sessionId`, or is not UTF-8, instead of dropping the connection
- Print can no longer get stuck: repeated clicks, an error while preparing the print, or opening another PDF mid-print no longer leave the title blank, a print frame attached, or the button dead
- Print uses the 600 DPI copy only once every page is in it, so a multi-page PDF is never printed partially
- A slow reply for a PDF that was already closed ("Open another") is ignored instead of being shown on the next document
- An oversized upload says "File too large" instead of "Cannot reach the server"
- "Cannot reach the server" is now detected in every browser (Safari reported its raw "Load failed")
- The "?" in the preview bar icon is centred, and the bar's sub-line gets its intended smaller style

### Changed

- An INVALID result shows one short reason in the popup and the bar, e.g. "Reason: signer certificate expired (2029-02-03)", "Reason: a certificate in the chain expired (...)" or "Reason: document changed after signing". Dates are in the computer's local time zone. The API report gains a `failureReason` field
- The session-expired message says what to do: click "Open another" and open the PDF again
- No em dashes in UI text

## [2.3.3] - 2026-11-22

### Security

- Disable pdf.js eval (`isEvalSupported: false`) to close CVE-2024-4367, where a crafted font in a PDF could run script in the viewer and fake the green tick
- Send a strict Content-Security-Policy on every response, including stdlib error pages (`script-src 'self'`, `style-src 'self'`, no `'unsafe-eval'` or `'unsafe-inline'`, `frame-ancestors 'none'`), so the browser refuses eval even if pdf.js tried
- Send `X-Content-Type-Options: nosniff`, since `/api/pdf/<sid>` serves uploaded bytes

### Changed

- The print iframe loads `app/static/print-frame.css` and is styled through CSSOM instead of inline styles, which the CSP now blocks
- Print is refused with an error if `print-frame.css` cannot load (for example, the server was stopped), instead of printing unstyled 600 DPI images

## [2.3.2] - 2026-11-01

### Changed

- CCA India trust roots live in `certs/`; stamp reference config lives in `app/stamp-config.default.json`

## [2.3.1] - 2026-11-01

### Added

- Hermetic `unittest` suite for setup/launch scripts, HTTP handlers, CLI, and signature validation (synthetic CA; no real e-Aadhaar)
- Vendored **pdf.js 3.11.174** under `app/static/pdfjs/` so preview does not load scripts from a CDN
- `.gitattributes` so shell scripts stay LF and `.bat` files stay CRLF

### Changed

- Setup tries `python3`, then `python`, and skips a command older than 3.10
- CLI verifier (`verify_aadhaar.py`) uses `app.verify.validate_uploaded_bytes` instead of a second validation loop
- README documents local pdf.js, offline-after-setup, and the test command

### Security

- Reject upload `Content-Length` unless `0 <= length <= 20 MiB` (negative lengths no longer read until EOF)
- Cap `/api/validate` JSON bodies at 64 KiB
- Session store is mutex-protected; invalid ports and bind failures exit with a clear error

### Fixed

- `setup.sh` stored as CRLF could not parse on macOS/Linux
- `everify-app.bat` reported exit code 0 when the Python process failed (`%ERRORLEVEL%` inside parentheses)

## [1.0.0] - 2026-08-29

### Added

- Local web viewer at `http://127.0.0.1:8765/` for password-protected e-Aadhaar PDFs
- Published as **eaadhaar-pdf-signature-verifier** with SEO README and GitHub topics
- Preview-first flow: native `?` stamp from the PDF, then click-to-verify
- Cryptographic validation via pyHanko against bundled **CCA India 2022** trust roots
- Verification details popup (signer, signing time, trust chain, integrity checks)
- Acrobat-style green **Signature valid** stamp overlay (canvas only; original PDF unchanged)
- High-DPI rendering for sharp preview and print
- CLI verifier: `verify_aadhaar.py`
- One-shot setup: `setup.sh` (macOS/Linux) and `setup.bat` (Windows)
- Launch scripts: `everify-app` / `everify-app.bat`
- Platform setup docs in README
- Step-by-step README with mermaid diagrams and disclaimers
- Reference stamp config: `stamp-config.default.json`

### Security

- Validation runs on original uploaded bytes (in-memory decrypt only) to preserve signature integrity
- Server binds to `127.0.0.1` only; no cloud upload
- In-memory sessions expire after 30 minutes

### Fixed

- Incorrect PDF password now returns a clear error instead of crashing the preview server
- Fixed blank screen after clicking OK on the verification popup
- Improved print output with background 600 DPI rendering while keeping screen preview responsive
- Print output no longer includes browser title, URL, date, or page-number headers/footers

### Removed

- Legacy `everify.py` monolithic entry point (use `./everify-app` instead)
- Prototype stamp lab from the public repository (local dev only, gitignored)

[3.0.0]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v3.0.0
[2.3.7]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v2.3.7
[2.3.6]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v2.3.6
[2.3.5]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v2.3.5
[2.3.4]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v2.3.4
[2.3.3]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v2.3.3
[2.3.2]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v2.3.2
[2.3.1]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v2.3.1
[1.0.0]: https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v1.0.0
