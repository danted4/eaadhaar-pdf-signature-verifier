"""Vendored pdf.js is local; no CDN fallback."""

from __future__ import annotations

import re
import unittest

from support import REPO_ROOT

CDN = "cdnjs.cloudflare.com"
VERSION = "3.11.174"


STATIC = REPO_ROOT / "app" / "static"


def _strip_js_comments(js: str) -> str:
    """Drop comments so prose cannot satisfy or trip a check.

    A comment must start a line or follow whitespace, so string contents such
    as "image/*" or "https://" are not mistaken for comment openers.
    """
    js = re.sub(r"(?:^|(?<=\s))/\*.*?\*/", "", js, flags=re.S | re.M)
    return re.sub(r"(?:^|(?<=\s))//.*$", "", js, flags=re.M)


def _call_args(code: str, name: str) -> list[str]:
    """Return the full argument text of each `name(...)` call, matching nesting."""
    out = []
    for match in re.finditer(rf"\b{re.escape(name)}\s*\(", code):
        depth, i = 1, match.end()
        while depth and i < len(code):
            depth += {"(": 1, ")": -1}.get(code[i], 0)
            i += 1
        out.append(code[match.end() : i - 1])
    return out


class PdfJsVendorTests(unittest.TestCase):
    def test_files_exist(self) -> None:
        root = REPO_ROOT / "app" / "static" / "pdfjs"
        self.assertTrue((root / "pdf.min.js").is_file())
        self.assertTrue((root / "pdf.worker.min.js").is_file())
        self.assertIn(VERSION, (root / "VERSION").read_text(encoding="utf-8"))

    def test_html_and_viewer_use_local_paths(self) -> None:
        html = (REPO_ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8")
        js = (REPO_ROOT / "app" / "static" / "viewer.js").read_text(encoding="utf-8")
        self.assertNotIn(CDN, html)
        self.assertNotIn(CDN, js)
        self.assertNotIn("https://", html.split("<body", 1)[0])
        self.assertIn("/static/pdfjs/pdf.min.js", html)
        self.assertIn("/static/pdfjs/pdf.worker.min.js", js)

    def test_viewer_disables_pdfjs_eval(self) -> None:
        # CVE-2024-4367: pdf.js 3.11.174 compiles font matrices with eval
        # unless isEvalSupported is false. Comments are stripped so a comment
        # that mentions the option cannot satisfy the check.
        code = _strip_js_comments((STATIC / "viewer.js").read_text(encoding="utf-8"))
        calls = _call_args(code, "getDocument")
        self.assertTrue(calls, "no pdfjsLib.getDocument call found")
        for args in calls:
            with self.subTest(args=args):
                self.assertRegex(args, r"^\s*\{[\s\S]*\}\s*$", "getDocument must take an object literal")
                self.assertRegex(args, r"\bisEvalSupported\s*:\s*false\b")
                # A spread could override the option at runtime.
                self.assertNotIn("...", args)

    def test_no_inline_styles(self) -> None:
        # The CSP has style-src 'self' (no 'unsafe-inline'), so inline <style>
        # blocks and style attributes would be silently dropped.
        files = sorted(STATIC.glob("*.js")) + [STATIC / "index.html"]
        self.assertIn(STATIC / "viewer.js", files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".js":
                text = _strip_js_comments(text)
            with self.subTest(path.name):
                self.assertNotRegex(text, r"<style\b")
                self.assertNotRegex(text, r"""setAttribute\(\s*["']style["']""")
                self.assertNotRegex(text, r"""\sstyle\s*=\s*["']""")
        self.assertIn("/static/print-frame.css", (STATIC / "viewer.js").read_text(encoding="utf-8"))
        self.assertTrue((STATIC / "print-frame.css").is_file())

    def test_ui_strings_have_no_em_dashes(self) -> None:
        # User-facing text only. stamp-render.js's tick-point labels are for
        # the stamp lab and mirror prototype/stamp-render.js, so they're exempt.
        for path in (STATIC / "viewer.js", STATIC / "index.html"):
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".js":
                text = _strip_js_comments(text)
            with self.subTest(path.name):
                self.assertNotIn("\u2014", text)

    def test_signatures_panel_structure(self) -> None:
        # The document bar is gone (3.0.0): the panel holds the result card,
        # one Verify button, the list, the actions and the Messages box.
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("docbar", html)
        self.assertRegex(html, r'<aside id="sigpanel" class="sigpanel" aria-label="Signatures">')
        self.assertRegex(html, r'<div id="resultCard" class="result-card neutral">')
        self.assertRegex(html, r'<button type="button" id="verifyBtn"')
        self.assertRegex(html, r'<ul id="sigList" class="siglist">')
        # Print is never truly disabled, so a click can explain what to do.
        self.assertRegex(html, r'<button type="button" id="print" class="print-btn" aria-disabled="true" title="Verify at least one signature first">')
        self.assertRegex(html, r'<input type="checkbox" id="selectAll">')
        self.assertRegex(html, r'<p id="printNote" class="print-note" role="status" hidden>')
        self.assertRegex(html, r'<button type="button" id="again"')
        # Post-preview errors render here (showError in viewer.js); role=alert
        # makes screen readers announce them.
        self.assertRegex(html, r'<div id="messages" class="messages" role="alert" hidden>')
        js = _strip_js_comments((STATIC / "viewer.js").read_text(encoding="utf-8"))
        self.assertNotIn("docbar", js)
        self.assertIn("messagesEl.textContent = msg", js)
        # Signature items are real buttons, so keyboard users can reach them.
        self.assertIn('button.className = `sig-item ${status}`', js)
        # One checkbox per signature left to verify, each with an accessible name.
        self.assertIn('box.setAttribute("aria-label", `Select signature ${index + 1} to verify`)', js)

    def test_ticks_are_per_signature(self) -> None:
        js = _strip_js_comments((STATIC / "viewer.js").read_text(encoding="utf-8"))
        calls = _call_args(js, "drawValidityMark")
        uses = [c for c in calls if not c.strip().startswith("ctx, widget, viewport, valid")]
        self.assertTrue(uses)
        for args in uses:
            with self.subTest(args=args):
                self.assertIn("shownValid(index)", args)
        shown = re.search(r"function shownValid\(index\) \{([\s\S]*?)\n\}", js)
        self.assertIsNotNone(shown)
        # Verified by the user and passed: nothing else gets a tick.
        self.assertIn("app.verified.has(index) && app.widgets[index]?.valid === true", shown.group(1))

    def test_stamp_fallback_never_claims_uidai(self) -> None:
        # bodyLines() falls back when a PDF has no Acrobat body lines (never an
        # e-Aadhaar). It must name the real signer, not UIDAI.
        js = _strip_js_comments((STATIC / "viewer.js").read_text(encoding="utf-8"))
        body = re.search(r"function bodyLines\(widget\) \{([\s\S]*?)\n\}", js)
        self.assertIsNotNone(body, "bodyLines() not found")
        self.assertNotIn("Identification Authority", body.group(1))
        self.assertIn("cnFromSigner(widget.signer)", body.group(1))
        # The PDF's own stamp text is used only when it names the verified
        # signer; otherwise the tick would sit beside whatever the PDF claims.
        self.assertIn("linesNameSigner(ap.n2Lines, signer)", body.group(1))

    def test_layout_breakpoint_matches_between_css_and_js(self) -> None:
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        js = _strip_js_comments((STATIC / "viewer.js").read_text(encoding="utf-8"))
        self.assertIn("@media (max-width: 899px) {", css)
        self.assertIn('window.matchMedia("(max-width: 899px)")', js)

    def test_verdict_waits_for_pages_before_redraw_and_print(self) -> None:
        # Verify can be pressed mid-render: the redraw and the print copy must
        # wait for the first render, and the popup must not wait for either.
        js = _strip_js_comments((STATIC / "viewer.js").read_text(encoding="utf-8"))
        finish = re.search(r"async function finishValidation\(sid\) \{([\s\S]*?)\n\}", js)
        self.assertIsNotNone(finish)
        body = finish.group(1)
        self.assertLess(body.index("await app.pagesReady"), body.index("redrawAllSheets()"))
        self.assertLess(body.index("redrawAllSheets()"), body.index("schedulePrintStore()"))
        # One redraw at a time (two verifications close together).
        self.assertLess(body.index("await previous"), body.index("await app.pagesReady"))
        # Only the last queued redraw enables Print and builds the print copy.
        self.assertLess(body.index("if (pendingRedraws > 1) return;"), body.index("app.ticksReady = true"))
        self.assertIn("pendingRedraws -= 1", body[body.index("finally"):])
        sched = re.search(r"function schedulePrintStore\(\) \{([\s\S]*?)\n\}", js)
        self.assertIn("printStoreComplete = false", sched.group(1))
        run = re.search(r"applyValidation\(payload, indices\);\s*showValidationModal\(payload, [^;]*\);\s*finishValidation\(sid\);", js)
        self.assertIsNotNone(run, "popup must open before the redraw, which runs after")

    def test_header_and_panel_are_sticky(self) -> None:
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        for selector in (".chrome", ".sigpanel"):
            block = re.search(re.escape(selector) + r" \{([^}]*)\}", css)
            self.assertIsNotNone(block, selector)
            self.assertIn("position: sticky", block.group(1), selector)
        self.assertRegex(css, r"\.sigpanel \{[^}]*top: var\(--chrome-h\)")
        self.assertRegex(css, r"\.sigpanel \{[^}]*width|grid-template-columns: minmax\(0, 1fr\) 300px")
        self.assertNotIn(".docbar", css)

    def test_brand_byline_links(self) -> None:
        # "v3.0.0 · by danted4" (shared danted4 format): the version links to
        # its release page, danted4 to the GitHub profile; both new tab.
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        release = "https://github.com/danted4/offline-pdf-signature-verifier/releases/tag/v__APP_VERSION__"
        version = re.search(r'<a class="brand-link"([^>]*)>v__APP_VERSION__<span class="visually-hidden">', html)
        self.assertIsNotNone(version)
        self.assertIn(f'href="{release}"', version.group(1))
        self.assertIn(f'title="What\'s new in v__APP_VERSION__&#10;{release}"', version.group(1))
        owner = re.search(r'<a class="brand-link"([^>]*)>danted4<span class="visually-hidden">', html)
        self.assertIsNotNone(owner)
        self.assertIn('href="https://github.com/danted4"', owner.group(1))
        self.assertIn('title="danted4 on GitHub&#10;https://github.com/danted4"', owner.group(1))
        for attrs in (version.group(1), owner.group(1)):
            self.assertIn('target="_blank"', attrs)
            self.assertIn('rel="noopener noreferrer"', attrs)
        self.assertIn('<span aria-hidden="true"> · </span>by ', html)
        self.assertIn("<title>PDF Signature Verifier</title>", html)
        self.assertNotIn('class="hint"', html)
        self.assertNotIn("brand-version", html)

    def test_form_slots_are_fixed(self) -> None:
        # Fixed slots: the password field is always present but starts disabled
        # (enabled only once pdf.js says the PDF needs one), and Preview is
        # always present but starts disabled; nothing is shown or hidden.
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r'<input type="password" id="password"[^>]*\bdisabled>')
        self.assertRegex(html, r'<button type="submit" id="previewBtn"[^>]*\bdisabled>')
        self.assertNotRegex(html, r'id="(password|previewBtn|passwordField|filePick)"[^>]*\bhidden\b')
        js = _strip_js_comments((STATIC / "viewer.js").read_text(encoding="utf-8"))
        self.assertIn('err?.name === "PasswordException"', js)

    def test_upload_form_accessibility(self) -> None:
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertRegex(html, r'<input type="password" id="password"[^>]*aria-describedby="passwordHint"')
        self.assertRegex(html, r'<p id="passwordHint"[^>]*aria-live="polite"')
        self.assertRegex(html, r'<p id="error"[^>]*role="alert"')
        # display:none would take the file input out of the tab order.
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        self.assertNotRegex(css, r"\.file input \{[^}]*display:\s*none")

    def test_community_links(self) -> None:
        # Header links shared with the other danted4 apps: GitHub goes to the
        # issues page, Discord to the server's permanent invite (never a
        # discord.com/channels link, which only opens for existing members).
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        links = re.findall(r'<a class="community-link"([^>]*)>(.*?)</a>', html, flags=re.S)
        expected = {
            "GitHub": "https://github.com/danted4/offline-pdf-signature-verifier/issues",
            "Discord": "https://discord.gg/m2DGuDDx3b",
        }
        names = []
        for attrs, inner in links:
            match = re.search(r'<span class="community-name">([^<]+)</span>', inner)
            self.assertIsNotNone(match, f"community link without a name span: {inner[-120:]}")
            name = match.group(1)
            names.append(name)
            with self.subTest(name):
                self.assertIn(name, expected)
                url = expected[name]
                self.assertIn(f'href="{url}"', attrs)
                self.assertIn(f'title="{url}"', attrs)
                self.assertIn('target="_blank"', attrs)
                self.assertIn('rel="noopener noreferrer"', attrs)
                self.assertRegex(inner, r'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="[^"]+"/></svg>')
                self.assertIn('<span class="visually-hidden"> (opens in a new tab)</span>', inner)
        self.assertEqual(sorted(names), sorted(expected))
        self.assertNotIn("discord.com/channels", html)
        css = (STATIC / "styles.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"\.community-link:hover,\s*\.community-link:focus-visible \{")
        # The header (and so the links) never prints: .chrome must be in a
        # display:none rule inside the @media print block itself.
        start = css.index("@media print {")
        depth, i = 0, start
        while True:
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            i += 1
            if depth == 0 and css[i - 1] == "}":
                break
        print_block = css[start:i]
        hidden = [sel for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", print_block) if "display: none" in body]
        for selector in (".chrome", ".sigpanel"):
            self.assertTrue(
                any(selector in [s.strip() for s in sel.split(",")] for sel in hidden),
                f"{selector} is not hidden in @media print",
            )

    def test_issue_template_warns_about_personal_data(self) -> None:
        # The strip invites reports; the template must tell people not to
        # attach the e-Aadhaar, its password or the Aadhaar number.
        template = (REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml").read_text(encoding="utf-8")
        self.assertIn("Never attach or screenshot your e-Aadhaar, its password or your Aadhaar number", template)
        self.assertRegex(template, r"id: privacy[\s\S]*?required: true")
        config = (REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "config.yml").read_text(encoding="utf-8")
        self.assertIn("blank_issues_enabled: false", config)

    def test_client_upload_cap_matches_server(self) -> None:
        import sys

        sys.path.insert(0, str(REPO_ROOT / "app"))
        import server  # noqa: E402

        js = (STATIC / "viewer.js").read_text(encoding="utf-8")
        match = re.search(r"const MAX_UPLOAD_BYTES = ([\d\s*]+);", js)
        self.assertIsNotNone(match, "MAX_UPLOAD_BYTES not found in viewer.js")
        factors = [int(f) for f in match.group(1).split("*")]
        product = 1
        for f in factors:
            product *= f
        self.assertEqual(product, server.MAX_UPLOAD_BYTES)


if __name__ == "__main__":
    unittest.main()
