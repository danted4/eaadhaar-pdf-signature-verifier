# Offline PDF Signature Verifier (previously e-Aadhaar PDF Signature Verifier)

**Current release: [v3.0.0](https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v3.0.0)** · [Changelog](CHANGELOG.md)

**Offline PDF digital signature validation for e-Aadhaar (Aadhar), DigiLocker, eSign and other Indian signed PDFs**: pyHanko, CCA India roots, Acrobat-style green tick. No upload. Not affiliated with UIDAI or Adobe.

*Screenshots from v2.3.6, before the Signatures panel replaced the top bar.*

![A verified e-Aadhaar in v2.3.6: the green Signature valid tick on the document (personal details redacted)](docs/verified-2.3.6.jpg)

![Three steps in v2.3.6: 1. Choose your e-Aadhaar, 2. Enter its password, 3. Verify (verification details: UIDAI signer, CCA India 2022 trust anchor, integrity intact)](docs/steps-2.3.6.jpg)

Validate the **digital signatures** in your e-Aadhaar, DigiLocker documents, eSign-signed PDFs and other PDFs signed with an Indian DSC, using India's **CCA PKI** trust roots. Everything runs **on your machine**. No cloud, no account.

> **Keywords:** offline PDF signature verifier, e-Aadhaar, Aadhaar, Aadhar, UIDAI, DigiLocker, eSign, DSC, PDF signature, digital signature, PKCS#7, PAdES, pyHanko, CCA India, India PKI, Acrobat alternative, green tick, offline verification.

## Table of contents

- [Why this exists](#why-this-exists)
- [Quick start](#quick-start)
  - [Prerequisites](#prerequisites)
  - [macOS / Linux](#macos--linux)
  - [Windows](#windows)
- [Platform commands](#platform-commands)
- [How to verify your e-Aadhaar (step by step)](#how-to-verify-your-e-aadhaar-step-by-step)
  - [Before you start](#before-you-start)
  - [Part A: One-time install](#part-a-one-time-install)
  - [Part B: Verify in the browser (recommended)](#part-b-verify-in-the-browser-recommended)
  - [Part C: CLI smoke test (optional)](#part-c-cli-smoke-test-optional)
  - [Other signed PDFs](#other-signed-pdfs)
  - [What “valid” means](#what-valid-means)
  - [Troubleshooting](#troubleshooting)
  - [Usage flow (diagram)](#usage-flow-diagram)
- [How validation works](#how-validation-works)
  - [Checks performed (same family as Acrobat)](#checks-performed-same-family-as-acrobat)
- [Acrobat comparison](#acrobat-comparison)
- [Stamp configuration](#stamp-configuration)
- [Project layout](#project-layout)
- [Security & privacy](#security--privacy)
- [Disclaimers](#disclaimers)
- [Contributing](#contributing)
- [Changelog](#changelog)
- [License](#license)
- [Star History](#star-history)

---

## Why this exists

Photocopy shops and government workflows often use **Adobe Acrobat** to:

1. Open a password-protected e-Aadhaar PDF  
2. **Validate** the digital signature (PKCS#7 / certificate chain)  
3. Show the green **“Signature valid”** stamp  
4. Print a copy that looks “verified”

That works, but Acrobat is **heavy**, often **paid**, and **overkill** if you only need signature validation and a correct validity mark. macOS Preview and most browsers show a **?** for Indian PKI signatures even when the document is **cryptographically valid**; they simply do not ship the **CCA India** root certificates or full Adobe-style signature rendering.

This tool is a small, local alternative to Adobe Acrobat for Indian PKI–signed PDFs (e-Aadhaar, DigiLocker, eSign and other DSC-signed documents). It:

- Performs the same **class of cryptographic checks** as Acrobat (via [pyHanko](https://github.com/MatthiasValvekens/pyHanko))  
- Renders an **Acrobat-style green tick** overlay (tuned in the stamp lab)  
- Never modifies your original PDF  

---

## Quick start

### Prerequisites

- **Python 3.10+** (3.11 or 3.12 recommended)  
- macOS, Linux, or Windows with a browser  
- **Git** *(optional)*: only needed to `git clone` the repo. Without Git, download the source code directly:
  1. Open the [latest release](https://github.com/danted4/offline-pdf-signature-verifier/releases/latest) and download **Source code (zip)**.
  2. Extract it (on Windows: right-click → **Extract All**).
  3. Open a terminal in the extracted folder, `offline-pdf-signature-verifier-<version>`, skip the `git clone` and `cd` steps below, and continue with setup.

### macOS / Linux

#### One-time setup

```bash
git clone https://github.com/danted4/offline-pdf-signature-verifier.git
cd offline-pdf-signature-verifier
chmod +x setup.sh
./setup.sh
```

#### Run the viewer

```bash
./everify-app
```

### Windows

Use Command Prompt or PowerShell.

#### One-time setup

```bat
git clone https://github.com/danted4/offline-pdf-signature-verifier.git
cd offline-pdf-signature-verifier
setup.bat
```

#### Run the viewer

```bat
everify-app.bat
```

Open **http://127.0.0.1:8765/** in your browser. Your terminal should show `PDF Signature Verifier at http://127.0.0.1:8765/`.

---

## Platform commands

All commands assume you have already cloned the repo and are inside the `offline-pdf-signature-verifier` folder.

| Task | macOS | Linux | Windows |
|------|-------|-------|---------|
| **Check Python** | `python3 --version` or `python --version` | `python3 --version` or `python --version` | `python3 --version` or `python --version` |
| **One-time setup** | `chmod +x setup.sh && ./setup.sh` | `chmod +x setup.sh && ./setup.sh` | `setup.bat` |
| **Start viewer** | `./everify-app` | `./everify-app` | `everify-app.bat` |
| **Open UI** | http://127.0.0.1:8765/ | http://127.0.0.1:8765/ | http://127.0.0.1:8765/ |
| **Stop server** | `Ctrl+C` in the terminal running the viewer | `Ctrl+C` | `Ctrl+C` in the Command Prompt / PowerShell window |

> **Optional:** for a CLI smoke test, see [Part C](#part-c-cli-smoke-test-optional).

### macOS: full copy-paste

```bash
git clone https://github.com/danted4/offline-pdf-signature-verifier.git
cd offline-pdf-signature-verifier
chmod +x setup.sh && ./setup.sh
./everify-app
```

### Linux: full copy-paste

```bash
git clone https://github.com/danted4/offline-pdf-signature-verifier.git
cd offline-pdf-signature-verifier
chmod +x setup.sh && ./setup.sh
./everify-app
```

### Windows: full copy-paste

Command Prompt or PowerShell:

```bat
git clone https://github.com/danted4/offline-pdf-signature-verifier.git
cd offline-pdf-signature-verifier
setup.bat
everify-app.bat
```

> **Python note:** Setup tries `python3`, then `python`, and skips a command older than 3.10. If neither is Python 3.10+, install it from [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **“Add python.exe to PATH”** during setup.

---

## How to verify your e-Aadhaar (step by step)

### Before you start

You need:

1. An **e-Aadhaar PDF** downloaded from the [UIDAI portal](https://myaadhaar.uidai.gov.in/) (or the official mAadhaar app export).
2. The **PDF password** you chose when downloading (often your name in `CAPS` + birth year, e.g. `NAME1990`). This is **not** your Aadhaar number.
3. A computer with **Python 3.10+** and a web browser.

PDF Signature Verifier checks the **digital signature** UIDAI embedded in that PDF. It does **not** log in to UIDAI or verify your identity online.

---

### Part A: One-time install

**macOS / Linux**

| Step | What to do |
|------|------------|
| **1** | Open a terminal |
| **2** | Clone the repo: `git clone https://github.com/danted4/offline-pdf-signature-verifier.git` |
| **3** | Enter the folder: `cd offline-pdf-signature-verifier` |
| **4** | Run setup: `chmod +x setup.sh && ./setup.sh` |
| **5** | Wait until you see **“Setup complete”** |

**Windows**

| Step | What to do |
|------|------------|
| **1** | Open Command Prompt or PowerShell |
| **2** | Clone the repo: `git clone https://github.com/danted4/offline-pdf-signature-verifier.git` |
| **3** | Enter the folder: `cd offline-pdf-signature-verifier` |
| **4** | Run setup: `setup.bat` |
| **5** | Wait until you see **“Setup complete”** |

If setup fails, run `python3 --version` or `python --version` and confirm it is 3.10 or newer. If neither command works, install Python from [python.org/downloads](https://www.python.org/downloads/).

---

### Part B: Verify in the browser (recommended)

Steps **2–10** are the same on every platform (browser UI). Only **step 1** (start the server) differs; see [Platform commands](#platform-commands).

| Step | What to do | What you should see |
|------|------------|---------------------|
| **1** | Start the viewer (see platform table above) | Terminal prints the local URL |
| **2** | Open **http://127.0.0.1:8765/** in Chrome, Firefox, or Safari | Upload screen |
| **3** | Click **Choose PDF** and select your e-Aadhaar `.pdf` file | File name appears in the **PDF file** field; the app checks (in the browser) whether it needs a password |
| **4** | Type the **PDF password** (first 4 letters of the name in CAPITALS + birth year, e.g. `NAME1990`) | The **Password** field is enabled only when the PDF needs one; otherwise it says no password is needed |
| **5** | Click **Preview** | Document opens with the **Signatures** panel on the right (above the page on narrow windows): "Not verified yet" |
| **6** | Click **Verify signature** in the panel, or click the **yellow ?** signature box (lower left of the Aadhaar page) | Brief “Verifying…”, then the panel turns blue (valid) or red (problems) and a **verification popup** opens |
| **7** | Read the popup (result, signer, signing time, CCA trust chain, revocation, how validation works) | UIDAI signer, **CCA India 2022** trust anchor, integrity checks |
| **8** | Click **OK** (or **Close**). Clicking the signature in the panel reopens the popup | Valid: green **“Signature valid”** tick on the document; problems: the reason in the panel |
| **9** | (Optional) Click **Print** in the panel for a paper copy | Print uses the on-screen view with the green tick overlay |
| **10** | Stop the server with `Ctrl+C`, or click **Open another** to verify a different PDF | |

**Important:** The green tick is drawn **on screen only** for preview/print. Your original PDF file on disk is **never modified**.

---

### Part C: CLI smoke test *(optional)*

> **Optional.** Quick terminal check: same cryptographic validation as Part B, without the browser or green-tick UI. For normal use, stick with [Part B](#part-b-verify-in-the-browser-recommended).

**macOS / Linux:** `.venv/bin/python verify_pdf.py ~/Downloads/EAadhaar_xxxx.pdf -p YOUR_PASSWORD`  
**Windows:** `.venv\Scripts\python verify_pdf.py C:\Users\You\Downloads\EAadhaar_xxxx.pdf -p YOUR_PASSWORD`

Success ends with **`Bottom line: VALID`**, after a short summary for each signature (verdict, reason, revocation). The CLI was called `verify_aadhaar.py` before v3.0.0.

---

### Other signed PDFs

The same steps work for any PDF signed under India's CCA: DigiLocker documents, eSign-signed PDFs, income tax and GST acknowledgements, and PDFs signed with a DSC token. Skip the password if the PDF has none (the app detects this in the browser).

- **Several signatures:** the Signatures panel lists each one. Click an item to jump to it on the page; after verifying it also opens that signature's details. Each signature that passes gets its own tick; one that fails keeps the PDF's own stamp.
- **Older documents:** if a signature's certificate has since expired but the PDF carries a **trusted timestamp** from while it was valid, it is checked as of that timestamp and stays valid. Without a timestamp (every e-Aadhaar), it is checked as of today.
- **Signers outside India's CCA** (for example EU or commercial certificate authorities) are reported as "does not chain to a bundled CCA India root".

---

### What “valid” means

- UIDAI’s certificate signed the PDF and the signature **has not been tampered with**
- The certificate chain reaches a **CCA India** root (India’s root CA), using roots bundled in this project
- The certificates are valid today (or, for a PDF with a trusted timestamp, were valid when it was signed)
- Revocation is **not checked online**; it is checked only when the PDF carries its own revocation data (the popup says which)
- The **date on the stamp** is when UIDAI signed the file, **not** when you ran PDF Signature Verifier

An expired UIDAI certificate is reported with a hint to download a fresh e-Aadhaar: a new download is signed with UIDAI's current certificate.

This is the same **kind** of check Adobe Acrobat performs for “Signature valid” on an e-Aadhaar PDF.

---

### Troubleshooting

| Problem | macOS / Linux | Windows |
|---------|---------------|---------|
| `Cannot reach the server` | Run `./everify-app` first | Run `everify-app.bat` first |
| `python3` / `python` not found | Install 3.10+ from [python.org/downloads](https://www.python.org/downloads/); setup tries `python3` then `python` | Same; tick **Add python.exe to PATH** |
| `PDF is password-protected` / wrong password | Use UIDAI download password, not Aadhaar number | Same |
| `No digital signature found` | File may not be a signed e-Aadhaar PDF | Same |
| Preview shows `?` but won’t turn green | Click **Verify signature** in the panel (or the signature box); read the reason in the panel or popup | Same |
| macOS Preview shows `?` | Expected; use PDF Signature Verifier instead | N/A |

---

### Usage flow (diagram)

1. **Choose PDF**: your e-Aadhaar or another signed PDF  
2. Enter the **PDF password** if asked (for e-Aadhaar: first 4 letters of the name in CAPITALS + birth year)  
3. Click **Preview**: the document opens with the native **?** stamp from the file and the **Signatures** panel  
4. Click **Verify signature** in the panel (on a PDF with several signatures, tick the ones to check and click **Verify all** / **Verify selected**), or **click the ?** signature area: the app validates locally  
5. The panel shows the result, the green **Signature valid** stamp is drawn on each signature that passed (canvas overlay only), and a details popup opens  
6. **Print**: original file on disk is unchanged  

```mermaid
flowchart LR
  A[Choose PDF + password] --> B[Preview + Signatures panel]
  B --> C[Native ? stamp from PDF]
  C --> D[Click ? or Verify ticked signatures]
  D --> E[Local pyHanko validation]
  E --> F{Valid?}
  F -->|Yes| G[Panel turns blue + green tick]
  F -->|No| I[Panel turns red + reason]
  G --> J[Details popup / green Print]
  I --> J
```

---

## How validation works

PDF Signature Verifier is **not** UIDAI authentication (no OTP, no biometric API, no Aadhaar number lookup). It only verifies the **embedded digital signature** on a PDF you already have.

```mermaid
sequenceDiagram
  participant U as Your browser
  participant S as PDF Signature Verifier server (localhost)
  participant P as pyHanko
  participant C as CCA India roots

  U->>S: Upload PDF + password (preview)
  S->>S: Decrypt in memory for display only
  S-->>U: PDF pages + signature widget position

  U->>S: Click ? / Verify → validate
  S->>P: Validate original file bytes
  P->>P: Extract each PKCS#7 signature
  P->>P: Verify digest + signature
  P->>C: Build chain to a CCA India root
  P-->>S: VALID / INVALID per signature (+ timestamp, embedded revocation)
  S-->>U: Report popup + panel + widget metadata
  U->>U: Draw green tick on each valid signature
```

### Checks performed (same family as Acrobat)

| Check | Meaning |
|--------|---------|
| **Digest integrity** | The hash of the signed byte ranges matches the signature (e-Aadhaar: SHA-256) |
| **Signature mechanism** | The signer's algorithm over the digest (e-Aadhaar: RSA PKCS#1 v1.5) |
| **Certificate chain** | Signer cert → intermediates → a bundled **CCA India** trust anchor |
| **Certificate dates** | Valid now, or at a **trusted timestamp** in the signature when the only problem is an expired certificate |
| **Revocation** | Checked only against revocation data embedded in the PDF; nothing is fetched online |
| **Coverage** | Signature covers the document (no disallowed changes) |
| **Signing time** | Time **reported by the signer** at signing (shown on the stamp) |

The date on the green stamp is **when UIDAI signed the PDF**, not when you ran PDF Signature Verifier.

Trust roots shipped with this project are listed with their source and SHA-256 in [`certs/README.md`](certs/README.md): CCA India 2022 and 2022 SPL (current), and the expired CCA India 2014 and 2011 for older timestamped documents. Public certificates from [India PKI / CCA](https://cca.gov.in/root_certificate.html).

---

## Acrobat comparison

| | Adobe Acrobat | PDF Signature Verifier |
|---|---------------|---------|
| Validates Indian PKI / UIDAI chain | Yes | Yes (pyHanko + CCA roots) |
| Other trust lists (Adobe AATL, EU) | Yes | No (CCA India roots only) |
| Online revocation checks | Yes | No (embedded revocation data only) |
| Green “Signature valid” appearance | Yes | Yes (custom renderer, stamp lab tuned) |
| Modifies original PDF | No (validation is read-only) | No (overlay is canvas-only) |
| Install size / cost | Large, often subscription | Small Python app, MIT license |
| Runs offline | Yes | Yes after setup (localhost; pdf.js is vendored) |
| UIDAI authentication API | No | No |

---

## Stamp configuration

Locked green-tick layout lives in `STAMP_CONFIG` inside `app/static/viewer.js`. Reference export: [`app/stamp-config.default.json`](app/stamp-config.default.json).

The interactive stamp tuning lab (`prototype/`) is **local development only** and is not included in the public repository.

---

## Project layout

```
offline-pdf-signature-verifier/
├── app/
│   ├── server.py          # Local HTTP server (127.0.0.1:8765)
│   ├── verify.py          # pyHanko validation + widget geometry
│   ├── stamp-config.default.json
│   └── static/            # Viewer UI, stamp renderer, vendored pdf.js 3.11.174
├── certs/                 # India PKI trust roots (public; see certs/README.md)
├── everify-app            # Launch viewer (macOS / Linux)
├── everify-app.bat        # Launch viewer (Windows)
├── setup.sh               # One-time setup (macOS / Linux)
├── setup.bat              # One-time setup (Windows)
├── verify_pdf.py          # CLI verifier (uses app.verify)
├── tests/                 # Hermetic unittest suite
├── CHANGELOG.md
└── requirements.txt
```

---

## Security & privacy

- **Local only**: server binds to `127.0.0.1`; PDF bytes stay on your machine. The viewer does not load scripts from a CDN: **pdf.js 3.11.174** is vendored at `app/static/pdfjs/` (`pdf.min.js` and `pdf.worker.min.js`) and served from this process.  
- **Script lockdown**: pdf.js runs with eval disabled (`isEvalSupported: false`, closing CVE-2024-4367), and the server sends a strict Content-Security-Policy (`script-src 'self'`, no `unsafe-eval`). A crafted PDF cannot run script in the viewer to fake the green tick.  
- **Offline after setup**: signature validation and PDF rendering do not require the public internet (no cdnjs or other remote script hosts). Setup still needs the network once to install Python packages.  
- **Sessions** expire after 30 minutes (in-memory decrypted copy for the local pdf.js preview)  
- **Validation** uses the **original uploaded bytes** (decrypt in memory only) so signature coverage stays intact  
- **Do not commit real e-Aadhaar PDFs** to git (see `.gitignore`)  

---

## Disclaimers

**Not legal advice.** Read and adapt for your use case.

- **No affiliation**: PDF Signature Verifier is **not** affiliated with, endorsed by, or maintained by **UIDAI** (Unique Identification Authority of India), **Adobe**, **CCA India**, or any government body.  
- **Not UIDAI authentication**: this tool does **not** perform Aadhaar authentication, e-KYC, or identity verification against UIDAI services. It only checks the **digital signature** on a PDF file you provide.  
- **No official status**: a green tick in PDF Signature Verifier means **cryptographic validation succeeded locally**; it does not replace official processes where a specific authority or format is required.  
- **Trademarks**: “Aadhaar”, “UIDAI”, “Adobe”, and “Acrobat” are trademarks of their respective owners. Use of those names here is **descriptive** (identifying the document type and comparison), not as branding or endorsement.  
- **Aadhaar logo**: do not use the UIDAI/Aadhaar logo in forks or derivatives without **written permission** from UIDAI.  
- **Your responsibility**: you are responsible for lawful handling of identity documents, passwords, and printed copies. Comply with applicable law (including India's IT Act and Aadhaar-related regulations) and organisational policies.  
- **Software warranty**: provided **“as is”** under the MIT License; authors are not liable for decisions made based on validation output.  

---

## Contributing

Issues and PRs welcome. Report problems on [GitHub issues](https://github.com/danted4/offline-pdf-signature-verifier/issues) or talk about them on [Discord](https://discord.gg/m2DGuDDx3b) (the app's top strip links both). Please **never** attach or share your e-Aadhaar PDF (or any other signed document of yours), its password, your Aadhaar number, or screenshots or photos of the document, in issues, on Discord or in commits. Send the app version, your OS and browser, and the exact message the app showed instead.

After `./setup.sh` (or `setup.bat`), run:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

## Changelog

See [CHANGELOG.md](CHANGELOG.md). Latest: **v3.0.0**.

---

## License

[MIT](LICENSE)

---

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=danted4/offline-pdf-signature-verifier&type=Date)](https://star-history.com/#danted4/offline-pdf-signature-verifier&Date)
