/* Infonusolutions POS — live cart, GST totals and invoice creation */
(function () {
  "use strict";

  const app = document.getElementById("posApp");
  if (!app) return;

  const COMPANY_STATE_CODE = (app.dataset.companyStateCode || "").trim().toUpperCase();
  const CSRF = app.dataset.csrf || "";

  /** @type {Array<{key:string, product_id:number|null, description:string, hsn_sac:string, gst_rate:number, qty:number, unit:string, rate:number, cost:number}>} */
  let cart = [];
  let busy = false;

  const $ = (id) => document.getElementById(id);
  const r2 = (n) => Math.round((Number(n) + Number.EPSILON) * 100) / 100;

  // ------------------------------------------------------------------ //
  // Place of supply -> CGST+SGST (intra-state) or IGST (inter-state)
  // ------------------------------------------------------------------ //
  function consigneeState() {
    return {
      name: ($("cStateName").value || "").trim(),
      code: ($("cStateCode").value || "").trim().toUpperCase(),
    };
  }

  function sameState() {
    const state = consigneeState();
    if (!state.code || !COMPANY_STATE_CODE) return true;
    return state.code === COMPANY_STATE_CODE;
  }

  // ------------------------------------------------------------------ //
  // Product catalogue: click-to-add + search + category chips
  // ------------------------------------------------------------------ //
  function addProduct(card) {
    const id = Number(card.dataset.id);
    const rate = parseFloat(card.dataset.rate) || 0;
    const key = "p" + id;
    const existing = cart.find((i) => i.key === key);
    if (existing) {
      existing.qty = r2(existing.qty + 1);
    } else {
      cart.push({
        key: key,
        product_id: id,
        description: card.dataset.name || "",
        hsn_sac: card.dataset.hsn || "",
        gst_rate: parseInt(card.dataset.gst || "18", 10),
        qty: 1,
        unit: card.dataset.unit || "Nos",
        rate: rate,
        cost: parseFloat(card.dataset.cost) || 0,
      });
    }
    renderCart();
  }

  document.querySelectorAll(".product-card").forEach((card) => {
    card.addEventListener("click", () => addProduct(card));
  });

  // Search + category chips
  const searchInput = $("itemSearch");
  let activeCategory = "";

  function filterProducts() {
    const term = (searchInput ? searchInput.value : "").trim().toLowerCase();
    let visible = 0;
    document.querySelectorAll(".product-card").forEach((card) => {
      const haystack = [card.dataset.name, card.dataset.hsn, card.dataset.category]
        .join(" ")
        .toLowerCase();
      const matchTerm = !term || haystack.indexOf(term) !== -1;
      const matchCat = !activeCategory || (card.dataset.category || "") === activeCategory;
      const show = matchTerm && matchCat;
      card.classList.toggle("hidden", !show);
      if (show) visible++;
    });
    const empty = $("noResults");
    if (empty) empty.classList.toggle("hidden", visible > 0);
  }

  if (searchInput) searchInput.addEventListener("input", filterProducts);

  (function buildCategoryChips() {
    const holder = $("categoryChips");
    if (!holder) return;
    const categories = [];
    document.querySelectorAll(".product-card").forEach((card) => {
      const cat = card.dataset.category || "";
      if (cat && categories.indexOf(cat) === -1) categories.push(cat);
    });
    if (!categories.length) return;

    const make = (label, value) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.dataset.cat = value;
      btn.textContent = label;
      btn.className =
        "chip rounded-full px-3 py-1.5 font-bold transition " +
        (value === "" ? "bg-brand-red text-white" : "bg-brand-ice text-brand-slate hover:bg-white");
      btn.addEventListener("click", () => {
        activeCategory = value;
        holder.querySelectorAll("button").forEach((b) => {
          const isActive = b.dataset.cat === value;
          b.className =
            "chip rounded-full px-3 py-1.5 font-bold transition " +
            (isActive ? "bg-brand-red text-white" : "bg-brand-ice text-brand-slate hover:bg-white");
        });
        filterProducts();
      });
      return btn;
    };

    holder.appendChild(make("All", ""));
    categories.forEach((c) => holder.appendChild(make(c, c)));
  })();

  // ------------------------------------------------------------------ //
  // Cart rendering + totals
  // ------------------------------------------------------------------ //
  function lineAmount(item) {
    return r2(item.qty * item.rate);
  }

  function renderCart() {
    const list = $("cartList");
    if (!list) return;

    list.innerHTML = "";
    if (!cart.length) {
      const empty = document.createElement("div");
      empty.id = "cartEmpty";
      empty.className = "p-4 text-center text-sm text-brand-charcoal/60";
      empty.textContent = "Tap an item to add it here.";
      list.appendChild(empty);
    } else {
      cart.forEach((item) => {
        const row = document.createElement("div");
        row.className = "flex items-center gap-2 px-3 py-2.5";
        row.dataset.key = item.key;
        row.innerHTML =
          '<div class="min-w-0 flex-1">' +
          '<div class="truncate text-sm font-semibold text-brand-slate"></div>' +
          '<div class="truncate text-[11px] text-brand-charcoal/60 meta"></div>' +
          "</div>" +
          '<div class="flex items-center gap-1">' +
          '<button type="button" data-act="dec" class="h-7 w-7 rounded-md bg-brand-ice font-bold text-brand-slate hover:bg-white">−</button>' +
          '<input type="number" min="0" step="1" data-act="qty" class="h-7 w-12 rounded-md border border-brand-slate/25 text-center text-sm font-bold">' +
          '<button type="button" data-act="inc" class="h-7 w-7 rounded-md bg-brand-ice font-bold text-brand-slate hover:bg-white">+</button>' +
          "</div>" +
          '<div class="w-20 text-right text-sm font-bold text-brand-slate amount"></div>' +
          '<button type="button" data-act="del" class="h-7 w-7 rounded-md text-brand-red hover:bg-brand-red/10 font-bold">×</button>';

        row.querySelector(".truncate.text-sm").textContent = item.description;
        row.querySelector(".meta").textContent =
          (item.hsn_sac ? item.hsn_sac + " · " : "") +
          item.gst_rate + "% · ₹" + window.formatINR(item.rate) + "/" + item.unit;
        row.querySelector("input").value = item.qty;
        row.querySelector(".amount").textContent = "₹" + window.formatINR(lineAmount(item));
        list.appendChild(row);
      });
    }

    const count = cart.reduce((sum, i) => sum + i.qty, 0);
    $("cartCount").textContent = cart.length
      ? count + (count === 1 ? " item" : " items")
      : "0 items";

    updateTotals();
  }

  $("cartList").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const row = button.closest("[data-key]");
    if (!row) return;
    const item = cart.find((i) => i.key === row.dataset.key);
    if (!item) return;

    const act = button.dataset.act;
    if (act === "inc") item.qty = r2(item.qty + 1);
    if (act === "dec") item.qty = r2(item.qty - 1);
    if (act === "del") item.qty = 0;

    if (item.qty <= 0) {
      cart = cart.filter((i) => i.key !== item.key);
    }
    renderCart();
  });

  $("cartList").addEventListener("change", (event) => {
    const input = event.target.closest('input[data-act="qty"]');
    if (!input) return;
    const row = input.closest("[data-key]");
    const item = cart.find((i) => i.key === row.dataset.key);
    if (!item) return;
    const qty = parseFloat(input.value);
    if (!qty || qty <= 0) {
      cart = cart.filter((i) => i.key !== item.key);
    } else {
      item.qty = r2(qty);
    }
    renderCart();
  });

  // Mirrors billing/gst.py::compute_totals so the screen always matches the PDF
  function computeTotals() {
    const intra = sameState();
    const subtotal = r2(cart.reduce((sum, i) => sum + lineAmount(i), 0));
    const byRate = {};
    cart.forEach((i) => {
      const rate = i.gst_rate || 0;
      const bucket = (byRate[rate] = byRate[rate] || { taxable: 0, tax: 0 });
      bucket.taxable = r2(bucket.taxable + lineAmount(i));
      bucket.tax = r2(bucket.tax + (lineAmount(i) * rate) / 100);
    });

    let cgst = 0, sgst = 0, igst = 0, tax = 0;
    const rates = Object.keys(byRate).map(Number).sort((a, b) => a - b);
    rates.forEach((rate) => {
      const bucket = byRate[rate];
      if (intra) {
        const half = r2(bucket.tax / 2);
        cgst = r2(cgst + half);
        sgst = r2(sgst + r2(bucket.tax - half));
      } else {
        igst = r2(igst + bucket.tax);
      }
      tax = r2(tax + bucket.tax);
    });

    const exact = r2(subtotal + tax);
    const total = Math.round(exact);
    return {
      intra: intra,
      subtotal: subtotal,
      cgst: cgst,
      sgst: sgst,
      igst: igst,
      tax: tax,
      round: r2(total - exact),
      total: total,
      rates: rates,
    };
  }

  function updateTotals() {
    const t = computeTotals();

    $("tSubtotal").textContent = window.formatINR(t.subtotal);
    $("tCgst").textContent = window.formatINR(t.cgst);
    $("tSgst").textContent = window.formatINR(t.sgst);
    // Output IGST always carries the full tax: CGST + SGST on an intra-state
    // bill (the rate split into two halves), the IGST itself when inter-state.
    $("tIgst").textContent = window.formatINR(t.intra ? r2(t.cgst + t.sgst) : t.igst);
    $("tRound").textContent = (t.round > 0 ? "+" : "") + window.formatINR(t.round);
    $("tGrand").textContent = "₹ " + window.formatINR(t.total);

    $("rowCgst").classList.toggle("hidden", !t.intra);
    $("rowSgst").classList.toggle("hidden", !t.intra);
    $("rowIgst").classList.remove("hidden");

    const rateText = (r) => String(r).replace(/\.?0+$/, "");
    const halfRates = t.rates.map((r) => rateText(r / 2) + "%").join(" + ");
    const fullRates = t.rates.map((r) => rateText(r) + "%").join(" + ");
    $("tCgstRate").textContent = halfRates;
    $("tSgstRate").textContent = halfRates;
    $("tIgstRate").textContent = fullRates;

    $("tWords").textContent = "Amount Chargeable (in words): " + window.amountInWords(t.total);

    const badge = $("stateBadge");
    if (badge) {
      const state = consigneeState();
      badge.textContent = t.intra
        ? "CGST + SGST" + (state.code ? " (" + state.code + ")" : "")
        : "IGST" + (state.code ? " (" + state.code + ")" : "");
    }
  }

  // ------------------------------------------------------------------ //
  // Consignee / buyer / metadata bindings
  // ------------------------------------------------------------------ //
  function bindStateInput(input, nameField, codeField) {
    if (!input) return;
    const sync = () => {
      const parsed = window.parseStateValue(input.value);
      nameField.value = parsed.name;
      codeField.value = parsed.code;
      updateTotals();
    };
    input.addEventListener("change", sync);
    input.addEventListener("input", sync);
  }

  bindStateInput($("cState"), $("cStateName"), $("cStateCode"));
  bindStateInput($("bState"), $("bStateName"), $("bStateCode"));

  $("customerSelect").addEventListener("change", (event) => {
    const option = event.target.selectedOptions[0];
    if (!option || !option.value) return;
    $("cName").value = option.dataset.name || "";
    $("cAddress").value = option.dataset.address || "";
    $("cGstin").value = option.dataset.gstin || "";
    if (option.dataset.stateName || option.dataset.stateCode) {
      $("cState").value =
        (option.dataset.stateName || "") +
        (option.dataset.stateCode ? " (" + option.dataset.stateCode + ")" : "");
      $("cStateName").value = option.dataset.stateName || "";
      $("cStateCode").value = option.dataset.stateCode || "";
      updateTotals();
    }
  });

  $("buyerToggle").addEventListener("change", (event) => {
    $("buyerBlock").classList.toggle("hidden", !event.target.checked);
  });

  $("payMode").addEventListener("change", (event) => {
    if (event.target.value === "Credit") $("payStatus").value = "Due";
    refreshPayExtra();
  });

  // ------------------------------------------------------------------ //
  // Due date / amount paid visibility (Due + Partial require a due date,
  // Partial also requires the amount paid so the balance is known)
  // ------------------------------------------------------------------ //
  function grandTotal() {
    return computeTotals().total;
  }

  function refreshPayExtra() {
    const status = $("payStatus").value;
    const needDate = status === "Due" || status === "Partial";
    $("payExtra").classList.toggle("hidden", !needDate);
    $("lblDueDate").classList.toggle("hidden", !needDate);
    $("partialWrap").classList.toggle("hidden", status !== "Partial");
    updateBalance();
  }

  function updateBalance() {
    const paid = Number($("amountPaid").value || 0);
    const total = grandTotal();
    const balance = Math.max(total - paid, 0);
    $("balanceOut").textContent = "₹ " + window.formatINR(balance);
  }

  $("payStatus").addEventListener("change", refreshPayExtra);
  $("amountPaid").addEventListener("input", updateBalance);

  // ------------------------------------------------------------------ //
  // Generate bill
  // ------------------------------------------------------------------ //
  function showError(message) {
    const box = $("posError");
    box.textContent = message;
    box.classList.remove("hidden");
    box.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function clearError() {
    $("posError").classList.add("hidden");
  }

  function buildPayload() {
    const buyerOn = $("buyerToggle").checked;
    return {
      invoice_date: $("mDate").value || null,
      customer_id: $("customerSelect").value ? Number($("customerSelect").value) : null,
      consignee: {
        name: $("cName").value.trim(),
        address: $("cAddress").value.trim(),
        gstin: $("cGstin").value.trim(),
        state_name: $("cStateName").value,
        state_code: $("cStateCode").value,
      },
      has_buyer: buyerOn,
      buyer: {
        name: $("bName").value.trim(),
        address: $("bAddress").value.trim(),
        gstin: $("bGstin").value.trim(),
        state_name: $("bStateName").value,
        state_code: $("bStateCode").value,
      },
      meta: {
        delivery_note: $("mDeliveryNote").value.trim(),
        payment_terms: $("mPaymentTerms").value.trim(),
        supplier_ref: $("mSupplierRef").value.trim(),
        other_references: $("mOtherRef").value.trim(),
        buyer_order_no: $("mOrderNo").value.trim(),
        order_date: $("mOrderDate").value || null,
      },
      dispatch: {
        despatch_doc_number: $("dDocNo").value.trim(),
        delivery_note_date: $("dNoteDate").value || null,
        despatched_through: $("dThrough").value.trim(),
        destination: $("dDestination").value.trim(),
        terms_conditions: $("dTerms").value.trim(),
        notes: $("dNote").value.trim(),
      },
      payment_mode: $("payMode").value,
      payment_status: $("payStatus").value,
      due_date: $("dueDate").value || null,
      amount_paid: $("amountPaid").value ? Number($("amountPaid").value) : 0,
      items: cart.map((i) => ({
        product_id: i.product_id,
        description: i.description,
        hsn_sac: i.hsn_sac,
        gst_rate: i.gst_rate,
        qty: i.qty,
        unit: i.unit,
        rate: i.rate,
        cost: i.cost,
      })),
    };
  }

  $("btnGenerate").addEventListener("click", async () => {
    clearError();
    if (busy) return;
    if (!cart.length) return showError("Add at least one item to the bill.");
    if (!$("cName").value.trim()) return showError("Enter the customer / consignee name.");

    busy = true;
    const button = $("btnGenerate");
    const original = button.textContent;
    button.disabled = true;
    button.textContent = "Generating…";

    try {
      // Validate the payment block before hitting the API
      const status = $("payStatus").value;
      const needDate = status === "Due" || status === "Partial";
      if (needDate && !$("dueDate").value) {
        throw new Error("Choose a due date for a " + (status === "Partial" ? "partially paid" : "due") + " bill.");
      }
      if (status === "Partial") {
        const paid = Number($("amountPaid").value || 0);
        if (!(paid > 0)) throw new Error("Enter the amount paid for a partially paid bill.");
        if (paid >= grandTotal()) {
          throw new Error("Amount paid must be less than the grand total — use Paid for full payment.");
        }
      }

      const response = await fetch("/api/invoice/", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": CSRF },
        body: JSON.stringify(buildPayload()),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) {
        throw new Error(data.error || "Could not create the invoice.");
      }

      $("successNumber").textContent = data.invoice_number;
      if (data.next_invoice_number) {
        const nextEl = $("nextBillNo");
        if (nextEl) nextEl.textContent = data.next_invoice_number;
      }
      $("successTotal").textContent = window.formatINR(data.total_amount);
      $("btnDownloadPdf").href = data.download_url;
      $("btnWhatsapp").href = data.whatsapp_url;
      // share sheet sends the invoice PDF + details (app.js handles the click)
      $("btnWhatsapp").setAttribute("data-share-pdf", data.pdf_url);
      $("btnWhatsapp").setAttribute("data-share-name", data.invoice_number);
      $("btnWhatsapp").setAttribute("data-share-title", data.invoice_number);
      $("btnViewInvoice").href = data.detail_url;
      const viewPdf = $("btnViewPdf");
      viewPdf.dataset.pdfUrl = data.pdf_url;
      viewPdf.dataset.pdfTitle = data.invoice_number;
      viewPdf.dataset.pdfDownload = data.download_url;
      viewPdf.dataset.pdfWhatsapp = data.whatsapp_url;
      $("billSuccess").classList.remove("hidden");
      $("billSuccess").scrollIntoView({ behavior: "smooth", block: "center" });

      // Reconcile the on-screen totals with the server-authoritative figures
      $("tSubtotal").textContent = window.formatINR(data.subtotal);
      $("tCgst").textContent = window.formatINR(data.cgst_amount);
      $("tSgst").textContent = window.formatINR(data.sgst_amount);
      $("tIgst").textContent = window.formatINR(data.igst_display);
      $("tRound").textContent = (Number(data.round_off) > 0 ? "+" : "") + window.formatINR(data.round_off);
      $("tGrand").textContent = "₹ " + window.formatINR(data.total_amount);
      $("tWords").textContent = "Amount Chargeable (in words): " + data.amount_in_words;
    } catch (error) {
      showError(error.message || "Something went wrong.");
    } finally {
      busy = false;
      button.disabled = false;
      button.textContent = original;
    }
  });

  // ------------------------------------------------------------------ //
  // New bill
  // ------------------------------------------------------------------ //
  $("btnNewBill").addEventListener("click", () => {
    cart = [];
    renderCart();
    ["cName", "cAddress", "cGstin", "cPhone", "cState", "cStateName", "cStateCode",
      "bName", "bAddress", "bGstin", "bState", "bStateName", "bStateCode",
      "mDeliveryNote", "mSupplierRef", "mOtherRef", "mOrderNo", "mOrderDate",
      "dDocNo", "dNoteDate", "dThrough", "dDestination", "dNote"].forEach((id) => {
      const el = $(id);
      if (el) el.value = "";
    });
    $("customerSelect").value = "";
    $("buyerToggle").checked = false;
    $("buyerBlock").classList.add("hidden");
    $("mDate").value = app.dataset.today;
    $("payMode").value = "Cash";
    $("payStatus").value = "Paid";
    $("dueDate").value = "";
    $("amountPaid").value = "";
    $("balanceOut").textContent = "₹ " + window.formatINR(0);
    $("payExtra").classList.add("hidden");
    $("lblDueDate").classList.add("hidden");
    $("partialWrap").classList.add("hidden");
    $("billSuccess").classList.add("hidden");
    clearError();
    updateTotals();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  // ------------------------------------------------------------------ //
  // Payment mode / status cross-fill
  // ------------------------------------------------------------------ //
  renderCart();
})();
