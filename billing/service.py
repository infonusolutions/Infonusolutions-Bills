"""
Invoice creation service: validates the POS payload, allocates the
financial-year `INF-26/27-0001` number, snapshots line items, computes
CGST/SGST/IGST + HSN grouping + round-off + amount in words, and builds
WhatsApp share links.

Also hosts the Purchase (stock-in → Expense) and Quotation (approve → Invoice)
business logic so every atomic workflow lives in one tested place.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from urllib.parse import quote

from django.db import IntegrityError, transaction
from django.utils import timezone

from .gst import as_decimal, compute_totals, line_amount, money
from .models import (
    CompanyProfile,
    Customer,
    YearSequence,
    Expense,
    Invoice,
    InvoiceItem,
    Product,
    PurchaseBill,
    PurchaseBillItem,
    PAYMENT_STATUS_CHOICES,
    PURCHASE_PAYMENT_MODE_CHOICES,
    Quotation,
    QuotationItem,
)
from .words import amount_in_words, tax_in_words

# Valid payment-status values (the *keys* of PAYMENT_STATUS_CHOICES)
PAYMENT_STATUS_CHOICES_KEYS = frozenset(key for key, _label in PAYMENT_STATUS_CHOICES)


class InvoiceError(ValueError):
    """Raised when the incoming invoice / quotation / purchase payload is invalid."""


def _parse_date(value):
    if not value:
        return None
    if hasattr(value, "year"):
        return value
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return timezone.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise InvoiceError(f"Invalid date: {text}")


def _fy_start(on_date) -> int:
    """Financial-year start year: 1 Apr 2026 – 31 Mar 2027 belongs to 2026."""
    return on_date.year if on_date.month >= 4 else on_date.year - 1


def financial_year_label(on_date) -> str:
    """`26/27` for any date inside FY 2026-27 (1 April – 31 March)."""
    start = _fy_start(on_date)
    return f"{start % 100:02d}/{(start + 1) % 100:02d}"


def allocate_invoice_number(on_date=None) -> str:
    """`INF-26/27-0001` for the document date — prefix, financial year (Apr–Mar)
    and a serial of 0001–9999 that restarts fresh from 0001 every 1 April.

    Allocation bumps a locked YearSequence row inside `transaction.atomic()`,
    so concurrent billing can never hand out the same number twice. The row is
    keyed by the *financial* year, so 1 January does not reset the counter —
    it keeps running until 31 March.
    """
    on_date = on_date or timezone.localdate()
    return _doc_number("INF-", on_date, next_serial(YearSequence.KIND_INVOICE, on_date))


def allocate_quotation_number(on_date=None) -> str:
    """`QTN-26/27-0001` — same safe financial-year counter, quotation namespace."""
    on_date = on_date or timezone.localdate()
    return _doc_number("QTN-", on_date, next_serial(YearSequence.KIND_QUOTATION, on_date))


def peek_next_invoice_number(on_date=None) -> str:
    """Non-allocating preview of the next invoice number (safe for views)."""
    on_date = on_date or timezone.localdate()
    seq = YearSequence.objects.filter(
        kind=YearSequence.KIND_INVOICE, year=_fy_start(on_date)
    ).first()
    return _doc_number("INF-", on_date, (seq.last_no if seq else 0) + 1)


def peek_next_quotation_number(on_date=None) -> str:
    """Non-allocating preview of the next quotation number."""
    on_date = on_date or timezone.localdate()
    seq = YearSequence.objects.filter(
        kind=YearSequence.KIND_QUOTATION, year=_fy_start(on_date)
    ).first()
    return _doc_number("QTN-", on_date, (seq.last_no if seq else 0) + 1)


def next_serial(kind: str, on_date) -> int:
    """Atomically bump and return the FY serial for `kind` in `on_date`'s year."""
    year = _fy_start(on_date)
    for _attempt in range(5):
        try:
            with transaction.atomic():
                seq, _created = YearSequence.objects.select_for_update().get_or_create(
                    kind=kind, year=year, defaults={"last_no": 0}
                )
                if seq.last_no >= 9999:
                    raise InvoiceError(
                        f"Yearly serial limit reached for {year} (9999 documents)."
                    )
                seq.last_no += 1
                seq.save(update_fields=["last_no", "updated_at"])
                return seq.last_no
        except IntegrityError:
            continue  # lost a race creating the year's row — retry the winner
    raise InvoiceError("Could not allocate a document number — please try again.")


def _doc_number(prefix: str, on_date, serial: int) -> str:
    """`INF-26/27-0001` — prefix + financial year + 4-digit serial."""
    return f"{prefix}{financial_year_label(on_date)}-{serial:04d}"


def _state_block(payload: dict, prefix: str) -> dict:
    data = payload.get(prefix) or {}
    return {
        "name": (data.get("name") or "").strip(),
        "address": (data.get("address") or "").strip(),
        "gstin": (data.get("gstin") or "").strip().upper(),
        "state_name": (data.get("state_name") or "").strip(),
        "state_code": (data.get("state_code") or "").strip(),
    }


def _same_state_flag(company: CompanyProfile, state_name: str, state_code: str) -> bool:
    """Intra-state (CGST+SGST) vs inter-state (IGST) from the supply state."""
    if state_code and company.state_code:
        return state_code.strip().upper() == company.state_code.strip().upper()
    if state_name and company.state_name:
        return state_name.strip().lower() == company.state_name.strip().lower()
    return True


def _normalise_lines(raw_items: list) -> list:
    """Validated line dicts shared by invoice and quotation creation."""
    lines = []
    for raw in raw_items or []:
        qty = as_decimal(raw.get("qty"))
        rate = as_decimal(raw.get("rate"))
        if qty <= 0:
            continue
        product = None
        if raw.get("product_id"):
            product = Product.objects.filter(pk=raw.get("product_id")).first()
        description = (raw.get("description") or (product.name if product else "")).strip()
        if not description:
            raise InvoiceError("Every line needs a description.")
        lines.append(
            {
                "product": product,
                "description": description,
                "hsn_sac": str(raw.get("hsn_sac") or (product.hsn_sac if product else "") or ""),
                "gst_rate": int(raw.get("gst_rate") if raw.get("gst_rate") is not None else (product.gst_rate if product else 18)),
                "qty": qty,
                "unit": str(raw.get("unit") or (product.unit if product else "Nos") or "Nos"),
                "rate": rate,
                "cost": as_decimal(raw.get("cost") if raw.get("cost") is not None else (product.cost_price if product else 0)),
                "amount": line_amount(qty, rate),
            }
        )
    if not lines:
        raise InvoiceError("Add at least one item to the bill.")
    return lines


def _deduct_stock(lines: list) -> None:
    """Reduce tracked stock for a sale (never below zero)."""
    for line in lines:
        product = line["product"]
        if product and product.stock and product.stock > 0:
            product.stock = money(product.stock - line["qty"]) if product.stock > line["qty"] else Decimal("0.00")
            product.save(update_fields=["stock", "updated_at"])


def build_whatsapp_message(invoice: Invoice, company: CompanyProfile) -> str:
    """Details message for WhatsApp — no PDF link.

    The GST PDF is attached as a file by the browser (Web Share API, see
    `static/js/app.js`), so the message itself carries only the summary.
    """
    lines = [
        f"*{company.name} — Tax Invoice {invoice.invoice_number}*",
        f"Date: {invoice.invoice_date.strftime('%d-%m-%Y')}",
        f"Customer: {invoice.consignee_name}",
        f"Amount: Rs. {invoice.total_amount:,.2f}",
        f"Payment: {invoice.payment_mode} ({invoice.payment_status})",
    ]
    return "\n".join(lines)


def whatsapp_link(phone: str, message: str) -> str:
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    return f"https://wa.me/{digits}?text={quote(message)}"


def _invoice_payment_state(payload: dict, total: Decimal) -> tuple:
    """(payment_status, due_date, amount_paid) — shared by create and edit.

    **Paid** always carries the whole grand total, **Due** always carries
    nothing and **Partial** must sit strictly between the two, so a bill can
    never claim to be settled for more than it is worth. `Due` / `Partial`
    need a due date to show on the list and the PDF.
    """
    status = str(payload.get("payment_status") or "Paid")
    if status not in ("Paid", "Due", "Partial"):
        status = "Paid"
    due_date = _parse_date(payload.get("due_date"))
    amount_paid = as_decimal(payload.get("amount_paid"))
    if status in ("Due", "Partial") and not due_date:
        raise InvoiceError("A due date is required for Due and Partially Paid bills.")
    if status == "Due":
        amount_paid = Decimal("0.00")
    elif status == "Partial":
        if amount_paid <= 0:
            raise InvoiceError("Enter the amount paid for a partially paid bill.")
        if amount_paid >= total:
            raise InvoiceError(
                "Amount paid must be less than the grand total — use Paid for full payment."
            )
    else:  # Paid
        amount_paid = total
    return status, due_date, money(amount_paid)


def create_invoice(payload: dict) -> Invoice:
    """
    Creates an Invoice + InvoiceItem rows from the POS JSON payload.

    Required keys: consignee.name, items[] with {description, qty, rate}
    Optional keys: everything else documented in billing/views.py::api_create_invoice
    """
    if not isinstance(payload, dict):
        raise InvoiceError("Invalid payload.")

    consignee = _state_block(payload, "consignee")
    if not consignee["name"]:
        raise InvoiceError("Consignee / customer name is required.")

    raw_items = payload.get("items") or []
    if not raw_items:
        raise InvoiceError("Add at least one item to the bill.")

    company = CompanyProfile.load()

    # Buyer (if other than consignee)
    has_buyer = bool(payload.get("has_buyer"))
    buyer = _state_block(payload, "buyer") if has_buyer else {
        "name": "", "address": "", "gstin": "", "state_name": "", "state_code": ""
    }

    # Place of supply / GST jurisdiction: buyer state when present, else consignee
    supply_state_code = (buyer["state_code"] if has_buyer and buyer["state_code"] else consignee["state_code"])
    supply_state_name = (buyer["state_name"] if has_buyer and buyer["state_name"] else consignee["state_name"])
    same_state = _same_state_flag(company, supply_state_name, supply_state_code)

    lines = _normalise_lines(raw_items)

    totals = compute_totals(
        [{"hsn_sac": l["hsn_sac"], "gst_rate": l["gst_rate"], "amount": l["amount"]} for l in lines],
        same_state,
    )

    meta = payload.get("meta") or {}
    dispatch = payload.get("dispatch") or {}

    customer = None
    if payload.get("customer_id"):
        customer = Customer.objects.filter(pk=payload.get("customer_id")).first()

    invoice_date = _parse_date(payload.get("invoice_date")) or timezone.localdate()

    # Payment status rules: Due/Partial need a due date; Partial needs an amount paid.
    status, due_date, amount_paid = _invoice_payment_state(payload, totals["total_amount"])

    invoice = Invoice(
        customer=customer,
        invoice_date=invoice_date,
        due_date=due_date,
        amount_paid=amount_paid,
        consignee_name=consignee["name"],
        consignee_address=consignee["address"],
        consignee_gstin=consignee["gstin"],
        consignee_state_name=consignee["state_name"],
        consignee_state_code=consignee["state_code"],
        has_buyer=has_buyer,
        buyer_name=buyer["name"],
        buyer_address=buyer["address"],
        buyer_gstin=buyer["gstin"],
        buyer_state_name=buyer["state_name"],
        buyer_state_code=buyer["state_code"],
        delivery_note=str(meta.get("delivery_note") or ""),
        payment_terms=str(meta.get("payment_terms") or company.default_payment_terms or ""),
        supplier_ref=str(meta.get("supplier_ref") or ""),
        other_references=str(meta.get("other_references") or ""),
        buyer_order_no=str(meta.get("buyer_order_no") or ""),
        order_date=_parse_date(meta.get("order_date")),
        despatch_doc_number=str(dispatch.get("despatch_doc_number") or ""),
        delivery_note_date=_parse_date(dispatch.get("delivery_note_date")),
        despatched_through=str(dispatch.get("despatched_through") or ""),
        destination=str(dispatch.get("destination") or ""),
        terms_conditions=str(dispatch.get("terms_conditions") or company.terms_conditions or ""),
        notes=str(dispatch.get("notes") or ""),
        payment_mode=str(payload.get("payment_mode") or "Cash"),
        payment_status=status,
        same_state=same_state,
        subtotal=totals["subtotal"],
        cgst_amount=totals["cgst_amount"],
        sgst_amount=totals["sgst_amount"],
        igst_amount=totals["igst_amount"],
        tax_amount=totals["tax_amount"],
        round_off=totals["round_off"],
        total_amount=totals["total_amount"],
        amount_in_words=amount_in_words(totals["total_amount"]),
        tax_in_words=tax_in_words(totals["tax_amount"]),
    )

    with transaction.atomic():
        # INF-26/27-0001 allocated under the YearSequence lock in the same
        # transaction as the insert — concurrent bills can never collide.
        invoice.invoice_number = allocate_invoice_number(invoice_date)
        invoice.save()
        InvoiceItem.objects.bulk_create(
            [
                InvoiceItem(
                    invoice=invoice,
                    product=line["product"],
                    description=line["description"],
                    hsn_sac=line["hsn_sac"],
                    gst_rate=line["gst_rate"],
                    qty=line["qty"],
                    unit=line["unit"],
                    unit_price=line["rate"],
                    unit_cost=line["cost"],
                    amount=line["amount"],
                )
                for line in lines
            ]
        )

        # Keep the product stock in sync (only when the product tracks stock)
        _deduct_stock(lines)

    invoice.refresh_from_db()
    return invoice


def update_invoice(invoice: Invoice, payload: dict) -> Invoice:
    """Re-issue an existing bill: new lines, new totals, new payment state.

    The document number never changes (it may already be printed or shared),
    stock is handed back for the old lines before the new ones are taken, and
    `amount_paid` is re-reconciled against the new grand total so a bill can
    never stay **Paid** for less than it is now worth, nor claim more than it.
    """
    if not isinstance(payload, dict):
        raise InvoiceError("Invalid payload.")

    consignee = _state_block(payload, "consignee")
    if not consignee["name"]:
        raise InvoiceError("Consignee / customer name is required.")

    raw_items = payload.get("items") or []
    if not raw_items:
        raise InvoiceError("Add at least one item to the bill.")

    company = CompanyProfile.load()

    has_buyer = bool(payload.get("has_buyer"))
    buyer = _state_block(payload, "buyer") if has_buyer else {
        "name": "", "address": "", "gstin": "", "state_name": "", "state_code": ""
    }

    supply_state_code = (buyer["state_code"] if has_buyer and buyer["state_code"] else consignee["state_code"])
    supply_state_name = (buyer["state_name"] if has_buyer and buyer["state_name"] else consignee["state_name"])
    same_state = _same_state_flag(company, supply_state_name, supply_state_code)

    lines = _normalise_lines(raw_items)
    totals = compute_totals(
        [{"hsn_sac": l["hsn_sac"], "gst_rate": l["gst_rate"], "amount": l["amount"]} for l in lines],
        same_state,
    )

    meta = payload.get("meta") or {}
    dispatch = payload.get("dispatch") or {}

    customer = None
    if payload.get("customer_id"):
        customer = Customer.objects.filter(pk=payload.get("customer_id")).first()

    invoice_date = _parse_date(payload.get("invoice_date")) or invoice.invoice_date
    status, due_date, amount_paid = _invoice_payment_state(payload, totals["total_amount"])

    old_items = list(invoice.items.select_related("product"))
    old_pairs = [(i.product, i.qty) for i in old_items if i.product_id]

    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk)

        # Hand back the stock the previous version of this bill took
        _shift_stock(old_pairs, +1)

        locked.customer = customer
        locked.invoice_date = invoice_date
        locked.due_date = due_date
        locked.amount_paid = amount_paid
        locked.payment_status = status
        locked.payment_mode = str(payload.get("payment_mode") or locked.payment_mode or "Cash")
        locked.consignee_name = consignee["name"]
        locked.consignee_address = consignee["address"]
        locked.consignee_gstin = consignee["gstin"]
        locked.consignee_state_name = consignee["state_name"]
        locked.consignee_state_code = consignee["state_code"]
        locked.has_buyer = has_buyer
        locked.buyer_name = buyer["name"]
        locked.buyer_address = buyer["address"]
        locked.buyer_gstin = buyer["gstin"]
        locked.buyer_state_name = buyer["state_name"]
        locked.buyer_state_code = buyer["state_code"]
        locked.delivery_note = str(meta.get("delivery_note") or "")
        locked.payment_terms = str(meta.get("payment_terms") or company.default_payment_terms or "")
        locked.supplier_ref = str(meta.get("supplier_ref") or "")
        locked.other_references = str(meta.get("other_references") or "")
        locked.buyer_order_no = str(meta.get("buyer_order_no") or "")
        locked.order_date = _parse_date(meta.get("order_date"))
        locked.despatch_doc_number = str(dispatch.get("despatch_doc_number") or "")
        locked.delivery_note_date = _parse_date(dispatch.get("delivery_note_date"))
        locked.despatched_through = str(dispatch.get("despatched_through") or "")
        locked.destination = str(dispatch.get("destination") or "")
        locked.terms_conditions = str(dispatch.get("terms_conditions") or company.terms_conditions or "")
        locked.notes = str(dispatch.get("notes") or "")
        locked.same_state = same_state
        locked.subtotal = totals["subtotal"]
        locked.cgst_amount = totals["cgst_amount"]
        locked.sgst_amount = totals["sgst_amount"]
        locked.igst_amount = totals["igst_amount"]
        locked.tax_amount = totals["tax_amount"]
        locked.round_off = totals["round_off"]
        locked.total_amount = totals["total_amount"]
        locked.amount_in_words = amount_in_words(totals["total_amount"])
        locked.tax_in_words = tax_in_words(totals["tax_amount"])
        locked.save()

        locked.items.all().delete()
        InvoiceItem.objects.bulk_create(
            [
                InvoiceItem(
                    invoice=locked,
                    product=line["product"],
                    description=line["description"],
                    hsn_sac=line["hsn_sac"],
                    gst_rate=line["gst_rate"],
                    qty=line["qty"],
                    unit=line["unit"],
                    unit_price=line["rate"],
                    unit_cost=line["cost"],
                    amount=line["amount"],
                )
                for line in lines
            ]
        )

        # Take the stock for the edited bill (same never-below-zero rule)
        _shift_stock([(l["product"], l["qty"]) for l in lines], -1)

    invoice.refresh_from_db()
    return invoice


def quote_totals(items: list, same_state: bool) -> dict:
    """Server side live-quote used by the POS to stay in sync with the PDF."""
    lines = []
    for raw in items or []:
        qty = as_decimal(raw.get("qty"))
        rate = as_decimal(raw.get("rate"))
        lines.append(
            {
                "hsn_sac": raw.get("hsn_sac") or "",
                "gst_rate": int(raw.get("gst_rate") or 0),
                "amount": line_amount(qty, rate),
            }
        )
    totals = compute_totals(lines, same_state)
    totals["amount_in_words"] = amount_in_words(totals["total_amount"])
    totals["tax_in_words"] = tax_in_words(totals["tax_amount"])
    return totals


# --------------------------------------------------------------------------- #
# Quotations — create, approve → Invoice, deny
# --------------------------------------------------------------------------- #
def build_quotation_message(quotation: Quotation, company: CompanyProfile) -> str:
    """Details message for WhatsApp — no PDF link (the PDF is attached as a
    file by the browser's share sheet, see `static/js/app.js`)."""
    lines = [
        f"*{company.name} — Quotation {quotation.quote_no}*",
        f"Date: {quotation.quote_date.strftime('%d-%m-%Y')}",
        f"Customer: {quotation.consignee_name}",
        f"Amount: Rs. {quotation.total_amount:,.2f}",
    ]
    if quotation.valid_until:
        lines.append(f"Valid until: {quotation.valid_until.strftime('%d-%m-%Y')}")
    return "\n".join(lines)


def _quotation_fields(payload: dict, company: CompanyProfile, lines: list) -> dict:
    """Validated model fields for a Quotation built from a form/JSON payload.

    Shared by `create_quotation` and `update_quotation` so an edit recomputes
    exactly the same parties, metadata and GST totals as the original create.
    """
    consignee = _state_block(payload, "consignee")
    if not consignee["name"]:
        raise InvoiceError("Consignee / customer name is required.")

    has_buyer = bool(payload.get("has_buyer"))
    buyer = _state_block(payload, "buyer") if has_buyer else {
        "name": "", "address": "", "gstin": "", "state_name": "", "state_code": ""
    }

    supply_state_code = (buyer["state_code"] if has_buyer and buyer["state_code"] else consignee["state_code"])
    supply_state_name = (buyer["state_name"] if has_buyer and buyer["state_name"] else consignee["state_name"])
    same_state = _same_state_flag(company, supply_state_name, supply_state_code)

    totals = compute_totals(
        [{"hsn_sac": l["hsn_sac"], "gst_rate": l["gst_rate"], "amount": l["amount"]} for l in lines],
        same_state,
    )

    meta = payload.get("meta") or {}
    dispatch = payload.get("dispatch") or {}

    customer = None
    if payload.get("customer_id"):
        customer = Customer.objects.filter(pk=payload.get("customer_id")).first()

    return {
        "customer": customer,
        "quote_date": _parse_date(payload.get("quote_date")) or timezone.localdate(),
        "valid_until": _parse_date(payload.get("valid_until")),
        "consignee_name": consignee["name"],
        "consignee_address": consignee["address"],
        "consignee_gstin": consignee["gstin"],
        "consignee_state_name": consignee["state_name"],
        "consignee_state_code": consignee["state_code"],
        "has_buyer": has_buyer,
        "buyer_name": buyer["name"],
        "buyer_address": buyer["address"],
        "buyer_gstin": buyer["gstin"],
        "buyer_state_name": buyer["state_name"],
        "buyer_state_code": buyer["state_code"],
        "delivery_note": str(meta.get("delivery_note") or ""),
        "payment_terms": str(meta.get("payment_terms") or company.default_payment_terms or ""),
        "supplier_ref": str(meta.get("supplier_ref") or ""),
        "other_references": str(meta.get("other_references") or ""),
        "buyer_order_no": str(meta.get("buyer_order_no") or ""),
        "order_date": _parse_date(meta.get("order_date")),
        "despatch_doc_number": str(dispatch.get("despatch_doc_number") or ""),
        "delivery_note_date": _parse_date(dispatch.get("delivery_note_date")),
        "despatched_through": str(dispatch.get("despatched_through") or ""),
        "destination": str(dispatch.get("destination") or ""),
        "terms_conditions": str(dispatch.get("terms_conditions") or company.terms_conditions or ""),
        "notes": str(dispatch.get("notes") or ""),
        "same_state": same_state,
        "subtotal": totals["subtotal"],
        "cgst_amount": totals["cgst_amount"],
        "sgst_amount": totals["sgst_amount"],
        "igst_amount": totals["igst_amount"],
        "tax_amount": totals["tax_amount"],
        "round_off": totals["round_off"],
        "total_amount": totals["total_amount"],
        "amount_in_words": amount_in_words(totals["total_amount"]),
        "tax_in_words": tax_in_words(totals["tax_amount"]),
    }


def _quotation_item_rows(quotation: Quotation, lines: list) -> list:
    return [
        QuotationItem(
            quotation=quotation,
            product=line["product"],
            product_name=line["description"],
            hsn_sac=line["hsn_sac"],
            gst_rate=line["gst_rate"],
            unit=line["unit"],
            quantity=line["qty"],
            unit_price=line["rate"],
            unit_cost=line["cost"],
            line_total=line["amount"],
        )
        for line in lines
    ]


def create_quotation(payload: dict) -> Quotation:
    """Creates a Quotation + QuotationItem rows from the form payload.

    Mirrors `create_invoice` (same GST maths, parties and metadata) but has no
    payment block — a quotation is approved or denied, never partially paid.
    """
    if not isinstance(payload, dict):
        raise InvoiceError("Invalid payload.")

    raw_items = payload.get("items") or []
    if not raw_items:
        raise InvoiceError("Add at least one item to the quotation.")

    company = CompanyProfile.load()
    lines = _normalise_lines(raw_items)
    fields = _quotation_fields(payload, company, lines)

    quotation = Quotation(**fields)
    with transaction.atomic():
        quotation.quote_no = allocate_quotation_number(fields["quote_date"])
        quotation.save()
        QuotationItem.objects.bulk_create(_quotation_item_rows(quotation, lines))

    quotation.refresh_from_db()
    return quotation


def update_quotation(quotation: Quotation, payload: dict) -> Quotation:
    """Edits an existing quotation: parties, dates, metadata and line items.

    The quote number never changes (it was already allocated) and an
    APPROVED quotation that has been invoiced can no longer be edited —
    the invoice it produced is the live document then.
    """
    if not isinstance(payload, dict):
        raise InvoiceError("Invalid payload.")

    raw_items = payload.get("items") or []
    if not raw_items:
        raise InvoiceError("Add at least one item to the quotation.")

    company = CompanyProfile.load()
    lines = _normalise_lines(raw_items)
    fields = _quotation_fields(payload, company, lines)

    with transaction.atomic():
        locked = Quotation.objects.select_for_update().get(pk=quotation.pk)
        if locked.status == "APPROVED" and locked.converted_invoice_id:
            raise InvoiceError(
                f"{locked.quote_no} was already invoiced as "
                f"{locked.converted_invoice.invoice_number} — edit that invoice instead."
            )
        for name, value in fields.items():
            setattr(locked, name, value)
        locked.save()

        locked.items.all().delete()
        QuotationItem.objects.bulk_create(_quotation_item_rows(locked, lines))

    quotation.refresh_from_db()
    return quotation


def approve_quotation(quotation: Quotation) -> Invoice:
    """Converts an APPROVED quotation into a live invoice (idempotent).

    Inside one transaction: allocate `INF-26/27-0001`, copy every party / GST /
    dispatch / line-item field, deduct stock, and link the two documents.
    The new bill is raised as **Due** (payment mode Credit, due in 15 days).
    """
    with transaction.atomic():
        q = Quotation.objects.select_for_update().get(pk=quotation.pk)

        # Idempotency: a second approve click returns the existing invoice.
        if q.status == "APPROVED" and q.converted_invoice_id:
            return q.converted_invoice
        if q.status == "DENIED":
            raise InvoiceError(f"{q.quote_no} was denied — it cannot be approved.")

        today = timezone.localdate()
        invoice = Invoice(
            invoice_date=today,
            customer=q.customer,
            consignee_name=q.consignee_name,
            consignee_address=q.consignee_address,
            consignee_gstin=q.consignee_gstin,
            consignee_state_name=q.consignee_state_name,
            consignee_state_code=q.consignee_state_code,
            has_buyer=q.has_buyer,
            buyer_name=q.buyer_name,
            buyer_address=q.buyer_address,
            buyer_gstin=q.buyer_gstin,
            buyer_state_name=q.buyer_state_name,
            buyer_state_code=q.buyer_state_code,
            delivery_note=q.delivery_note,
            payment_terms=q.payment_terms,
            supplier_ref=q.supplier_ref,
            other_references=q.other_references,
            buyer_order_no=q.buyer_order_no,
            order_date=q.order_date,
            despatch_doc_number=q.despatch_doc_number,
            delivery_note_date=q.delivery_note_date,
            despatched_through=q.despatched_through,
            destination=q.destination,
            terms_conditions=q.terms_conditions,
            notes=q.notes,
            payment_mode="Credit",
            payment_status="Due",
            due_date=today + timedelta(days=15),
            amount_paid=Decimal("0.00"),
            same_state=q.same_state,
            subtotal=q.subtotal,
            cgst_amount=q.cgst_amount,
            sgst_amount=q.sgst_amount,
            igst_amount=q.igst_amount,
            tax_amount=q.tax_amount,
            round_off=q.round_off,
            total_amount=q.total_amount,
            amount_in_words=q.amount_in_words,
            tax_in_words=q.tax_in_words,
        )
        invoice.invoice_number = allocate_invoice_number(today)
        invoice.save()

        items = list(q.items.all())
        InvoiceItem.objects.bulk_create(
            [
                InvoiceItem(
                    invoice=invoice,
                    product=item.product,
                    description=item.product_name,
                    hsn_sac=item.hsn_sac,
                    gst_rate=item.gst_rate,
                    qty=item.quantity,
                    unit=item.unit,
                    unit_price=item.unit_price,
                    unit_cost=item.unit_cost,
                    amount=item.line_total,
                )
                for item in items
            ]
        )

        # Stock follows the sale (same rules as the POS cart)
        _deduct_stock([{"product": item.product, "qty": item.quantity} for item in items])

        q.status = "APPROVED"
        q.converted_invoice = invoice
        q.save(update_fields=["status", "converted_invoice", "updated_at"])

    return invoice


def deny_quotation(quotation: Quotation, reason: str = "") -> Quotation:
    """Marks a quotation DENIED — no invoice, no stock or revenue impact."""
    with transaction.atomic():
        q = Quotation.objects.select_for_update().get(pk=quotation.pk)
        if q.status == "APPROVED" and q.converted_invoice_id:
            raise InvoiceError(f"{q.quote_no} was already approved as {q.converted_invoice.invoice_number}.")
        q.status = "DENIED"
        q.denial_reason = (reason or "").strip()[:255]
        q.save(update_fields=["status", "denial_reason", "updated_at"])
    return q


# --------------------------------------------------------------------------- #
# Purchases — stock-in that auto-creates the linked Expense
# --------------------------------------------------------------------------- #
def _purchase_lines(data: dict) -> list:
    lines = []
    for raw in data.get("items") or []:
        product = Product.objects.filter(pk=raw.get("product_id")).first()
        if not product:
            continue
        try:
            qty = int(raw.get("quantity") or 0)
        except (TypeError, ValueError):
            qty = 0
        cost = as_decimal(raw.get("unit_cost"))
        if qty <= 0 or cost < 0:
            continue
        lines.append(
            {
                "product": product,
                "quantity": qty,
                "unit_cost": cost,
                "line_total": money(Decimal(qty) * cost),
            }
        )
    return lines


def _shift_stock(pairs: list, sign: int) -> None:
    """Apply a stock delta: `sign=+1` stocks in, `sign=-1` reverses (min 0).

    Always re-reads the row inside the transaction — callers may hold a
    stale `Product` (loaded before an earlier stock write in the same
    transaction), which would otherwise clobber the reversal.
    """
    for product, qty in pairs:
        if not product:
            continue
        fresh = Product.objects.select_for_update().filter(pk=product.pk).first()
        if not fresh:
            continue
        if sign > 0:
            fresh.stock = money(fresh.stock + qty)
        else:
            fresh.stock = max(Decimal("0.00"), money(fresh.stock - qty))
        fresh.save(update_fields=["stock", "updated_at"])
        product.stock = fresh.stock  # keep the caller's instance in sync


def _validate_purchase(data: dict) -> tuple:
    bill_no = str(data.get("bill_no") or "").strip()
    supplier = str(data.get("supplier_name") or "").strip()
    if not bill_no:
        raise InvoiceError("Supplier bill number is required.")
    if not supplier:
        raise InvoiceError("Supplier name is required.")
    bill_date = _parse_date(data.get("bill_date"))
    if not bill_date:
        raise InvoiceError("Bill date is required.")
    lines = _purchase_lines(data)
    if not lines:
        raise InvoiceError("Add at least one stock item with a quantity and unit cost.")
    mode = str(data.get("payment_mode") or "CASH")
    if mode not in dict(PURCHASE_PAYMENT_MODE_CHOICES):
        mode = "CASH"
    total = sum((line["line_total"] for line in lines), Decimal("0.00"))
    return bill_no, supplier, bill_date, mode, total, lines


def _purchase_expense_title(bill_no: str, supplier: str) -> str:
    return f"Purchase Bill #{bill_no} - {supplier}"


def _payment_state(data: dict, mode: str, total: Decimal) -> tuple:
    """(payment_status, amount_paid) for a purchase bill.

    The form may set both explicitly. When the fields are absent the state is
    derived from the payment mode — Credit = Due, every other mode = Paid — so
    older clients and tests keep behaving exactly as before.
    """
    status = str(data.get("payment_status") or "").strip()
    if status not in PAYMENT_STATUS_CHOICES_KEYS:
        status = "Due" if mode == "CREDIT" else "Paid"

    raw_paid = data.get("amount_paid")
    paid = as_decimal(raw_paid) if raw_paid not in (None, "") else Decimal("0")

    if status == "Paid":
        paid = total
    elif status == "Due":
        paid = Decimal("0.00")
    else:  # Partial
        if paid <= 0 or paid >= total:
            raise InvoiceError(
                "Partially Paid needs an amount already paid between ₹0 and the bill total."
            )
    return status, money(paid)


def create_purchase(data: dict, bill_file=None) -> PurchaseBill:
    """Stocks in every line, refreshes cost prices and creates the Expense."""
    bill_no, supplier, bill_date, mode, total, lines = _validate_purchase(data)
    notes = str(data.get("notes") or "").strip()
    supplier_phone = str(data.get("supplier_phone") or "").strip()
    supplier_gstin = str(data.get("supplier_gstin") or "").strip().upper()
    payment_status, amount_paid = _payment_state(data, mode, total)

    with transaction.atomic():
        bill = PurchaseBill.objects.create(
            bill_no=bill_no,
            supplier_name=supplier,
            supplier_phone=supplier_phone,
            supplier_gstin=supplier_gstin,
            bill_date=bill_date,
            payment_mode=mode,
            payment_status=payment_status,
            amount_paid=amount_paid,
            total_amount=total,
            bill_file=bill_file,
            notes=notes,
        )
        PurchaseBillItem.objects.bulk_create(
            [
                PurchaseBillItem(
                    purchase_bill=bill,
                    product=line["product"],
                    quantity=line["quantity"],
                    unit_cost=line["unit_cost"],
                    line_total=line["line_total"],
                )
                for line in lines
            ]
        )

        # 1) Stock increments + latest cost price per product
        _shift_stock([(l["product"], l["quantity"]) for l in lines], +1)
        for line in lines:
            line["product"].cost_price = line["unit_cost"]
            line["product"].save(update_fields=["cost_price", "updated_at"])

        # 2) Auto Expense so the purchase lands in every P&L report
        expense = Expense.objects.create(
            title=_purchase_expense_title(bill_no, supplier),
            category="Stock Purchase",
            amount=total,
            date=bill_date,
            notes=f"Auto-created from purchase bill · {bill.get_payment_mode_display()}"
            + (f" · {notes}" if notes else ""),
        )
        bill.expense = expense
        bill.save(update_fields=["expense", "updated_at"])

    return bill


def update_purchase(bill: PurchaseBill, data: dict, bill_file=None) -> PurchaseBill:
    """Reverses the old stock, applies the new lines and re-syncs the Expense."""
    bill_no, supplier, bill_date, mode, total, lines = _validate_purchase(data)
    notes = str(data.get("notes") or "").strip()
    payment_status, amount_paid = _payment_state(data, mode, total)

    with transaction.atomic():
        locked = PurchaseBill.objects.select_for_update().get(pk=bill.pk)

        # Reverse the previous stock-in exactly as it was applied
        old_items = list(locked.items.select_related("product"))
        _shift_stock([(i.product, i.quantity) for i in old_items], -1)

        locked.bill_no = bill_no
        locked.supplier_name = supplier
        locked.supplier_phone = str(data.get("supplier_phone") or "").strip()
        locked.supplier_gstin = str(data.get("supplier_gstin") or "").strip().upper()
        locked.bill_date = bill_date
        locked.payment_mode = mode
        locked.payment_status = payment_status
        locked.amount_paid = amount_paid
        locked.total_amount = total
        locked.notes = notes
        if bill_file:
            locked.bill_file = bill_file
        locked.save()

        locked.items.all().delete()
        PurchaseBillItem.objects.bulk_create(
            [
                PurchaseBillItem(
                    purchase_bill=locked,
                    product=line["product"],
                    quantity=line["quantity"],
                    unit_cost=line["unit_cost"],
                    line_total=line["line_total"],
                )
                for line in lines
            ]
        )

        # Apply the new stock-in + cost prices
        _shift_stock([(l["product"], l["quantity"]) for l in lines], +1)
        for line in lines:
            line["product"].cost_price = line["unit_cost"]
            line["product"].save(update_fields=["cost_price", "updated_at"])

        # Keep the linked Expense in step with the edited bill
        if locked.expense_id:
            expense = locked.expense
            expense.title = _purchase_expense_title(bill_no, supplier)
            expense.amount = total
            expense.date = bill_date
            expense.save(update_fields=["title", "amount", "date"])
        else:
            locked.expense = Expense.objects.create(
                title=_purchase_expense_title(bill_no, supplier),
                category="Stock Purchase",
                amount=total,
                date=bill_date,
                notes=f"Auto-created from purchase bill · {locked.get_payment_mode_display()}",
            )
            locked.save(update_fields=["expense", "updated_at"])

    bill.refresh_from_db()
    return bill


def delete_purchase(bill: PurchaseBill) -> None:
    """Reverses the stock-in and removes the linked Expense."""
    with transaction.atomic():
        locked = PurchaseBill.objects.select_for_update().get(pk=bill.pk)
        _shift_stock(
            [(i.product, i.quantity) for i in locked.items.select_related("product")], -1
        )
        if locked.expense_id:
            locked.expense.delete()
        locked.delete()
