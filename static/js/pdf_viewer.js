/* Infonusolutions in-app PDF viewer (PDF.js, vendored locally for offline PWA)
 *
 * Open it from any element carrying `data-pdf-url` (plus optional
 * `data-pdf-title` / `data-pdf-download` / `data-pdf-whatsapp`), or call
 *   INFONU.openPdf({url, title, download, whatsapp, backUrl, standalone})
 *
 * Toolbar (in partials/pdf_viewer_modal.html): zoom in/out/fit-width, page
 * indicator, print, download (brand red), WhatsApp and close.
 */
(function () {
  "use strict";

  const modal = document.getElementById("pdfModal");
  if (!modal) return;

  const scrollEl = document.getElementById("pdfScroll");
  const pagesEl = document.getElementById("pdfPages");
  const loadingEl = document.getElementById("pdfLoading");
  const errorEl = document.getElementById("pdfError");
  const titleEl = document.getElementById("pdfModalTitle");
  const pageInfoEl = document.getElementById("pdfPageInfo");
  const zoomLabelEl = document.getElementById("pdfZoomLabel");

  const PDFJS_URL = "/static/vendor/pdfjs/pdf.min.mjs";
  const PDFJS_WORKER = "/static/vendor/pdfjs/pdf.worker.min.mjs";

  /** @type {any} pdf.js library (loaded once, lazily) */
  let pdfjsLib = null;
  /** @type {any} */
  let doc = null;
  let docToken = 0; // guards against stale async renders after close/switch
  let scale = 1;
  let fitMode = true;
  let baseWidth = 0;
  let current = { url: "", title: "", download: "", whatsapp: "", shareText: "", backUrl: "", standalone: false };
  let renderTasks = [];
  let renderChain = Promise.resolve(); // serialises re-renders (zoom/fit/scroll)
  let lastFocused = null;

  const MIN_SCALE = 0.35;
  const MAX_SCALE = 4;

  async function loadLibrary() {
    if (pdfjsLib) return pdfjsLib;
    pdfjsLib = await import(PDFJS_URL);
    pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS_WORKER;
    return pdfjsLib;
  }

  // ------------------------------------------------------------------ //
  // Open / close
  // ------------------------------------------------------------------ //
  async function openPdf(opts) {
    current = Object.assign(
      { url: "", title: "Document", download: "", whatsapp: "", shareText: "", backUrl: "", standalone: false },
      opts || {}
    );
    if (!current.url) return;

    lastFocused = document.activeElement;
    titleEl.textContent = current.title || "Document";
    setLink("download", current.download);
    setLink("whatsapp", current.whatsapp);
    setShare();

    modal.classList.remove("hidden");
    modal.setAttribute("aria-hidden", "false");
    document.body.style.overflow = "hidden";
    pagesEl.innerHTML = "";
    errorEl.classList.add("hidden");
    errorEl.classList.remove("flex");
    loadingEl.classList.remove("hidden");

    const token = ++docToken;
    try {
      const lib = await loadLibrary();
      if (token !== docToken) return;
      await destroyDoc();
      const loading = lib.getDocument({ url: current.url, withCredentials: false });
      doc = await loading.promise;
      if (token !== docToken) return;

      baseWidth = 0;
      for (let n = 1; n <= doc.numPages; n++) {
        const page = await doc.getPage(n);
        if (token !== docToken) return;
        baseWidth = Math.max(baseWidth, page.getViewport({ scale: 1 }).width);
        buildPageShell(n, page);
      }

      fitMode = true;
      scale = computeFitScale();
      await renderAll(token);
      updatePageInfo();
      loadingEl.classList.add("hidden");
      scrollEl.scrollTop = 0;
    } catch (err) {
      if (token !== docToken) return;
      console.error("PDF render failed:", err);
      loadingEl.classList.add("hidden");
      errorEl.classList.remove("hidden");
      errorEl.classList.add("flex");
    }
  }

  function setLink(attr, href) {
    modal.querySelectorAll("[data-pdf-" + attr + "]").forEach((el) => {
      if (href) {
        el.setAttribute("href", href);
        el.classList.remove("hidden");
      } else {
        el.setAttribute("href", "#");
        el.classList.add("hidden");
      }
    });
  }

  // Attach the open document's PDF to the modal's WhatsApp button so the
  // share sheet sends the file + message (app.js handles the click).
  function setShare() {
    modal.querySelectorAll("[data-pdf-whatsapp]").forEach((el) => {
      if (current.whatsapp && current.url) {
        el.setAttribute("data-share-pdf", current.url);
        el.setAttribute("data-share-name", current.title || "document");
        el.setAttribute("data-share-title", current.title || "");
        if (current.shareText) el.setAttribute("data-share-text", current.shareText);
        else el.removeAttribute("data-share-text");
      } else {
        el.removeAttribute("data-share-pdf");
        el.removeAttribute("data-share-name");
        el.removeAttribute("data-share-title");
        el.removeAttribute("data-share-text");
      }
    });
  }

  function closePdf() {
    if (!modal.classList.contains("hidden")) {
      const back = current.backUrl;
      docToken++;
      cancelRenders();
      destroyDoc();
      modal.classList.add("hidden");
      modal.setAttribute("aria-hidden", "true");
      document.body.style.overflow = "";
      pagesEl.innerHTML = "";
      if (current.standalone && back) {
        window.location.href = back; // dedicated viewer page → go back
        return;
      }
      if (lastFocused && lastFocused.focus) lastFocused.focus();
    }
  }

  async function destroyDoc() {
    try {
      if (doc) await doc.destroy();
    } catch (err) {
      /* already destroyed */
    }
    doc = null;
  }

  // ------------------------------------------------------------------ //
  // Rendering
  // ------------------------------------------------------------------ //
  function buildPageShell(num, page) {
    const wrap = document.createElement("div");
    wrap.className = "relative bg-white shadow-lg ring-1 ring-brand-slate/20";
    wrap.dataset.page = String(num);

    const canvas = document.createElement("canvas");
    canvas.className = "block";
    wrap.appendChild(canvas);

    const badge = document.createElement("span");
    badge.className =
      "absolute bottom-1 right-2 rounded bg-brand-slate/80 px-1.5 py-0.5 text-[10px] font-bold text-white";
    badge.textContent = String(num);
    wrap.appendChild(badge);

    pagesEl.appendChild(wrap);
  }

  function cancelRenders() {
    const tasks = renderTasks;
    renderTasks = [];
    tasks.forEach((t) => {
      try {
        t.cancel();
      } catch (err) {
        /* noop */
      }
    });
    // Wait for the cancelled tasks to actually release their canvases, so a
    // re-render (zoom/fit/scroll) can never collide with an in-flight one.
    return Promise.allSettled(
      tasks.map((t) => t.promise.catch(() => undefined))
    );
  }

  async function renderAll(token) {
    // Queue behind any in-flight render so two passes never touch one canvas.
    renderChain = renderChain
      .then(() => renderPass(token))
      .catch((err) => console.warn("PDF render pass failed:", err));
    return renderChain;
  }

  async function renderPass(token) {
    await cancelRenders();
    if (token !== docToken) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const wraps = pagesEl.querySelectorAll("[data-page]");

    for (const wrap of wraps) {
      if (token !== docToken) return;
      const num = parseInt(wrap.dataset.page, 10);
      const page = await doc.getPage(num);
      if (token !== docToken) return;

      const viewport = page.getViewport({ scale: scale });
      const canvas = wrap.querySelector("canvas");
      const ctx = canvas.getContext("2d", { alpha: false });

      canvas.width = Math.floor(viewport.width * dpr);
      canvas.height = Math.floor(viewport.height * dpr);
      canvas.style.width = Math.floor(viewport.width) + "px";
      canvas.style.height = Math.floor(viewport.height) + "px";

      const task = page.render({ canvasContext: ctx, viewport: viewport, transform: dpr !== 1 ? [dpr, 0, 0, dpr, 0, 0] : null });
      renderTasks.push(task);
      try {
        await task.promise;
      } catch (err) {
        if (err && err.name === "RenderingCancelledException") return;
        throw err;
      }
      renderTasks = renderTasks.filter((t) => t !== task);
    }
  }

  // ------------------------------------------------------------------ //
  // Zoom / page indicator
  // ------------------------------------------------------------------ //
  function computeFitScale() {
    if (!baseWidth) return 1;
    const padding = 24;
    const width = scrollEl.clientWidth - padding;
    return Math.min(Math.max(width / baseWidth, MIN_SCALE), MAX_SCALE);
  }

  function applyScale(next, isFit) {
    if (!doc) return;
    scale = Math.min(Math.max(next, MIN_SCALE), MAX_SCALE);
    fitMode = !!isFit;
    zoomLabelEl.textContent = Math.round(scale * 100) + "%";
    const token = docToken;
    renderAll(token).catch((err) => console.error("PDF re-render failed:", err));
  }

  function updatePageInfo() {
    if (!doc) {
      pageInfoEl.textContent = "Page — of —";
      return;
    }
    const total = doc.numPages;
    let current_page = 1;
    const top = scrollEl.scrollTop + 8;
    pagesEl.querySelectorAll("[data-page]").forEach((wrap) => {
      if (wrap.offsetTop <= top) current_page = parseInt(wrap.dataset.page, 10);
    });
    pageInfoEl.textContent = "Page " + current_page + " of " + total;
  }

  // ------------------------------------------------------------------ //
  // Print (hidden iframe → browser print dialog)
  // ------------------------------------------------------------------ //
  function printPdf() {
    if (!current.url) return;
    const frame = document.createElement("iframe");
    frame.style.cssText =
      "position:fixed;right:0;bottom:0;width:1px;height:1px;opacity:0;border:0;";
    frame.setAttribute("aria-hidden", "true");
    frame.src = current.url;
    document.body.appendChild(frame);
    frame.onload = function () {
      setTimeout(function () {
        try {
          frame.contentWindow.focus();
          frame.contentWindow.print();
        } catch (err) {
          window.open(current.url, "_blank", "noopener");
        }
        setTimeout(function () {
          if (frame.parentNode) frame.parentNode.removeChild(frame);
        }, 60000);
      }, 400);
    };
  }

  // ------------------------------------------------------------------ //
  // Events
  // ------------------------------------------------------------------ //
  modal.addEventListener("click", function (event) {
    const target = event.target.closest("[data-pdf-close],[data-pdf-zoom],[data-pdf-print]");
    if (!target) return;
    if (target.hasAttribute("data-pdf-close")) return closePdf();
    if (target.hasAttribute("data-pdf-print")) return printPdf();
    const mode = target.getAttribute("data-pdf-zoom");
    if (mode === "in") applyScale(scale + 0.2, false);
    else if (mode === "out") applyScale(scale - 0.2, false);
    else if (mode === "fit") applyScale(computeFitScale(), true);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !modal.classList.contains("hidden")) closePdf();
  });

  let scrollRaf = 0;
  scrollEl.addEventListener("scroll", function () {
    if (scrollRaf) return;
    scrollRaf = requestAnimationFrame(function () {
      scrollRaf = 0;
      updatePageInfo();
      if (fitMode && doc) {
        const next = computeFitScale();
        if (Math.abs(next - scale) > 0.02) applyScale(next, true);
      }
    });
  });

  let resizeTimer = 0;
  window.addEventListener("resize", function () {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      if (fitMode && doc && !modal.classList.contains("hidden")) {
        applyScale(computeFitScale(), true);
      }
    }, 200);
  });

  // Any element with [data-pdf-url] opens the viewer
  document.addEventListener("click", function (event) {
    const opener = event.target.closest("[data-pdf-url]");
    if (!opener) return;
    event.preventDefault();
    openPdf({
      url: opener.dataset.pdfUrl,
      title: opener.dataset.pdfTitle || "Document",
      download: opener.dataset.pdfDownload || "",
      whatsapp: opener.dataset.pdfWhatsapp || "",
      shareText: opener.dataset.pdfShareText || "",
      backUrl: opener.dataset.pdfBack || ""
    });
  });

  window.INFONU = window.INFONU || {};
  window.INFONU.openPdf = openPdf;
  window.INFONU.closePdf = closePdf;
})();
