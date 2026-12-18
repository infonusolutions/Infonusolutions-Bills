/* Infonusolutions PWA — shared UI helpers */

// --------------------------------------------------------------------- //
// Mobile navigation
// --------------------------------------------------------------------- //
(function () {
  const toggle = document.getElementById("navToggle");
  const nav = document.getElementById("mobileNav");
  if (toggle && nav) {
    toggle.addEventListener("click", () => nav.classList.toggle("hidden"));
  }
})();

// --------------------------------------------------------------------- //
// Indian states with GST state codes (used by datalists across the app)
// --------------------------------------------------------------------- //
window.INFONU_STATES = [
  { code: "01", name: "Jammu and Kashmir" },
  { code: "02", name: "Himachal Pradesh" },
  { code: "03", name: "Punjab" },
  { code: "04", name: "Chandigarh" },
  { code: "05", name: "Uttarakhand" },
  { code: "06", name: "Haryana" },
  { code: "07", name: "Delhi" },
  { code: "08", name: "Rajasthan" },
  { code: "09", name: "Uttar Pradesh" },
  { code: "10", name: "Bihar" },
  { code: "11", name: "Sikkim" },
  { code: "12", name: "Arunachal Pradesh" },
  { code: "13", name: "Nagaland" },
  { code: "14", name: "Manipur" },
  { code: "15", name: "Mizoram" },
  { code: "16", name: "Tripura" },
  { code: "17", name: "Meghalaya" },
  { code: "18", name: "Assam" },
  { code: "19", name: "West Bengal" },
  { code: "20", name: "Jharkhand" },
  { code: "21", name: "Odisha" },
  { code: "22", name: "Chhattisgarh" },
  { code: "23", name: "Madhya Pradesh" },
  { code: "24", name: "Gujarat" },
  { code: "26", name: "Andhra Pradesh (Old)" },
  { code: "27", name: "Maharashtra" },
  { code: "29", name: "Karnataka" },
  { code: "30", name: "Goa" },
  { code: "31", name: "Lakshadweep" },
  { code: "32", name: "Kerala" },
  { code: "33", name: "Tamil Nadu" },
  { code: "34", name: "Puducherry" },
  { code: "35", name: "Andaman and Nicobar Islands" },
  { code: "36", name: "Telangana" },
  { code: "37", name: "Andhra Pradesh" },
  { code: "38", name: "Ladakh" },
  { code: "97", name: "Other Territory" },
];

window.parseStateValue = function (value) {
  const text = (value || "").trim();
  if (!text) return { name: "", code: "" };
  const match = text.match(/^(.*?)\s*\(([^)]+)\)\s*$/);
  if (match) return { name: match[1].trim(), code: match[2].trim() };
  const found = window.INFONU_STATES.find((s) => s.name.toLowerCase() === text.toLowerCase());
  if (found) return { name: found.name, code: found.code };
  return { name: text, code: "" };
};

// Populate every state datalist rendered by Django templates
document.addEventListener("DOMContentLoaded", () => {
  const combined = document.getElementById("stateList");
  if (combined && !combined.dataset.ready) {
    combined.innerHTML = window.INFONU_STATES.map(
      (s) => `<option value="${s.name} (${s.code})">`
    ).join("");
    combined.dataset.ready = "1";
  }
  document.querySelectorAll("datalist#stateNameList").forEach((list) => {
    if (list.dataset.ready) return;
    list.innerHTML = window.INFONU_STATES.map((s) => `<option value="${s.name}">`).join("");
    list.dataset.ready = "1";
  });

  // Unit datalist used by the Add Item form
  const units = document.getElementById("unitList");
  if (units && !units.dataset.ready) {
    const common = ["Nos", "Pcs", "Pair", "Set", "Box", "Pack", "Kg", "Gm", "Ltr", "Mtr", "Ton", "Hour", "Day", "Month", "Year", "Service"];
    units.innerHTML = common.map((u) => `<option value="${u}">`).join("");
    units.dataset.ready = "1";
  }
});

// --------------------------------------------------------------------- //
// Money formatting (Indian grouping) + number to words
// --------------------------------------------------------------------- //
window.formatINR = function (value) {
  const number = Number(value) || 0;
  const negative = number < 0;
  const abs = Math.abs(number);
  const integer = Math.floor(abs);
  const fraction = (abs - integer).toFixed(2).slice(1);
  let digits = String(integer);
  if (digits.length > 3) {
    const last3 = digits.slice(-3);
    let rest = digits.slice(0, -3);
    const parts = [];
    while (rest.length > 2) {
      parts.unshift(rest.slice(-2));
      rest = rest.slice(0, -2);
    }
    if (rest) parts.unshift(rest);
    digits = parts.join(",") + "," + last3;
  }
  return (negative ? "-" : "") + digits + fraction;
};

(function () {
  const ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
    "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"];
  const TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"];

  function two(n) {
    return n < 20 ? ONES[n] : TENS[Math.floor(n / 10)] + (n % 10 ? " " + ONES[n % 10] : "");
  }
  function three(n) {
    const h = Math.floor(n / 100);
    const r = n % 100;
    return (h ? ONES[h] + " Hundred" + (r ? " " : "") : "") + (r ? two(r) : "");
  }
  function inWords(n) {
    n = Math.floor(n);
    if (n === 0) return "Zero";
    const crore = Math.floor(n / 10000000);
    n %= 10000000;
    const lakh = Math.floor(n / 100000);
    n %= 100000;
    const thousand = Math.floor(n / 1000);
    n %= 1000;
    let out = "";
    if (crore) out += inWords(crore) + " Crore ";
    if (lakh) out += two(lakh) + " Lakh ";
    if (thousand) out += two(thousand) + " Thousand ";
    if (n) out += three(n);
    return out.replace(/\s+/g, " ").trim();
  }

  window.amountInWords = function (value) {
    const negative = value < 0;
    const abs = Math.abs(Number(value) || 0);
    const rupees = Math.floor(abs);
    const paise = Math.round((abs - rupees) * 100);
    let text = "Rupees " + inWords(rupees);
    if (paise) text += " and " + inWords(paise) + " Paise";
    return (negative ? "Minus " : "") + text + " Only";
  };
})();

// --------------------------------------------------------------------- //
// WhatsApp share with the PDF attached (Web Share API + wa.me fallback)
//
// Any element carrying `data-share-pdf` (= the document's PDF URL) gets its
// click intercepted: the PDF is fetched and handed to navigator.share()
// together with the pre-written message, so the phone's share sheet opens
// with the PDF + invoice details ready — pick WhatsApp and send. Browsers
// without file sharing (desktop, insecure origins) or a failed share fall
// through to the element's normal href (the wa.me text+link message).
// Optional attrs: data-share-name (file name), data-share-title, and
// data-share-text (overrides the ?text= parsed from the href).
// --------------------------------------------------------------------- //
window.INFONU = window.INFONU || {};

(function () {
  "use strict";

  // Message shown in the share sheet: explicit attr, else the ?text= of a
  // wa.me / api.whatsapp.com link.
  function shareText(el) {
    const explicit = el.getAttribute("data-share-text");
    if (explicit) return explicit;
    try {
      const url = new URL(el.getAttribute("href") || "", window.location.href);
      if (/(^|\.)wa\.me$|(^|\.)whatsapp\.com$/.test(url.hostname)) {
        return url.searchParams.get("text") || "";
      }
    } catch (err) {
      /* not a URL */
    }
    return "";
  }

  function shareFileName(el) {
    let name = el.getAttribute("data-share-name") || el.getAttribute("data-share-title") || "document";
    name = String(name).replace(/[\\/:*?"<>|]+/g, "_").trim() || "document";
    return /\.pdf$/i.test(name) ? name : name + ".pdf";
  }

  // Fetch the PDF and open the system share sheet with file + message.
  // Resolves true when the sheet was shown (shared *or* user cancelled),
  // false when sharing was not possible — the caller then uses the link.
  async function shareWithPdf(opts) {
    const nav = window.navigator;
    if (typeof nav.share !== "function" || typeof nav.canShare !== "function") return false;
    let file;
    try {
      const resp = await fetch(opts.pdfUrl);
      if (!resp.ok) throw new Error("PDF fetch failed (" + resp.status + ")");
      const blob = await resp.blob();
      file = new File([blob], opts.fileName, { type: blob.type || "application/pdf" });
    } catch (err) {
      return false;
    }
    if (!nav.canShare({ files: [file] })) return false;
    const payload = { files: [file], text: opts.text };
    if (opts.title) payload.title = opts.title;
    try {
      await nav.share(payload);
      return true;
    } catch (err) {
      // AbortError = user dismissed the sheet → done; anything else → link.
      return !!(err && err.name === "AbortError");
    }
  }

  function openFallback(url) {
    if (!url || url === "#") return;
    const win = window.open(url, "_blank", "noopener");
    if (!win) window.location.href = url; // popup blocked → navigate instead
  }

  document.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.button !== 0) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const el = event.target.closest ? event.target.closest("[data-share-pdf]") : null;
    if (!el) return;
    const pdfUrl = el.getAttribute("data-share-pdf");
    const text = shareText(el);
    if (!pdfUrl || !text) return; // nothing to share → normal link behaviour
    // Cheap capability probe (no network) before taking over the click.
    if (typeof File !== "function") return;
    if (typeof navigator.share !== "function" || typeof navigator.canShare !== "function") return;
    if (!navigator.canShare({ files: [new File([], "probe.pdf", { type: "application/pdf" })] })) return;

    event.preventDefault();
    shareWithPdf({
      pdfUrl: pdfUrl,
      text: text,
      title: el.getAttribute("data-share-title") || "",
      fileName: shareFileName(el),
    }).then(function (shared) {
      if (!shared) openFallback(el.getAttribute("href"));
    });
  });
})();
