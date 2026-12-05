/* global pdfjsLib */
import {
  drawStamp,
  buildValidStream,
  DS_UNKNOWN,
  FORM_W,
} from "./stamp-render.js";

pdfjsLib.GlobalWorkerOptions.workerSrc = "/static/pdfjs/pdf.worker.min.js";

/** Locked stamp layout from stamp lab (version 4). */
const STAMP_CONFIG = {
  globalScale: 1.23,
  stampOffsetX: -3.3,
  stampOffsetY: -0.7,
  n4: {
    x: 6,
    y: 23.2,
    fontSize: 5.15,
    fontWeight: 360,
    textValid: "Signature valid",
    textInvalid: "Signature Not Verified",
  },
  n2: {
    x: 7.1,
    fontSize: 2.4,
    fontWeight: 400,
    lineHeight: 2.1,
    yOffset: 0,
    ys: [17.9, 15.8, 13.7, 11.6, 9.5],
    lines: [
      "Digitally signed by DS Unique",
      "Identification Authority of India",
      "06",
      "Date: 2026.08.28 10:57:17",
      "IST",
    ],
  },
  n1: { tx: 5.4, ty: 2.8, scale: 0.27, flipY: true },
  tick: {
    points100: [
      [24.68, 47.88],
      [16.26, 58.5],
      [44.2, 84.3],
      [42.8, 67.2],
      [90.6, 21.5],
      [77.1, 12.9],
      [40.1, 81.1],
    ],
    mapScale: 7,
    mapOx: 200,
    mapOy: 100,
    shadowDx: 16,
    shadowDy: 21,
    shadowColor: "#000000",
    fillColor: "#00a651",
    borderWidth: 8.5,
    borderColor: "#000000",
  },
};

const DISPLAY_SCALE = 2;
const RENDER_SCALE = () =>
  Math.min(6, Math.max(4, Math.round(window.devicePixelRatio * 2)));
const PRINT_RENDER_SCALE = 600 / 72;

let printBuildToken = 0;
/** True once the 600 DPI print copy holds every page (see printSourceCanvases). */
let printStoreComplete = false;
/** True from a Print click until print() returns or fails; blocks re-entry. */
let printing = false;
/** Bumped by each print and by resetApp, so a stale print never opens. */
let printToken = 0;
/** The real title; a print whose afterprint never fires must not leave " ". */
const PAGE_TITLE = document.title;
/** A print stylesheet that neither loads nor errors (hung server) gives up after this. */
const PRINT_STYLES_TIMEOUT_MS = 10000;
/** Same cap as the server's MAX_UPLOAD_BYTES; checked before uploading. */
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
/** Room for the multipart envelope (boundaries, headers, password), which the
 *  server counts in Content-Length on top of the file itself. */
const MULTIPART_OVERHEAD = 16 * 1024;
const fileTooBig = (file) => file.size + MULTIPART_OVERHEAD > MAX_UPLOAD_BYTES;
const printStoreEl = () => document.getElementById("print-store");

const form = document.getElementById("form");
const errorEl = document.getElementById("error");
const upload = document.getElementById("upload");
const workspace = document.getElementById("workspace");
const pagesEl = document.getElementById("pages");
const resultCard = document.getElementById("resultCard");
const resultTitle = document.getElementById("resultTitle");
const resultSub = document.getElementById("resultSub");
const resultHint = document.getElementById("resultHint");
const verifyBtn = document.getElementById("verifyBtn");
const sigListWrap = document.getElementById("sigListWrap");
const sigListSummary = document.getElementById("sigListSummary");
const sigList = document.getElementById("sigList");
const messagesEl = document.getElementById("messages");
const printBtn = document.getElementById("print");
const pdfInput = document.getElementById("pdf");
const filePick = document.getElementById("filePick");
const fileLabel = document.getElementById("fileLabel");
const fileChosen = document.getElementById("fileChosen");
const passwordField = document.getElementById("passwordField");
const passwordHint = document.getElementById("passwordHint");
const passwordInput = document.getElementById("password");
const previewBtn = document.getElementById("previewBtn");
const validationModal = document.getElementById("validationModal");
const validationModalHeader = document.getElementById("validationModalHeader");
const validationModalTitle = document.getElementById("validationModalTitle");
const validationModalLead = document.getElementById("validationModalLead");
const validationModalBody = document.getElementById("validationModalBody");
const validationModalAction = document.getElementById("validationModalAction");

/**
 * lastValidation keeps the whole /api/validate reply so Details (and the
 * signature items) can reopen the popup after it was closed.
 * @type {{ sessionId: string|null, widgets: object[], validated: boolean, valid: boolean|null, validating: boolean, verifyFailed: boolean, pdfDoc: object|null, sheets: object[], lastValidation: object|null, pagesReady: Promise<void>, ticksReady: boolean }}
 */
const app = {
  sessionId: null,
  widgets: [],
  validated: false,
  valid: null,
  validating: false,
  verifyFailed: false,
  pdfDoc: null,
  sheets: [],
  lastValidation: null,
  /** Resolves when every page has had its first render (see openPreview). */
  pagesReady: Promise.resolve(),
  /** True once the verdict's ticks are on the pages; Print waits for it. */
  ticksReady: false,
};

function formatBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

/** The file field never moves: only its text and colour change. */
function updateFileChosen() {
  const file = pdfInput.files[0];
  filePick.classList.toggle("has-file", Boolean(file));
  fileLabel.textContent = file ? "Change" : "Choose PDF";
  fileChosen.textContent = file ? `${file.name} (${formatBytes(file.size)})` : "No file chosen";
  fileChosen.title = file ? file.name : "";
}

pdfInput.addEventListener("change", onFileChosen);

/** Bumped per file pick, so a slow check for an earlier file can't win. */
let fileCheckToken = 0;

/**
 * Password field state. The field is always in the layout (so nothing jumps);
 * it is enabled only when pdf.js (in the browser, nothing uploaded) says the
 * picked PDF needs a password.
 *   idle: no file yet · checking · needed · not-needed · too-big
 */
let passwordState = "idle";

const PASSWORD_HINTS = {
  idle: "Choose a PDF first.",
  checking: "Checking PDF…",
  needed: "For e-Aadhaar: the first 4 letters of the name in CAPITALS plus the birth year, e.g. NAME1990.",
  "not-needed": "No password needed to open this PDF.",
  unknown: "Couldn't check this file. Enter its password if it has one.",
  "too-big": "This file is over the 20 MB limit.",
};

/** States in which the password field can be typed into. */
const PASSWORD_EDITABLE = new Set(["needed", "unknown"]);

function setPasswordState(state) {
  passwordState = state;
  const editable = PASSWORD_EDITABLE.has(state);
  passwordField.dataset.state = state;
  passwordInput.disabled = !editable;
  passwordInput.required = state === "needed";
  passwordInput.placeholder = state === "not-needed" ? "Not needed" : "PDF password";
  if (!editable) passwordInput.value = "";
  passwordHint.textContent = PASSWORD_HINTS[state];
  // The hint is one fixed line (it may be cut on narrow screens): full text on hover.
  passwordHint.title = PASSWORD_HINTS[state];
  updatePreviewButton();
}

async function onFileChosen() {
  updateFileChosen();
  errorEl.hidden = true;
  passwordInput.value = "";
  const token = ++fileCheckToken;
  const file = pdfInput.files[0];
  if (!file) {
    setPasswordState("idle");
    return;
  }
  if (fileTooBig(file)) {
    setPasswordState("too-big");
    showError(new Error("File too large. The limit is 20 MB."));
    return;
  }
  setPasswordState("checking");
  let state;
  try {
    state = (await pdfNeedsPassword(file)) ? "needed" : "not-needed";
  } catch {
    // Not a PDF pdf.js can read (damaged, or not a PDF at all): don't invent a
    // password requirement. Let the user try, with or without one; the server
    // gives the real error.
    state = "unknown";
  }
  if (token !== fileCheckToken) return;
  setPasswordState(state);
  (state === "needed" ? passwordInput : previewBtn).focus();
}

/** Preview is always shown; it is enabled only when there is something to open. */
function updatePreviewButton() {
  const ready =
    passwordState === "not-needed" ||
    passwordState === "unknown" ||
    (passwordState === "needed" && passwordInput.value.length > 0);
  previewBtn.disabled = !ready;
}

passwordInput.addEventListener("input", updatePreviewButton);

// Compute the form state once at load, and again when the page comes back from
// the back/forward cache: browsers can restore a chosen file without firing
// "change", which would leave the card showing "No file chosen".
onFileChosen();
window.addEventListener("pageshow", (event) => {
  if (event.persisted) onFileChosen();
});

async function pdfNeedsPassword(file) {
  const data = new Uint8Array(await file.arrayBuffer());
  // Without an onPassword handler pdf.js rejects with PasswordException when
  // the PDF has an open password; owner-only (permissions) PDFs just open.
  const task = pdfjsLib.getDocument({ data, isEvalSupported: false });
  try {
    const doc = await task.promise;
    await doc.destroy();
    return false;
  } catch (err) {
    if (err?.name === "PasswordException") return true;
    throw err;
  } finally {
    task.destroy();
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorEl.hidden = true;
  const file = pdfInput.files[0];
  const password = PASSWORD_EDITABLE.has(passwordState) ? passwordInput.value : "";
  if (!file) return;
  // The server rejects bigger uploads without reading them and closes the
  // connection, which fetch can report as "Cannot reach the server".
  if (fileTooBig(file)) {
    showError(new Error("File too large. The limit is 20 MB."));
    return;
  }

  const data = new FormData();
  data.append("pdf", file);
  data.append("password", password);

  try {
    const payload = await fetchJson("/api/preview", { method: "POST", body: data }, "Could not open PDF");
    await openPreview(payload);
  } catch (err) {
    showError(err);
  }
});

document.getElementById("again").addEventListener("click", () => {
  workspace.hidden = true;
  upload.hidden = false;
  pagesEl.innerHTML = "";
  pdfInput.value = "";
  onFileChosen();
  resetApp();
});

printBtn.addEventListener("click", () => {
  if (!app.validated || printing) return;
  clearAlert();
  printDocument();
});

// Verify all / Retry before a result, Details (reopen the popup) after.
verifyBtn.addEventListener("click", () => {
  if (app.validated) {
    if (app.lastValidation) showValidationModal(app.lastValidation, { trigger: verifyBtn });
    return;
  }
  runValidation(verifyBtn);
});

/** The same query as the stacked layout in styles.css, so the two never disagree
 *  (a fractional width such as 899.5px at browser zoom). Wide = not narrow. */
const NARROW_LAYOUT = window.matchMedia("(max-width: 899px)");
const isWide = () => !NARROW_LAYOUT.matches;
function syncSigListOpen() {
  sigListWrap.open = isWide();
  // On the side panel the summary is only a heading: keep it out of the tab order.
  sigListSummary.tabIndex = isWide() ? -1 : 0;
}
NARROW_LAYOUT.addEventListener("change", syncSigListOpen);
syncSigListOpen();
sigListSummary.addEventListener("click", (event) => {
  // On the side panel the list is not collapsible; the summary is a heading.
  if (isWide()) event.preventDefault();
});

/** Thrown when fetch itself fails (server stopped, port closed). */
class ServerUnreachableError extends Error {}

/**
 * fetch + JSON with readable errors. Any TypeError from fetch is a network
 * failure (Chrome: "Failed to fetch", Safari: "Load failed", Firefox:
 * "NetworkError ..."), so don't match on the browser's wording.
 */
async function fetchJson(url, options, fallbackError) {
  let res;
  try {
    res = await fetch(url, options);
  } catch (err) {
    if (err instanceof TypeError) throw new ServerUnreachableError(err.message);
    throw err;
  }
  let payload;
  try {
    payload = await res.json();
  } catch {
    throw new Error(`Unexpected response from the server (HTTP ${res.status})`);
  }
  if (!res.ok) throw new Error(payload?.error || fallbackError);
  return payload;
}

function printSourceCanvases() {
  const store = printStoreEl();
  // Use the 600 DPI copy only once it holds every page; while it is still
  // building (or if building failed) print the on-screen pages instead.
  if (printStoreComplete && store?.children.length) {
    return [...store.querySelectorAll("canvas")];
  }
  return [...pagesEl.querySelectorAll("canvas")];
}

/** Remove print frames left behind (e.g. afterprint never fired) and the blank title. */
function removePrintFrames() {
  document.querySelectorAll("iframe[data-print-frame]").forEach((frame) => frame.remove());
  document.title = PAGE_TITLE;
}

function printDocument() {
  const canvases = printSourceCanvases();
  if (!canvases.length) return;
  removePrintFrames();
  const token = ++printToken;
  printing = true;

  let iframe = null;
  let win = null;
  let cleanedUp = false;
  // Where afterprint never fires, restore the title and drop the frame on the
  // user's next click or key press instead of leaving " " in the tab.
  const onNextInteraction = () => cleanup();
  const cleanup = () => {
    cleanedUp = true;
    if (token === printToken) {
      printing = false;
      document.title = PAGE_TITLE;
    }
    iframe?.remove();
    win?.removeEventListener("afterprint", cleanup);
    document.removeEventListener("pointerdown", onNextInteraction, true);
    document.removeEventListener("keydown", onNextInteraction, true);
  };
  const fail = (err) => {
    cleanup();
    // A print superseded by "Open another" or a newer print fails quietly.
    if (token !== printToken) return;
    const msg = err?.message || String(err);
    showError(new Error(msg.startsWith("Could not") ? msg : `Could not print: ${msg}`));
  };

  // Any throw here (doc.write, a huge toDataURL, ...) must not leave Print
  // locked, the title blank, or a frame attached.
  try {
    // CSP has no 'unsafe-inline' for styles: use CSSOM for the iframe and a
    // same-origin stylesheet (not an inline <style>) inside it.
    iframe = document.createElement("iframe");
    iframe.dataset.printFrame = "";
    iframe.style.cssText =
      "position:fixed;right:0;bottom:0;width:0;height:0;border:0;opacity:0;pointer-events:none";
    document.body.appendChild(iframe);

    win = iframe.contentWindow;
    const doc = win.document;
    doc.open();
    doc.write(`<!DOCTYPE html><html><head><meta charset="utf-8"><title> </title>
<link rel="stylesheet" href="/static/print-frame.css"></head><body></body></html>`);
    doc.close();
    const sheet = doc.querySelector("link[rel=stylesheet]");
    if (!sheet) throw new Error("Could not prepare the print view.");
    // Without these rules the 600 DPI images print at natural size (a corner
    // per sheet), so refuse to print rather than waste paper.
    let armSheetTimeout = () => {};
    const sheetReady = sheet.sheet
      ? Promise.resolve()
      : new Promise((resolve, reject) => {
          let timer = null;
          const stylesFailed = () =>
            reject(new Error("Could not load print styles. Is the app still running?"));
          sheet.onload = () => {
            clearTimeout(timer);
            resolve();
          };
          sheet.onerror = () => {
            clearTimeout(timer);
            stylesFailed();
          };
          // A hung server never fires load or error; don't leave Print locked.
          // Armed only after the (synchronous, possibly slow) image encoding
          // below, so a long encode can't beat an already-queued load event.
          armSheetTimeout = () => {
            timer = setTimeout(
              () => (sheet.sheet ? resolve() : stylesFailed()),
              PRINT_STYLES_TIMEOUT_MS,
            );
          };
        });
    // Real handling is the Promise.all below; this only keeps a rejection from
    // being "unhandled" if the canvas loop throws before that is attached.
    sheetReady.catch(() => {});

    for (const canvas of canvases) {
      const img = doc.createElement("img");
      img.src = canvas.toDataURL("image/png");
      doc.body.appendChild(img);
    }
    armSheetTimeout();
    const imagesReady = Promise.all(
      [...doc.images].map((img) =>
        img.complete
          ? null
          : new Promise((resolve) => {
              img.onload = resolve;
              img.onerror = resolve;
            }),
      ),
    );

    document.title = " ";
    win.addEventListener("afterprint", cleanup);

    Promise.all([sheetReady, imagesReady])
      .then(() => {
        if (token !== printToken) {
          // "Open another" or a newer print happened while we waited.
          cleanup();
          return;
        }
        try {
          win.focus();
          win.print();
          printBtn.focus({ preventScroll: true });
          if (!cleanedUp) {
            document.addEventListener("pointerdown", onNextInteraction, { capture: true, once: true });
            document.addEventListener("keydown", onNextInteraction, { capture: true, once: true });
          }
        } finally {
          // print() returns once the dialog is up or closed; afterprint may
          // never fire in some browsers, so don't leave Print locked.
          if (token === printToken) printing = false;
        }
      })
      .catch(fail);
  } catch (err) {
    fail(err);
  }
}

/**
 * Show an app error where the user can see it: the red line on the upload
 * screen, or the amber Messages box in the Signatures panel once a PDF is
 * open. A message never changes the result card's verdict.
 */
function showError(err) {
  const onDocument = !workspace.hidden;
  let msg = err?.message || String(err);
  if (err instanceof ServerUnreachableError) {
    msg = onDocument
      ? "Cannot reach the server. Start the app again, then open the PDF again."
      : "Cannot reach the server. Run ./everify-app in the project folder, then refresh this page.";
  }
  if (onDocument) {
    messagesEl.textContent = msg;
    messagesEl.hidden = false;
  } else {
    errorEl.textContent = msg;
    errorEl.hidden = false;
  }
}

function clearAlert() {
  messagesEl.textContent = "";
  messagesEl.hidden = true;
  errorEl.hidden = true;
}

function resetApp() {
  app.sessionId = null;
  app.widgets = [];
  app.validated = false;
  app.valid = null;
  app.validating = false;
  app.verifyFailed = false;
  app.pdfDoc = null;
  app.sheets = [];
  app.lastValidation = null;
  app.pagesReady = Promise.resolve();
  app.ticksReady = false;
  modalTrigger = null;
  printing = false;
  printToken += 1;
  removePrintFrames();
  clearPrintStore();
  clearAlert();
  hideValidationModal();
}

function clearPrintStore() {
  printBuildToken += 1;
  printStoreComplete = false;
  printStoreEl()?.replaceChildren();
}

function schedulePrintStore() {
  printBuildToken += 1;
  const token = printBuildToken;
  const run = () => {
    // A failed build leaves printStoreComplete false, so Print falls back to
    // the on-screen pages: still complete, just at screen resolution.
    buildPrintStore(token).catch((err) => console.warn("Print copy not built:", err));
  };
  if (typeof requestIdleCallback === "function") {
    requestIdleCallback(run, { timeout: 3000 });
  } else {
    setTimeout(run, 300);
  }
}

async function buildPrintStore(token) {
  const store = printStoreEl();
  if (!store || !app.pdfDoc || !app.validated || token !== printBuildToken) return;
  printStoreComplete = false;
  store.replaceChildren();

  for (const sheet of app.sheets) {
    if (token !== printBuildToken) return;
    const viewport = sheet.page.getViewport({ scale: PRINT_RENDER_SCALE });
    const canvas = document.createElement("canvas");
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    const ctx = canvas.getContext("2d");
    await sheet.page.render({ canvasContext: ctx, viewport }).promise;
    // "Open another" may have cleared the store while this page rendered.
    if (token !== printBuildToken) return;

    // Ticks only on the signatures that passed; failing ones keep the
    // PDF's own stamp, as on screen.
    for (const widget of app.widgets) {
      if (widget.pageIndex !== sheet.pageIndex) continue;
      drawValidityMark(ctx, widget, viewport, widget.valid === true);
    }

    const wrap = document.createElement("div");
    wrap.className = "sheet";
    wrap.appendChild(canvas);
    store.appendChild(wrap);
  }
  if (token === printBuildToken) printStoreComplete = true;
}

const UIDAI_SITE = "myaadhaar.uidai.gov.in";

/** Hint text with the UIDAI site as a real link (built as DOM nodes, never HTML). */
function fillHint(el, hint) {
  el.replaceChildren();
  el.hidden = !hint;
  if (!hint) return;
  const at = hint.indexOf(UIDAI_SITE);
  if (at < 0) {
    el.textContent = hint;
    return;
  }
  const link = document.createElement("a");
  link.href = `https://${UIDAI_SITE}/`;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = UIDAI_SITE;
  const hidden = document.createElement("span");
  hidden.className = "visually-hidden";
  hidden.textContent = " (opens in a new tab)";
  link.appendChild(hidden);
  el.append(hint.slice(0, at), link, hint.slice(at + UIDAI_SITE.length));
}

function plural(n, one, many) {
  return n === 1 ? one : many;
}

/** Print waits for the verdict and for its ticks to be on the pages. */
function updatePrintButton() {
  const ready = app.validated && app.ticksReady;
  printBtn.disabled = !ready;
  printBtn.title = ready ? "" : app.validated ? "Drawing the verification marks…" : "Verify the signature first";
}

/** Everything in the Signatures panel: result card, list and Print. */
function renderPanel() {
  const count = app.widgets.length;
  resultCard.classList.remove("neutral", "validating", "valid", "invalid", "failed");
  updatePrintButton();
  verifyBtn.disabled = app.validating;
  fillHint(resultHint, null);

  if (app.validating) {
    resultCard.classList.add("validating");
    resultTitle.textContent = "Verifying…";
    resultSub.textContent = `Checking ${count} ${plural(count, "signature", "signatures")}`;
    verifyBtn.textContent = plural(count, "Verify signature", "Verify all");
  } else if (!app.validated && app.verifyFailed) {
    resultCard.classList.add("failed");
    resultTitle.textContent = "Couldn't verify";
    resultSub.textContent = "See the message below.";
    verifyBtn.textContent = "Retry";
  } else if (!app.validated) {
    resultCard.classList.add("neutral");
    resultTitle.textContent = "Not verified yet";
    resultSub.textContent = `${count} ${plural(count, "signature", "signatures")} · click a stamp or verify here`;
    verifyBtn.textContent = plural(count, "Verify signature", "Verify all");
  } else {
    const failed = app.widgets.filter((w) => !w.valid);
    resultCard.classList.add(app.valid ? "valid" : "invalid");
    verifyBtn.textContent = "Details";
    if (app.valid) {
      resultTitle.textContent = plural(count, "Signature is valid", "All signatures are valid");
      const first = app.widgets[0];
      resultSub.textContent =
        count === 1 && first ? first.signerCn || cnFromSigner(first.signer) : `${count} signatures`;
    } else {
      resultTitle.textContent =
        count === 1
          ? "Signature has problems"
          : `${failed.length} of ${count} signatures ${plural(failed.length, "has", "have")} problems`;
      const reason = failureReasonOf(app.widgets);
      resultSub.textContent = reason ? `Reason: ${reason}.` : "";
      fillHint(resultHint, failed.find((w) => w.hint)?.hint || null);
    }
  }
  renderSigList();
}

const STATUS_WORDS = { pending: "Not verified", valid: "Valid", invalid: "Has problems" };

function renderSigList() {
  const count = app.widgets.length;
  sigListSummary.textContent = `Signatures (${count})`;
  sigList.replaceChildren(
    ...app.widgets.map((widget, index) => {
      const status = !app.validated ? "pending" : widget.valid ? "valid" : "invalid";
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = `sig-item ${status}`;
      button.dataset.index = String(index);

      const icon = document.createElement("span");
      icon.className = "sig-status";
      icon.setAttribute("aria-hidden", "true");
      const main = document.createElement("span");
      main.className = "sig-main";
      const name = document.createElement("span");
      name.className = "sig-name";
      const meta = document.createElement("span");
      meta.className = "sig-meta";
      const page = `page ${widget.pageIndex + 1}`;
      const word = document.createElement("span");
      word.className = "visually-hidden";
      word.textContent = `${STATUS_WORDS[status]}: `;

      if (status === "pending") {
        // Before verifying we don't know who signed: no name (a forged
        // certificate can claim any name).
        name.textContent = `Signature ${index + 1}`;
        meta.textContent = page;
      } else {
        // The name is shown only for a signature that passed.
        name.textContent =
          status === "valid" ? widget.signerCn || cnFromSigner(widget.signer) : "Signer not verified";
        const time = formatDisplayTime(widget.signingTime);
        meta.textContent = time === "Unknown" ? page : `${page} · ${time}`;
      }
      main.append(word, name, meta);
      if (status === "invalid" && widget.failureReason) {
        const reason = document.createElement("span");
        reason.className = "sig-reason";
        reason.textContent = widget.failureReason;
        main.appendChild(reason);
      }
      button.append(icon, main);
      button.addEventListener("click", () => onSigItem(index, button));
      item.appendChild(button);
      return item;
    }),
  );
}

/** Scroll to a signature, flash its box (or its page), then show its details once verified. */
function onSigItem(index, button) {
  const widget = app.widgets[index];
  if (!widget) return;
  scrollToWidget(widget);
  if (app.validated && app.lastValidation) {
    showValidationModal(app.lastValidation, { trigger: button, focusIndex: index });
  }
}

function scrollToWidget(widget) {
  const sheet = app.sheets.find((s) => s.pageIndex === widget.pageIndex);
  if (!sheet) return;
  const smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  sheet.wrap.scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "center" });
  sheet.wrap.querySelectorAll(".sig-flash").forEach((el) => el.remove());
  const flash = document.createElement("div");
  flash.className = "sig-flash";
  if (hasVisibleBox(widget)) {
    // Canvas pixels to CSS pixels: the canvas may be scaled down to fit.
    const box = widgetCanvasRect(widget, sheet.viewport);
    const k = sheet.canvas.clientWidth / sheet.canvas.width;
    flash.style.left = `${box.left * k}px`;
    flash.style.top = `${box.top * k}px`;
    flash.style.width = `${(box.right - box.left) * k}px`;
    flash.style.height = `${(box.bottom - box.top) * k}px`;
  } else {
    flash.classList.add("whole-page");
  }
  sheet.wrap.appendChild(flash);
  flash.addEventListener("animationend", () => flash.remove());
  // Reduced motion turns the animation off, so animationend never fires.
  setTimeout(() => flash.remove(), 2000);
}

/** First failing signature's short reason from the server, if any. */
function failureReasonOf(items) {
  const failed = (items || []).map((w) => w.report || w).find((r) => r && !r.valid);
  return failed?.failureReason || null;
}

async function openPreview(payload) {
  resetApp();
  app.sessionId = payload.sessionId;
  app.widgets = payload.widgets;

  upload.hidden = true;
  workspace.hidden = false;
  pagesEl.innerHTML = "";
  renderPanel();

  // Verify can be pressed while pages are still rendering: the verdict's
  // redraw and the print copy wait for this (see finishValidation).
  const rendering = renderPreviewPages(payload.sessionId);
  app.pagesReady = rendering.catch(() => {});
  try {
    await rendering;
  } catch (err) {
    // "Open another" (or a newer PDF) while this one was loading: drop it.
    if (app.sessionId !== payload.sessionId) return;
    throw new Error(`Could not display this PDF: ${err?.message || err}`);
  }
}

async function renderPreviewPages(sessionId) {
  // isEvalSupported: false closes CVE-2024-4367 (font FontMatrix compiled via
  // new Function). The server's CSP also forbids eval; keep both layers.
  const pdfDoc = await pdfjsLib.getDocument({
    url: `/api/pdf/${sessionId}`,
    isEvalSupported: false,
  }).promise;
  // Every await below can outlive "Open another"; stop if this PDF is gone.
  const stale = () => app.sessionId !== sessionId;
  if (stale()) return;
  app.pdfDoc = pdfDoc;
  const renderScale = RENDER_SCALE();

  for (let i = 1; i <= pdfDoc.numPages; i++) {
    const page = await pdfDoc.getPage(i);
    if (stale()) return;
    const viewport = page.getViewport({ scale: renderScale });
    const displayVp = page.getViewport({ scale: DISPLAY_SCALE });
    const wrap = document.createElement("div");
    wrap.className = "sheet";
    const canvas = document.createElement("canvas");
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    canvas.style.width = `${displayVp.width}px`;
    canvas.style.height = `${displayVp.height}px`;
    canvas.classList.add("page-canvas");
    wrap.appendChild(canvas);
    pagesEl.appendChild(wrap);

    const ctx = canvas.getContext("2d");
    const sheet = { wrap, canvas, ctx, viewport, page, pageIndex: i - 1 };
    app.sheets.push(sheet);

    await renderSheet(sheet);
    if (stale()) return;
    bindSheetClicks(sheet);
  }
}

async function renderSheet(sheet) {
  const { ctx, viewport, page } = sheet;
  await page.render({ canvasContext: ctx, viewport }).promise;

  if (!app.validated) {
    return;
  }

  // Per signature: a tick where it passed, the PDF's own stamp where it didn't.
  for (const widget of app.widgets) {
    if (widget.pageIndex !== sheet.pageIndex) continue;
    drawValidityMark(ctx, widget, viewport, widget.valid === true);
  }
}

async function redrawAllSheets() {
  for (const sheet of app.sheets) {
    await renderSheet(sheet);
  }
}

function bindSheetClicks(sheet) {
  const { canvas, viewport, pageIndex } = sheet;
  canvas.addEventListener("click", async (e) => {
    if (app.validated || app.validating) return;
    if (!hitWidget(e, canvas, viewport, pageIndex)) return;
    await runValidation(verifyBtn);
  });
  canvas.addEventListener("mousemove", (e) => {
    if (app.validated || app.validating) {
      canvas.classList.remove("sig-hit");
      return;
    }
    canvas.classList.toggle("sig-hit", hitWidget(e, canvas, viewport, pageIndex));
  });
}

function hitWidget(event, canvas, viewport, pageIndex) {
  const widgets = app.widgets.filter((w) => w.pageIndex === pageIndex);
  if (!widgets.length) return false;
  const rect = canvas.getBoundingClientRect();
  const x = ((event.clientX - rect.left) / rect.width) * canvas.width;
  const y = ((event.clientY - rect.top) / rect.height) * canvas.height;
  for (const widget of widgets) {
    // No visible box (invisible signature): the whole page is the target.
    if (!hasVisibleBox(widget)) return true;
    const box = widgetCanvasRect(widget, viewport);
    if (x >= box.left && x <= box.right && y >= box.top && y <= box.bottom) {
      return true;
    }
  }
  return false;
}

function hasVisibleBox(widget) {
  const [x1, y1, x2, y2] = widget.rect || [0, 0, 0, 0];
  return Math.abs(x2 - x1) > 0 && Math.abs(y2 - y1) > 0;
}

/**
 * Widget rectangle in canvas pixels. pdf.js's viewport transform handles
 * CropBox offsets, a MediaBox that doesn't start at 0,0, and /Rotate. For an
 * e-Aadhaar page (MediaBox at 0,0, no CropBox, no rotation) it equals the
 * earlier x * scale, (pageH - y) * scale maths, so the tuned stamp stays put.
 */
function widgetCanvasRect(widget, viewport) {
  const [ax, ay, bx, by] = viewport.convertToViewportRectangle(widget.rect);
  return {
    left: Math.min(ax, bx),
    top: Math.min(ay, by),
    right: Math.max(ax, bx),
    bottom: Math.max(ay, by),
  };
}

async function runValidation(trigger) {
  if (app.validating || app.validated || !app.sessionId) return;
  app.validating = true;
  app.verifyFailed = false;
  clearAlert();
  renderPanel();
  const sid = app.sessionId;

  try {
    const payload = await fetchJson(
      "/api/validate",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sessionId: sid }),
      },
      "Validation failed",
    );
    // The user may have opened another PDF meanwhile: never apply this
    // verdict (or its error) to a different document.
    if (app.sessionId !== sid) return;
    app.validating = false;
    // The verdict applies as soon as it arrives and the popup opens on top
    // straight away; the ticks and the print copy follow once the pages are
    // ready (finishValidation), so a slow redraw can't reopen the popup.
    applyValidation(payload);
    showValidationModal(payload, { trigger });
    finishValidation(sid);
  } catch (err) {
    if (app.sessionId !== sid) return;
    app.validating = false;
    app.verifyFailed = !app.validated;
    renderPanel();
    showError(err);
  }
}

function applyValidation(payload) {
  app.validated = true;
  app.valid = Boolean(payload.valid);
  app.widgets = payload.widgets;
  app.lastValidation = payload;
  app.ticksReady = false;
  renderPanel();
}

/** Draw the ticks once every page has rendered, then allow Print and build
 *  the 600 DPI copy. Never re-renders a canvas pdf.js is still drawing. */
async function finishValidation(sid) {
  await app.pagesReady;
  if (app.sessionId !== sid) return;
  try {
    await redrawAllSheets();
  } catch (err) {
    console.warn("Redraw failed:", err);
    if (app.sessionId === sid) showError(new Error("Could not draw the verification marks on the page."));
  }
  if (app.sessionId !== sid) return;
  app.ticksReady = true;
  updatePrintButton();
  schedulePrintStore();
}

function cnFromSigner(signer) {
  if (!signer) return "Unknown";
  const m = String(signer).match(/Common Name:\s*([^,]+)/i);
  return m ? m[1].trim() : String(signer).split(",")[0].trim();
}

function formatTrustAnchor(anchor) {
  if (!anchor) return "Not established";
  return cnFromSigner(anchor);
}

function formatDisplayTime(raw) {
  if (!raw || raw === "Unknown") return "Unknown";
  return String(raw).replace("T", " ").replace(/\+00:00$/, " UTC");
}

function yesNo(value) {
  return value ? "Yes" : "No";
}

const REVOCATION_TEXT = {
  embedded: "Signer certificate checked using data embedded in the PDF",
  "embedded-unusable": "Embedded data could not be used",
  revoked: "Revoked, according to data embedded in the PDF",
  "not-checked": "Not checked (offline)",
};

function reportsOf(payload) {
  return payload.reports?.length ? payload.reports : payload.widgets.map((w) => w.report || w).filter(Boolean);
}

/** The hint as HTML, with the UIDAI site linked (everything else escaped). */
function hintHtml(hint) {
  const safe = escapeHtml(hint);
  return safe.replace(
    UIDAI_SITE,
    `<a href="https://${UIDAI_SITE}/" target="_blank" rel="noopener noreferrer">${UIDAI_SITE}<span class="visually-hidden"> (opens in a new tab)</span></a>`,
  );
}

function checkedAsOf(r) {
  if (r.timeSource === "timestamp") {
    const tsa = r.timestampAuthority ? ` (timestamp from ${escapeHtml(r.timestampAuthority)})` : " (timestamp)";
    return `${escapeHtml(formatDisplayTime(r.checkedAsOf))}${tsa}`;
  }
  return "Now (current time)";
}

function buildValidationModalBody(payload) {
  const reports = reportsOf(payload);

  const sigBlocks = reports
    .map((r, i) => {
      const title = reports.length > 1 ? `Signature ${i + 1}` : "Digital signature";
      const result = r.valid
        ? "Valid"
        : `Has problems${r.failureReason ? `: ${escapeHtml(r.failureReason)}` : ""}`;
      // A failed signature's name is only what its certificate claims.
      const signerLabel = r.valid ? "Signer" : "Signer (claimed, not verified)";
      return `
        <section class="modal-section" id="modal-sig-${i}">
          <h3>${title}</h3>
          <dl class="modal-dl">
            <div><dt>Result</dt><dd>${result}</dd></div>
            ${r.hint ? `<div><dt>What to do</dt><dd>${hintHtml(r.hint)}</dd></div>` : ""}
            <div><dt>${signerLabel}</dt><dd>${escapeHtml(r.signerCn || cnFromSigner(r.signer))}</dd></div>
            <div><dt>Signed at</dt><dd>${escapeHtml(formatDisplayTime(r.signingTime))}</dd></div>
            <div><dt>Checked as of</dt><dd>${checkedAsOf(r)}</dd></div>
            <div><dt>Trust anchor</dt><dd>${escapeHtml(formatTrustAnchor(r.trustAnchor))}</dd></div>
            <div><dt>Certificate trusted</dt><dd>${yesNo(r.certificateTrusted)}</dd></div>
            <div><dt>Revocation</dt><dd>${escapeHtml(REVOCATION_TEXT[r.revocation] || REVOCATION_TEXT["not-checked"])}</dd></div>
            <div><dt>Integrity intact</dt><dd>${yesNo(r.integrityIntact)}</dd></div>
            <div><dt>Covers entire file</dt><dd>${yesNo(r.coversEntireFile)}</dd></div>
            <div><dt>Digest</dt><dd>${escapeHtml(r.digestAlgorithm || "Unknown")}</dd></div>
            <div><dt>Signature type</dt><dd>${escapeHtml(r.signatureMechanism || "Unknown")}</dd></div>
            <div><dt>SHA-256</dt><dd><code>${escapeHtml(r.sha256 || "Unknown")}</code></dd></div>
          </dl>
        </section>`;
    })
    .join("");

  return `
    ${sigBlocks}
    <section class="modal-section">
      <h3>How validation works</h3>
      <div class="modal-explainer">
      <p>
        Validation runs locally on your machine using <strong>pyHanko</strong>, the same
        class of checks Adobe Acrobat performs, without sending your PDF to any server.
      </p>
      <ol>
        <li>Read each embedded signature from the original file bytes (decrypted in memory only).</li>
        <li>Verify the document digest and the signature itself.</li>
        <li>Build the signer's certificate chain up to a trusted root: the CCA India root certificates bundled with this app (India PKI).</li>
        <li>Check the certificates' dates as of now, or as of a trusted timestamp in the signature when the only problem is an expired certificate.</li>
        <li>Use revocation data embedded in the PDF, if there is any. Nothing is fetched online.</li>
        <li>Confirm the signature covers the document and no disallowed changes were made.</li>
      </ol>
      </div>
    </section>
    <section class="modal-section">
      <h3>Checked at</h3>
      <dl class="modal-dl">
        <div><dt>Validation time</dt><dd>${escapeHtml(formatDisplayTime(reports[0]?.validatedAt))}</dd></div>
        <div><dt>Original PDF</dt><dd>Unchanged. Only the on-screen stamp is drawn for preview and print.</dd></div>
      </dl>
    </section>`;
}

function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/** The control that opened the popup; focus goes back to it on close. */
let modalTrigger = null;

function showValidationModal(payload, { trigger = null, focusIndex = null } = {}) {
  const valid = Boolean(payload.valid);
  const reports = reportsOf(payload);
  const many = reports.length > 1;
  validationModalHeader.classList.toggle("valid", valid);
  validationModalHeader.classList.toggle("invalid", !valid);
  validationModalTitle.textContent = valid
    ? many ? "Signatures verified" : "Signature verified"
    : many ? "Not all signatures verified" : "Signature not verified";
  const reason = valid ? null : failureReasonOf(reports);
  validationModalLead.textContent = valid
    ? `${many ? "Every signature is" : "This signature is"} cryptographically valid and chains to a bundled CCA India root.`
    : reason
      ? `Reason: ${reason}.`
      : "The signature could not be trusted or the document integrity check failed.";
  validationModalBody.innerHTML = buildValidationModalBody(payload);
  validationModalAction.textContent = valid ? "OK" : "Close";
  modalTrigger = trigger;
  validationModal.hidden = false;
  validationModalBody.scrollTop = 0;
  if (focusIndex !== null) {
    document.getElementById(`modal-sig-${focusIndex}`)?.scrollIntoView({ block: "start" });
  }
  validationModalAction.focus();
}

function hideValidationModal() {
  if (validationModal) validationModal.hidden = true;
}

/** Closing the popup only closes it: the verdict was applied when it arrived. */
function closeValidationModal() {
  if (!validationModal || validationModal.hidden) return;
  hideValidationModal();
  const target = modalTrigger;
  modalTrigger = null;
  if (target?.isConnected) {
    target.focus({ preventScroll: true });
  } else if (!workspace.hidden) {
    verifyBtn.focus({ preventScroll: true });
  }
}

validationModalAction?.addEventListener("click", () => closeValidationModal());
validationModal?.querySelectorAll("[data-dismiss=validation]").forEach((el) => {
  el.addEventListener("click", () => closeValidationModal());
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && validationModal && !validationModal.hidden) {
    closeValidationModal();
  }
});

function formatSigningDate(raw) {
  if (!raw || raw === "Unknown") return null;
  const s = String(raw).replace("T", " ").trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}:\d{2}:\d{2})/);
  if (m) return `Date: ${m[1]}.${m[2]}.${m[3]} ${m[4]}`;
  const bare = s.slice(0, 19);
  return bare ? `Date: ${bare}` : null;
}

/** Split text into at most `maxLines` lines of about `width` characters (last line may run long). */
function wrapLine(text, width, maxLines) {
  const words = String(text || "Unknown").split(/\s+/).filter(Boolean);
  const lines = [""];
  for (const word of words) {
    const last = lines.length - 1;
    if (lines[last] && (lines[last] + " " + word).length > width && lines.length < maxLines) {
      lines.push(word);
    } else {
      lines[last] = lines[last] ? `${lines[last]} ${word}` : word;
    }
  }
  return lines;
}

/** True when the PDF's own stamp text names this (verified) signer. */
function linesNameSigner(lines, signer) {
  const norm = (text) => String(text || "").replace(/\s+/g, " ").trim().toLowerCase();
  const name = norm(signer);
  return name.length > 0 && norm(lines.join(" ")).includes(name);
}

function bodyLines(widget) {
  const ap = widget.appearance || {};
  const signer = widget.signerCn || cnFromSigner(widget.signer);
  // The PDF's own body lines are kept only when they name the verified
  // signer (every e-Aadhaar does, so its tuned stamp is unchanged). Anything
  // else gets the verified signer's name: a stamp that claims UIDAI, or
  // anyone, for a different signer never gets a tick beside that claim.
  const fromPdf =
    ap.n2Lines && ap.n2Lines.length && linesNameSigner(ap.n2Lines, signer)
      ? [...ap.n2Lines]
      : [
          "Digitally signed by",
          ...wrapLine(signer, 34, 2),
          ...(formatSigningDate(widget.signingTime) ? ["Date:"] : []),
        ];
  const dateLine = formatSigningDate(widget.signingTime);
  if (dateLine) {
    const dateIdx = fromPdf.findIndex((l) => /^Date:/i.test(l));
    if (dateIdx >= 0) fromPdf[dateIdx] = dateLine;
    else if (fromPdf.length >= 4) fromPdf[3] = dateLine;
    else fromPdf.push(dateLine);
  }
  return fromPdf;
}

function stampOpts(widget) {
  const tick = { ...STAMP_CONFIG.tick };
  return {
    n4: { ...STAMP_CONFIG.n4 },
    n2: {
      ...STAMP_CONFIG.n2,
      lines: bodyLines(widget),
    },
    n1: { ...STAMP_CONFIG.n1 },
    tick,
    dsValid: buildValidStream(tick),
    dsUnknown: DS_UNKNOWN,
    textColor: "#000000",
  };
}

/**
 * Rotated pages: draw in the page's own (PDF) space through pdf.js's viewport
 * transform, so the stamp turns with the page like the PDF's native appearance.
 * Frame: origin at the widget's top-left, y down, 1 unit = 1 pt.
 */
function drawRotatedValidityMark(ctx, widget, viewport) {
  const [x1, y1, x2, y2] = widget.rect;
  const ap = widget.appearance || {};
  const formW = ap.formWidth || x2 - x1;
  const formH = ap.formHeight || y2 - y1;
  ctx.save();
  ctx.transform(...viewport.transform);
  ctx.translate(x1, y2);
  ctx.scale(1, -1);
  // Cover the whole widget: non-Acrobat appearances fall back to a 50x30
  // form size (see verify._appearance), smaller than the box.
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, Math.max(formW, x2 - x1), Math.max(formH, y2 - y1));
  drawStamp(ctx, (formW / FORM_W) * (STAMP_CONFIG.globalScale ?? 1), true, {
    ...stampOpts(widget),
    originX: STAMP_CONFIG.stampOffsetX ?? 0,
    originY: STAMP_CONFIG.stampOffsetY ?? 0,
    skipBackground: true,
  });
  ctx.restore();
}

function drawValidityMark(ctx, widget, viewport, valid) {
  if (!valid) return;

  const [x1, y1, x2, y2] = widget.rect;
  const scale = viewport.scale;
  const ap = widget.appearance || {};

  if (viewport.rotation % 360 !== 0) {
    drawRotatedValidityMark(ctx, widget, viewport);
    return;
  }

  // Unrotated pages (every e-Aadhaar): the tuned path, kept pixel-identical.
  const { left: boxL, top: boxT } = widgetCanvasRect(widget, viewport);
  const boxW = (ap.formWidth || x2 - x1) * scale;
  const boxH = (ap.formHeight || y2 - y1) * scale;
  const stampScale = (boxW / FORM_W) * (STAMP_CONFIG.globalScale ?? 1);
  const ox = (STAMP_CONFIG.stampOffsetX ?? 0) * scale;
  const oy = (STAMP_CONFIG.stampOffsetY ?? 0) * scale;

  ctx.fillStyle = "#ffffff";
  if (ap.n2Lines?.length) {
    // Acrobat-layered appearance (every e-Aadhaar): unchanged tuned cover.
    ctx.fillRect(boxL, boxT, boxW, boxH);
  } else {
    // Other appearances fall back to a 50x30 form size; cover the whole box.
    ctx.fillRect(boxL, boxT, Math.max(boxW, (x2 - x1) * scale), Math.max(boxH, (y2 - y1) * scale));
  }

  drawStamp(ctx, stampScale, true, {
    ...stampOpts(widget),
    originX: boxL + ox,
    originY: boxT + oy,
    skipBackground: true,
  });
}
