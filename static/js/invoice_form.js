/* Edit Invoice — POS-style click-to-add grid, live GST totals, payment state, form payload */
(function () {
  "use strict";

  const form = document.getElementById("invoiceForm");
  if (!form) return;

  const $ = (id) => document.getElementById(id);
  const r2 = (n) => Math.round((Number(n) + Number.EPSILON) * 100) / 100;

  /** @type {Array<{key:string, product_id:number, description:string, hsn_sac:string, gst_rate:number, qty:number, unit:string, rate:number, cost:number}>} */
  let cart = [];

  // ------------------------------------------------------------------ //
  // Product grid: click to add, search to filter
  // ------------------------------------------------------------------ //
  function addProduct(card) {
    const id = Number(card.dataset.id);
    const key = "p" + id;
    // Also matches a line seeded from the invoice being edited.
    const existing = cart.find((i) => i.key === key || (i.product_id && i.product_id === id));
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
        rate: parseFloat(card.dataset.rate) || 0,
        cost: parseFloat(card.dataset.cost) || 0,
      });
    }
    renderCart();
  }

  document.querySelectorAll(".product-card").forEach((card) => {
    card.addEventListener("click", () => addProduct(card));
  });

  const searchInput = $("itemSearch");
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      const term = searchInput.value.trim().toLowerCase();
      let visible = 0;
      document.querySelectorAll(".product-card").forEach((card) => {
        const haystack = [card.dataset.name, card.dataset.hsn, card.dataset.category]
          .join(" ")
          .toLowerCase();
        const show = !term || haystack.indexOf(term) !== -1;
        card.classList.toggle("hidden", !show);
        if (show) visible++;
      });
      const empty = $("noResults");
      if (empty) empty.classList.toggle("hidden", visible > 0);
    });
  }

  // ------------------------------------------------------------------ //
  // Cart
  // ------------------------------------------------------------------ //
  function lineAmount(item) {
    return r2(item.qty * item.rate);
  }

  function renderCart() {
    const list = $("cartList");
    list.innerHTML = "";
    if (!cart.length) {
      const empty = document.createElement("div");
      empty.className = "p-4 text-center text-sm text-brand-charcoal/60";
      empty.textContent = "Tap an item to add it here.";
      list.appendChild(empty);
    } else {
      cart.forEach((item) => {
        const row = document.createElement("div");
        row.className = "flex items-center gap-2 p-2.5";
        row.dataset.key = item.key;
        row.innerHTML =
          '<div class="min-w-0 flex-1">' +
            '<div class="truncate text-xs font-bold text-brand-slate">' + item.description + "</div>" +
            '<div class="text-[10px] text-brand-charcoal/60">' + item.gst_rate + "% · ₹" + window.formatINR(item.rate) + "/" + item.unit + "</div>" +
          "</div>" +
          '<div class="flex items-center gap-1">' +
            '<button type="button" data-act="dec" class="h-7 w-7 rounded-md bg-brand-ice font-bold text-brand-slate hover:bg-white">−</button>' +
            '<input type="number" min="0" step="1" data-act="qty" value="' + item.qty + '" class="h-7 w-12 rounded-md border border-brand-slate/25 text-center text-sm font-bold">' +
            '<button type="button" data-act="inc" class="h-7 w-7 rounded-md bg-brand-ice font-bold text-brand-slate hover:bg-white">+</button>' +
          "</div>" +
          '<div class="w-20 text-right text-xs font-extrabold text-brand-slate">₹<span class="amount">' + window.formatINR(lineAmount(item)) + "</span></div>" +
          '<button type="button" data-act="del" class="text-brand-red hover:text-brand-red-dark font-bold">×</button>';
        list.appendChild(row);
      });
    }
    $("cartCount").textContent = cart.length + " item" + (cart.length === 1 ? "" : "s");
    updateTotals();
  }

  $("cartList").addEventListener("click", (event) => {
    const btn = event.target.closest("[data-act]");
    if (!btn) return;
    const row = btn.closest("[data-key]");
    const item = cart.find((i) => i.key === row.dataset.key);
    if (!item) return;
    if (btn.dataset.act === "inc") item.qty = r2(item.qty + 1);
    else if (btn.dataset.act === "dec") item.qty = Math.max(0, r2(item.qty - 1));
    else if (btn.dataset.act === "del") item.qty = 0;
    if (item.qty <= 0) cart = cart.filter((i) => i !== item);
    renderCart();
  });

  $("cartList").addEventListener("input", (event) => {
    const input = event.target.closest('input[data-act="qty"]');
    if (!input) return;
    const row = input.closest("[data-key]");
    const item = cart.find((i) => i.key === row.dataset.key);
    if (!item) return;
    const qty = parseFloat(input.value);
    if (!qty || qty <= 0) cart = cart.filter((i) => i !== item);
    else item.qty = r2(qty);
    updateTotals();
  });

  // ------------------------------------------------------------------ //
  // Totals — mirrors billing/gst.py::compute_totals
  // ------------------------------------------------------------------ //
  function sameState() {
    const code = ($("cStateCode").value || "").trim().toUpperCase();
    const name = ($("cStateName").value || "").trim().toLowerCase();
    const coCode = (form.dataset.companyStateCode || "").trim().toUpperCase();
    const coName = (form.dataset.companyStateName || "").trim().toLowerCase();
    if (code) return coCode ? code === coCode : true;
    if (name) return coName ? name === coName : true;
    return true;
  }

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
    return { intra: intra, subtotal: subtotal, cgst: cgst, sgst: sgst, igst: igst, tax: tax, round: r2(total - exact), total: total, rates: rates };
  }

  function payState(total) {
    const status = $("payStatus").value;
    if (status === "Paid") return { paid: total, due: 0 };
    if (status === "Due") return { paid: 0, due: total };
    const paid = Math.min(r2(Number($("amountPaid").value || 0)), total);
    return { paid: paid, due: r2(Math.max(0, total - paid)) };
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

    const pay = payState(t.total);
    $("tPaid").textContent = window.formatINR(pay.paid);
    $("tDue").textContent = window.formatINR(pay.due);

    let cgstRate = 0, sgstRate = 0, igstRate = 0;
    t.rates.forEach((rate) => {
      if (t.intra) { cgstRate = rate / 2; sgstRate = rate / 2; igstRate = rate; }
      else igstRate = rate;
    });
    $("tCgstRate").textContent = cgstRate ? "(" + cgstRate + "%)" : "";
    $("tSgstRate").textContent = sgstRate ? "(" + sgstRate + "%)" : "";
    $("tIgstRate").textContent = igstRate ? "(" + igstRate + "%)" : "";
    $("tWords").textContent = "Amount Chargeable (in words): " + window.amountInWords(t.total);
  }

  // ------------------------------------------------------------------ //
  // Payment state — due date & amount paid visibility + hints
  // ------------------------------------------------------------------ //
  function refreshPayExtra() {
    const status = $("payStatus").value;
    const needDate = status === "Due" || status === "Partial";
    const needPaid = status === "Partial";
    $("lblDueDate").classList.toggle("hidden", !needDate);
    $("dueDate").required = needDate;
    $("lblAmountPaid").classList.toggle("hidden", !needPaid);
    const total = computeTotals().total;
    const hint = $("payHint");
    if (status === "Paid") {
      hint.textContent = "Fully settled — amount paid is set to the grand total (" + window.formatINR(total) + ").";
    } else if (status === "Due") {
      hint.textContent = "Nothing collected yet — balance due " + window.formatINR(total) + ".";
    } else {
      hint.textContent = "Partially paid: enter what has been received; the rest stays as balance due.";
    }
    updateTotals();
  }

  $("payStatus").addEventListener("change", () => {
    // A full-payment figure left over from **Paid** would make a Partial look
    // settled — clear it so the operator enters what was actually received.
    if ($("payStatus").value === "Partial") {
      const total = computeTotals().total;
      if (r2(Number($("amountPaid").value || 0)) >= total) $("amountPaid").value = "";
    }
    refreshPayExtra();
  });
  $("amountPaid").addEventListener("input", updateTotals);

  // ------------------------------------------------------------------ //
  // Edit mode — seed the cart with the invoice's existing line items
  // ------------------------------------------------------------------ //
  function seedExistingItems() {
    const seed = document.getElementById("existingItems");
    if (!seed) return;
    let rows = [];
    try {
      rows = JSON.parse(seed.textContent || "[]");
    } catch (err) {
      rows = [];
    }
    if (!Array.isArray(rows) || !rows.length) return;
    cart = rows.map((row, index) => ({
      key: "e" + index,
      product_id: Number(row.product_id) || 0,
      description: row.description || "",
      hsn_sac: row.hsn_sac || "",
      gst_rate: parseInt(row.gst_rate != null ? row.gst_rate : 18, 10) || 0,
      qty: Number(row.qty) || 1,
      unit: row.unit || "Nos",
      rate: Number(row.rate) || 0,
      cost: Number(row.cost) || 0,
    }));
  }

  // ------------------------------------------------------------------ //
  // Party / metadata bindings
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

  const customerSelect = $("customerSelect");
  if (customerSelect) {
    customerSelect.addEventListener("change", (event) => {
      const option = event.target.selectedOptions[0];
      if (!option || !option.value) return;
      $("cName").value = option.dataset.name || "";
      form.querySelector('[name="consignee_address"]').value = option.dataset.address || "";
      form.querySelector('[name="consignee_gstin"]').value = option.dataset.gstin || "";
      if (option.dataset.stateName || option.dataset.stateCode) {
        $("cState").value =
          (option.dataset.stateName || "") +
          (option.dataset.stateCode ? " (" + option.dataset.stateCode + ")" : "");
        $("cStateName").value = option.dataset.stateName || "";
        $("cStateCode").value = option.dataset.stateCode || "";
        updateTotals();
      }
    });
  }

  const buyerToggle = $("buyerToggle");
  if (buyerToggle) {
    buyerToggle.addEventListener("change", (event) => {
      $("buyerBlock").classList.toggle("hidden", !event.target.checked);
    });
  }

  // ------------------------------------------------------------------ //
  // Submit — validate the payment state, serialise the cart to `items`
  // ------------------------------------------------------------------ //
  const errorBox = $("invoiceError");
  function fail(message) {
    errorBox.textContent = message;
    errorBox.classList.remove("hidden");
    errorBox.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  form.addEventListener("submit", (event) => {
    const t = computeTotals();
    const status = $("payStatus").value;

    if (!cart.length) {
      event.preventDefault();
      fail("Add at least one item to the invoice.");
      return;
    }
    if (!$("cName").value.trim()) {
      event.preventDefault();
      fail("Customer / consignee name is required.");
      return;
    }
    if ((status === "Due" || status === "Partial") && !$("dueDate").value) {
      event.preventDefault();
      $("lblDueDate").scrollIntoView({ behavior: "smooth", block: "center" });
      fail("A due date is required for Due and Partially Paid bills.");
      return;
    }
    if (status === "Partial") {
      const paid = r2(Number($("amountPaid").value || 0));
      if (paid <= 0) {
        event.preventDefault();
        fail("Enter the amount paid for a partially paid bill.");
        return;
      }
      if (paid >= t.total) {
        event.preventDefault();
        fail("Amount paid must be less than the grand total (" + window.formatINR(t.total) + ") — pick Paid for full payment.");
        return;
      }
    }

    $("itemsJson").value = JSON.stringify(
      cart.map((i) => ({
        product_id: i.product_id,
        description: i.description,
        hsn_sac: i.hsn_sac,
        gst_rate: i.gst_rate,
        qty: i.qty,
        unit: i.unit,
        rate: i.rate,
        cost: i.cost,
      }))
    );
  });

  seedExistingItems();
  renderCart();
  refreshPayExtra();
})();
