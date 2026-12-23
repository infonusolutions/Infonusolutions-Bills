"""
Views for the Infonusolutions Billing & GST POS PWA.

Pages:  Dashboard, Billing (POS), Invoices, Customers, Items, Reports, Settings
API  :  POST /api/invoice/  (create invoice with GST + HSN grouping + round-off)
        POST /api/quote/    (live cart totals)
        GET  /api/products/ (POS catalogue)
"""
from __future__ import annotations

import io
import json
import zipfile
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.core.mail import EmailMessage
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum
from django.db.models.functions import TruncDay, TruncMonth, TruncWeek, TruncYear
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from infonusolutions.settings import DOTENV_KEYS, DOTENV_PATH, read_dotenv_keys

from .gst import compute_totals
from .models import (
    CompanyProfile,
    Customer,
    Expense,
    Invoice,
    InvoiceItem,
    Product,
    PurchaseBill,
    PAYMENT_MODE_CHOICES,
    PAYMENT_STATUS_CHOICES,
    PURCHASE_PAYMENT_MODE_CHOICES,
    Quotation,
)
from .pdf import engine_name, render_pdf
from .service import (
    InvoiceError,
    approve_quotation,
    build_quotation_message,
    build_whatsapp_message,
    create_invoice,
    create_purchase,
    create_quotation,
    delete_purchase,
    deny_quotation,
    peek_next_invoice_number,
    peek_next_quotation_number,
    quote_totals,
    update_invoice,
    update_purchase,
    update_quotation,
    whatsapp_link,
)

# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
class DecimalEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (timezone.datetime,)):
            return o.isoformat()
        if hasattr(o, "isoformat"):
            return o.isoformat()
        return super().default(o)


def _json_body(request) -> dict:
    try:
        return json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return {}


def _d(value) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return Decimal("0")


def _money_aggregate(qs, field="total_amount"):
    return qs.aggregate(t=Sum(field))["t"] or Decimal("0")


def _cost_of_invoices(invoices_qs) -> Decimal:
    """Cost of goods/services sold for a set of invoices (snapshotted unit_cost x qty)."""
    return (
        InvoiceItem.objects.filter(invoice__in=invoices_qs).aggregate(
            c=Sum(ExpressionWrapper(F("unit_cost") * F("qty"), output_field=DecimalField(max_digits=14, decimal_places=2)))
        )["c"]
        or Decimal("0")
    )


def _as_date(value):
    if value is None:
        return None
    if hasattr(value, "date") and not hasattr(value, "strftime"):
        return value.date()
    if hasattr(value, "date") and type(value).__name__ == "datetime":
        return value.date()
    return value


# --------------------------------------------------------------------------- #
# PWA endpoints
# --------------------------------------------------------------------------- #
@require_GET
def manifest(request):
    from django.conf import settings as dj_settings

    path = dj_settings.BASE_DIR / "static" / "manifest.json"
    if not path.exists():
        raise Http404
    return HttpResponse(path.read_bytes(), content_type="application/manifest+json")


@require_GET
def service_worker(request):
    from django.conf import settings as dj_settings

    path = dj_settings.BASE_DIR / "static" / "sw.js"
    if not path.exists():
        raise Http404
    response = HttpResponse(path.read_bytes(), content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response


# --------------------------------------------------------------------------- #
# Logout (the login page itself is Django's auth.views.LoginView — see urls.py)
# --------------------------------------------------------------------------- #
@require_http_methods(["GET", "POST"])
def logout_view(request):
    """End the operator session and return to the login page."""
    logout(request)
    return redirect("login")


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
@require_GET
def dashboard(request):
    today = timezone.localdate()
    month_start = today.replace(day=1)
    year_start = today.replace(month=1, day=1)

    all_invoices = Invoice.objects.all()

    today_qs = all_invoices.filter(invoice_date=today)
    month_qs = all_invoices.filter(invoice_date__gte=month_start, invoice_date__lte=today)
    year_qs = all_invoices.filter(invoice_date__gte=year_start, invoice_date__lte=today)

    month_revenue = _money_aggregate(month_qs)
    month_cost = _cost_of_invoices(month_qs)
    month_expenses = (
        Expense.objects.filter(date__gte=month_start, date__lte=today).aggregate(t=Sum("amount"))["t"] or Decimal("0")
    )
    month_profit = month_revenue - month_cost - month_expenses

    year_revenue = _money_aggregate(year_qs)
    year_cost = _cost_of_invoices(year_qs)
    year_expenses = (
        Expense.objects.filter(date__gte=year_start, date__lte=today).aggregate(t=Sum("amount"))["t"] or Decimal("0")
    )
    year_profit = year_revenue - year_cost - year_expenses

    outstanding = sum(
        (i.balance_due for i in all_invoices.filter(payment_status__in=("Due", "Partial"))),
        Decimal("0"),
    )

    # 14 day trend for the dashboard chart
    trend_start = today - timedelta(days=13)
    daily = {
        row["d"]: row
        for row in all_invoices.filter(invoice_date__gte=trend_start, invoice_date__lte=today)
        .annotate(d=TruncDay("invoice_date"))
        .values("d")
        .annotate(rev=Sum("total_amount"), cnt=Count("id"))
    }
    labels, values, counts = [], [], []
    for offset in range(14):
        day = trend_start + timedelta(days=offset)
        row = daily.get(day) or {}
        labels.append(day.strftime("%d %b"))
        values.append(float(row.get("rev") or 0))
        counts.append(int(row.get("cnt") or 0))

    low_stock = list(Product.objects.filter(is_active=True, stock__gt=0, stock__lte=5)[:6])
    recent = list(all_invoices.select_related("customer")[:8])
    due_invoices = list(all_invoices.filter(payment_status__in=("Due", "Partial"))[:5])

    context = {
        "page": "dashboard",
        "today_sales": _money_aggregate(today_qs),
        "today_count": today_qs.count(),
        "month_revenue": month_revenue,
        "month_cost": month_cost,
        "month_expenses": month_expenses,
        "month_profit": month_profit,
        "year_revenue": year_revenue,
        "year_profit": year_profit,
        "outstanding": outstanding,
        "invoice_count": all_invoices.count(),
        "customer_count": Customer.objects.count(),
        "product_count": Product.objects.filter(is_active=True).count(),
        "trend_labels": json.dumps(labels),
        "trend_values": json.dumps(values),
        "trend_counts": json.dumps(counts),
        "recent_invoices": recent,
        "due_invoices": due_invoices,
        "low_stock": low_stock,
        "pdf_engine": engine_name(),
    }
    return render(request, "dashboard.html", context)


# --------------------------------------------------------------------------- #
# Billing / POS
# --------------------------------------------------------------------------- #
@require_GET
def pos(request):
    company = CompanyProfile.load()
    products = Product.objects.filter(is_active=True)
    context = {
        "page": "billing",
        "products": products,
        "customers": Customer.objects.all(),
        "today": timezone.localdate().isoformat(),
        "default_payment_terms": company.default_payment_terms,
        "terms_conditions": company.terms_conditions,
        "company_state_name": company.state_name,
        "company_state_code": company.state_code,
        "next_invoice_number": peek_next_invoice_number(),
    }
    return render(request, "pos.html", context)


# --------------------------------------------------------------------------- #
# Invoices
# --------------------------------------------------------------------------- #
@require_GET
def invoices(request):
    q = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    date_from = request.GET.get("from", "")
    date_to = request.GET.get("to", "")

    def _filtered():
        qs = Invoice.objects.select_related("customer")
        if q:
            qs = qs.filter(
                Q(invoice_number__icontains=q)
                | Q(consignee_name__icontains=q)
                | Q(buyer_name__icontains=q)
                | Q(customer__name__icontains=q)
                | Q(customer__phone__icontains=q)
            )
        if date_from:
            qs = qs.filter(invoice_date__gte=date_from)
        if date_to:
            qs = qs.filter(invoice_date__lte=date_to)
        return qs

    base_qs = _filtered()
    qs = base_qs.filter(payment_status=status) if status in ("Paid", "Due", "Partial") else base_qs

    page_invoices = list(qs[:300])
    total = sum((i.total_amount for i in page_invoices), Decimal("0"))

    # Pre-build the WhatsApp message per row so the list buttons can share
    # the invoice PDF + details through the system share sheet (app.js).
    company = CompanyProfile.load()
    for inv in page_invoices:
        inv.wa_text = build_whatsapp_message(inv, company)

    # Separate buckets so Due / Partially Paid bills can be listed on their own.
    status_counts = {"All": base_qs.count()}
    for value in ("Paid", "Due", "Partial"):
        status_counts[value] = base_qs.filter(payment_status=value).count()

    context = {
        "page": "invoices",
        "invoices": page_invoices,
        "total_value": total,
        "q": q,
        "status": status,
        "date_from": date_from,
        "date_to": date_to,
        "count": qs.count(),
        "status_counts": status_counts,
        "outstanding_total": sum(
            (i.balance_due for i in base_qs.filter(payment_status__in=("Due", "Partial"))),
            Decimal("0"),
        ),
    }
    return render(request, "invoices.html", context)


@require_GET
def invoice_detail(request, pk):
    invoice = get_object_or_404(Invoice.objects.prefetch_related("items"), pk=pk)
    company = CompanyProfile.load()
    message = build_whatsapp_message(invoice, company)
    context = {
        "page": "invoices",
        "invoice": invoice,
        "items": list(invoice.items.all()),
        "hsn_groups": invoice.hsn_groups(),
        "whatsapp_url": whatsapp_link(invoice.whatsapp_number, message),
        "pdf_engine": engine_name(),
    }
    return render(request, "invoice_detail.html", context)


def _pdf_response(request, output, number: str) -> FileResponse:
    """Serve a PDF inline (default — powers the in-app viewer) or as an attachment.

    `?mode=inline` / no mode  → Content-Disposition: inline;  filename "<no>.pdf"
    `?mode=download`          → Content-Disposition: attachment (legacy `?download=1`
                                keeps working for old links and tests).
    """
    mode = (request.GET.get("mode") or ("download" if request.GET.get("download") else "inline")).lower()
    as_attachment = mode in ("download", "attachment")
    # The document number can carry a financial-year slash (`INF-26/27-0001`) which
    # is illegal in file names — keep the header identical to the file on disk.
    safe = "".join(ch for ch in str(number) if ch.isalnum() or ch in "-_")
    return FileResponse(
        open(output, "rb"),
        as_attachment=as_attachment,
        filename=f"{safe}.pdf",
        content_type="application/pdf",
    )


def invoice_pdf(request, pk):
    invoice = get_object_or_404(Invoice.objects.prefetch_related("items"), pk=pk)
    output = render_pdf(_invoice_html(request, invoice), _pdf_path(invoice))
    return _pdf_response(request, output, invoice.invoice_number)


@require_GET
def invoice_view(request, pk):
    """Dedicated full-screen PDF viewer page (`/invoices/<id>/view/`)."""
    invoice = get_object_or_404(Invoice, pk=pk)
    company = CompanyProfile.load()
    pdf_url = reverse("invoice_pdf", args=[invoice.pk])
    return render(
        request,
        "pdf_viewer_page.html",
        {
            "page": "invoices",
            "doc_title": invoice.invoice_number,
            "pdf_url": pdf_url,
            "download_url": f"{pdf_url}?mode=download",
            "whatsapp_url": whatsapp_link(
                invoice.whatsapp_number, build_whatsapp_message(invoice, company)
            ),
            "back_url": reverse("invoice_detail", args=[invoice.pk]),
            "back_label": "Back to invoice",
        },
    )


def _invoice_html(request, invoice: Invoice) -> str:
    """Render invoice_pdf.html for one invoice and return the HTML string."""
    company = CompanyProfile.load()
    items = list(invoice.items.all())
    totals = compute_totals(
        [{"hsn_sac": i.hsn_sac, "gst_rate": i.gst_rate, "amount": i.amount} for i in items],
        invoice.same_state,
    )
    from .gst import rate_label

    html = render_to_string(
        "invoice_pdf.html",
        {
            "invoice": invoice,
            "items": items,
            "hsn_groups": invoice.hsn_groups(),
            "company": company,
            "rate_rows": totals["rate_rows"],
            "cgst_label": rate_label(totals["rate_rows"], "cgst"),
            "sgst_label": rate_label(totals["rate_rows"], "sgst"),
            # intra-state Output IGST carries CGST + SGST, so it is labelled
            # with the full (un-split) GST rate instead of "—"
            "igst_label": (
                rate_label(totals["rate_rows"], "gst")
                if invoice.same_state
                else rate_label(totals["rate_rows"], "igst")
            ),
            "blank_rows": range(max(0, 4 - len(items))),
        },
        request=request,
    )
    return html


def _pdf_path(doc, prefix: str = "inv"):
    from django.conf import settings as dj_settings

    number = getattr(doc, "invoice_number", None) or getattr(doc, "quote_no", str(doc.pk))
    safe = "".join(ch for ch in number if ch.isalnum() or ch in "-_")
    folder = "invoices" if prefix == "inv" else prefix
    return dj_settings.MEDIA_ROOT / folder / f"{safe}.pdf"


@require_POST
def invoice_whatsapp(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    company = CompanyProfile.load()
    url = whatsapp_link(invoice.whatsapp_number, build_whatsapp_message(invoice, company))
    return redirect(url)


@require_POST
def invoice_delete(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    number = invoice.invoice_number
    invoice.delete()
    messages.success(request, f"Invoice {number} deleted.")
    return redirect("invoices")


@require_http_methods(["GET", "POST"])
def invoice_edit(request, pk):
    """Re-issue an invoice: change the lines, parties, dates or payment state.

    The number is fixed (it may already be printed/shared); stock is returned
    for the old lines and re-taken for the new ones inside `update_invoice`.
    """
    invoice = get_object_or_404(Invoice.objects.select_related("customer"), pk=pk)

    if request.method == "POST":
        try:
            payload = _invoice_edit_payload(request)
            payload["items"] = _purchase_items_from_post(request)
            update_invoice(invoice, payload)
        except InvoiceError as exc:
            messages.error(request, str(exc))
            return redirect("invoice_edit", pk=pk)
        except Exception as exc:  # pragma: no cover - unexpected
            messages.error(request, f"Could not save the invoice: {exc}")
            return redirect("invoice_edit", pk=pk)
        messages.success(request, f"{invoice.invoice_number} updated.")
        return redirect("invoice_detail", pk=pk)

    items = list(
        invoice.items.select_related("product")
        .order_by("id")
        .values(
            "product_id",
            "description",
            "hsn_sac",
            "gst_rate",
            "qty",
            "unit",
            "unit_price",
            "unit_cost",
        )
    )
    for row in items:
        row["qty"] = float(row["qty"] or 0)
        row["gst_rate"] = float(row["gst_rate"] or 0)
        row["rate"] = float(row["unit_price"] or 0)
        row["cost"] = float(row["unit_cost"] or 0)

    company = CompanyProfile.load()
    return render(
        request,
        "invoice_form.html",
        {
            "invoice": invoice,
            "existing_items_json": json.dumps(items, cls=DecimalEncoder),
            "products": Product.objects.order_by("name"),
            "customers": Customer.objects.order_by("name"),
            "today": invoice.invoice_date.isoformat(),
            "due_date": invoice.due_date.isoformat() if invoice.due_date else "",
            "amount_paid": f"{invoice.amount_paid or Decimal('0'):.2f}",
            "payment_modes": PAYMENT_MODE_CHOICES,
            "payment_statuses": PAYMENT_STATUS_CHOICES,
            "company_state_code": company.state_code,
            "company_state_name": company.state_name,
            "default_payment_terms": company.default_payment_terms,
            "terms_conditions": company.terms_conditions,
        },
    )


@require_POST
def invoice_payment(request, pk):
    """Record a payment against a Due / Partially Paid bill.

    Paying the full balance moves the bill to **Paid** (the collected amount is
    stored in `amount_paid`, so partial payments stay auditable).
    """
    invoice = get_object_or_404(Invoice, pk=pk)
    amount = _d(request.POST.get("amount"))

    if invoice.payment_status == "Paid":
        messages.info(request, f"{invoice.invoice_number} is already fully paid.")
        return redirect("invoice_detail", pk=pk)
    if amount <= 0:
        messages.error(request, "Enter an amount greater than zero.")
        return redirect("invoice_detail", pk=pk)

    balance = invoice.balance_due
    if amount > balance:
        messages.error(
            request,
            f"Amount exceeds the balance due (₹{balance:,.2f}).",
        )
        return redirect("invoice_detail", pk=pk)

    invoice.amount_paid = (invoice.amount_paid or Decimal("0")) + amount
    if invoice.amount_paid >= invoice.total_amount:
        invoice.payment_status = "Paid"
        invoice.amount_paid = invoice.total_amount
        messages.success(
            request,
            f"{invoice.invoice_number} fully paid — balance ₹{amount:,.2f} received, moved to Paid.",
        )
    else:
        invoice.payment_status = "Partial"
        messages.success(
            request,
            f"₹{amount:,.2f} received on {invoice.invoice_number} — "
            f"balance ₹{invoice.balance_due:,.2f} still due.",
        )
    invoice.save(update_fields=["amount_paid", "payment_status", "updated_at"])
    return redirect("invoice_detail", pk=pk)


@require_GET
def invoice_send(request, pk):
    """WhatsApp deep link for an invoice (GET variant used by list buttons)."""
    invoice = get_object_or_404(Invoice, pk=pk)
    company = CompanyProfile.load()
    return redirect(whatsapp_link(invoice.whatsapp_number, build_whatsapp_message(invoice, company)))


# --------------------------------------------------------------------------- #
# Customers CRUD
# --------------------------------------------------------------------------- #
@require_http_methods(["GET", "POST"])
def customers(request):
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        if not name:
            messages.error(request, "Customer name is required.")
            return redirect("customers")
        Customer.objects.create(
            name=name,
            phone=(request.POST.get("phone") or "").strip(),
            email=(request.POST.get("email") or "").strip(),
            address=(request.POST.get("address") or "").strip(),
            gstin=(request.POST.get("gstin") or "").strip().upper(),
            state_name=(request.POST.get("state_name") or "").strip(),
            state_code=(request.POST.get("state_code") or "").strip(),
            notes=(request.POST.get("notes") or "").strip(),
        )
        messages.success(request, f"Customer “{name}” added.")
        return redirect("customers")

    q = request.GET.get("q", "").strip()
    qs = Customer.objects.all()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(phone__icontains=q) | Q(gstin__icontains=q))

    # One pass over the invoices → Paid / Due / Partial buckets per customer.
    zero = Decimal("0.00")
    stats = defaultdict(
        lambda: {
            "paid": zero, "due": zero, "partial": zero,
            "paid_n": 0, "due_n": 0, "partial_n": 0,
        }
    )
    for row in Invoice.objects.values(
        "customer_id", "payment_status", "total_amount", "amount_paid"
    ):
        if row["customer_id"] is None:
            continue
        bucket = stats[row["customer_id"]]
        status = row["payment_status"]
        if status == "Paid":
            bucket["paid"] += row["total_amount"]
            bucket["paid_n"] += 1
            continue
        balance = row["total_amount"] - (row["amount_paid"] or zero)
        if balance < zero:
            balance = zero
        if status == "Due":
            bucket["due"] += balance
            bucket["due_n"] += 1
        elif status == "Partial":
            bucket["partial"] += balance
            bucket["partial_n"] += 1

    rows = []
    for c in qs:
        bucket = stats.get(c.pk)
        rows.append(
            {
                "obj": c,
                "spend": c.total_spend,
                "count": c.invoice_count,
                "paid": bucket["paid"] if bucket else zero,
                "due": bucket["due"] if bucket else zero,
                "partial": bucket["partial"] if bucket else zero,
                "paid_n": bucket["paid_n"] if bucket else 0,
                "due_n": bucket["due_n"] if bucket else 0,
                "partial_n": bucket["partial_n"] if bucket else 0,
            }
        )
    return render(request, "customers.html", {"page": "customers", "rows": rows, "q": q})


@require_http_methods(["GET", "POST"])
def customer_edit(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    if request.method == "POST":
        customer.name = (request.POST.get("name") or customer.name).strip()
        customer.phone = (request.POST.get("phone") or "").strip()
        customer.email = (request.POST.get("email") or "").strip()
        customer.address = (request.POST.get("address") or "").strip()
        customer.gstin = (request.POST.get("gstin") or "").strip().upper()
        customer.state_name = (request.POST.get("state_name") or "").strip()
        customer.state_code = (request.POST.get("state_code") or "").strip()
        customer.notes = (request.POST.get("notes") or "").strip()
        customer.save()
        messages.success(request, f"Customer “{customer.name}” updated.")
        return redirect("customers")
    return render(request, "customer_form.html", {"page": "customers", "customer": customer})


@require_POST
def customer_delete(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    name = customer.name
    customer.delete()
    messages.success(request, f"Customer “{name}” removed.")
    return redirect("customers")


# --------------------------------------------------------------------------- #
# Items CRUD
# --------------------------------------------------------------------------- #
def _category_from_post(request) -> str:
    """Category comes from the dropdown; `__new__` means the custom text box."""
    value = (request.POST.get("category") or "").strip()
    if value == "__new__":
        value = (request.POST.get("category_new") or "").strip()
    return value


@require_http_methods(["GET", "POST"])
def items(request):
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        if not name:
            messages.error(request, "Item name is required.")
            return redirect("items")
        Product.objects.create(
            name=name,
            description=(request.POST.get("description") or "").strip(),
            hsn_sac=(request.POST.get("hsn_sac") or "").strip(),
            gst_rate=int(request.POST.get("gst_rate") or 18),
            unit=(request.POST.get("unit") or "Nos").strip(),
            cost_price=_d(request.POST.get("cost_price")),
            selling_price=_d(request.POST.get("selling_price")),
            category=_category_from_post(request),
            stock=_d(request.POST.get("stock")),
            is_active=request.POST.get("is_active") == "on",
        )
        messages.success(request, f"Item “{name}” added.")
        return redirect("items")

    q = request.GET.get("q", "").strip()
    category = request.GET.get("category", "").strip()
    qs = Product.objects.all()
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(hsn_sac__icontains=q) | Q(category__icontains=q))
    if category:
        qs = qs.filter(category=category)
    # order_by() must clear Meta.ordering, otherwise DISTINCT also selects `name` and keeps duplicates
    categories = sorted(
        Product.objects.exclude(category="").order_by().values_list("category", flat=True).distinct()
    )
    return render(
        request,
        "items.html",
        {
            "page": "items",
            "products": qs,
            "q": q,
            "category": category,
            "categories": categories,
        },
    )


@require_http_methods(["GET", "POST"])
def item_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        product.name = (request.POST.get("name") or product.name).strip()
        product.description = (request.POST.get("description") or "").strip()
        product.hsn_sac = (request.POST.get("hsn_sac") or "").strip()
        product.gst_rate = int(request.POST.get("gst_rate") or product.gst_rate)
        product.unit = (request.POST.get("unit") or product.unit).strip()
        product.cost_price = _d(request.POST.get("cost_price"))
        product.selling_price = _d(request.POST.get("selling_price"))
        product.category = _category_from_post(request)
        product.stock = _d(request.POST.get("stock"))
        product.is_active = request.POST.get("is_active") == "on"
        product.save()
        messages.success(request, f"Item “{product.name}” updated.")
        return redirect("items")
    # order_by() must clear Meta.ordering, otherwise DISTINCT also selects `name` and keeps duplicates
    categories = sorted(
        Product.objects.exclude(category="").order_by().values_list("category", flat=True).distinct()
    )
    return render(
        request,
        "item_form.html",
        {"page": "items", "product": product, "categories": categories},
    )


@require_POST
def item_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    name = product.name
    product.delete()
    messages.success(request, f"Item “{name}” removed.")
    return redirect("items")


# --------------------------------------------------------------------------- #
# Financial reports
# --------------------------------------------------------------------------- #
def _period_start(period: str, today):
    if period == "monthly":
        return today - timedelta(days=365)
    if period == "yearly":
        return today.replace(month=1, day=1, year=today.year - 4)
    return today - timedelta(weeks=11)


def _series(period: str):
    today = timezone.localdate()
    start = _period_start(period, today)
    trunc = {"weekly": TruncWeek, "monthly": TruncMonth, "yearly": TruncYear}.get(period, TruncWeek)

    revenue_rows = (
        Invoice.objects.filter(invoice_date__gte=start, invoice_date__lte=today)
        .annotate(p=trunc("invoice_date"))
        .values("p")
        .annotate(rev=Sum("total_amount"), cnt=Count("id"))
    )
    cost_rows = (
        InvoiceItem.objects.filter(invoice__invoice_date__gte=start, invoice__invoice_date__lte=today)
        .annotate(p=trunc("invoice__invoice_date"))
        .values("p")
        .annotate(cost=Sum(ExpressionWrapper(F("unit_cost") * F("qty"), output_field=DecimalField(max_digits=14, decimal_places=2))))
    )
    expense_rows = (
        Expense.objects.filter(date__gte=start, date__lte=today)
        .annotate(p=trunc("date"))
        .values("p")
        .annotate(exp=Sum("amount"))
    )

    buckets: dict = {}

    def bucket(key):
        key = _as_date(key)
        if key is None:
            key = start
        return buckets.setdefault(
            key, {"revenue": Decimal("0"), "cost": Decimal("0"), "expenses": Decimal("0"), "count": 0}
        )

    for row in revenue_rows:
        b = bucket(row["p"])
        b["revenue"] += row["rev"] or Decimal("0")
        b["count"] += row["cnt"] or 0
    for row in cost_rows:
        bucket(row["p"])["cost"] += row["cost"] or Decimal("0")
    for row in expense_rows:
        bucket(row["p"])["expenses"] += row["exp"] or Decimal("0")

    labels, revenue, cost, profit, expenses, counts = [], [], [], [], [], []
    for key in sorted(buckets):
        b = buckets[key]
        if period == "weekly":
            label = key.strftime("%d %b")
        elif period == "monthly":
            label = key.strftime("%b %Y")
        else:
            label = str(key.year)
        net = b["revenue"] - b["cost"] - b["expenses"]
        labels.append(label)
        revenue.append(float(round(b["revenue"], 2)))
        cost.append(float(round(b["cost"], 2)))
        profit.append(float(round(net, 2)))
        expenses.append(float(round(b["expenses"], 2)))
        counts.append(b["count"])

    return {
        "labels": labels,
        "revenue": revenue,
        "cost": cost,
        "profit": profit,
        "expenses": expenses,
        "counts": counts,
        "totals": {
            "revenue": float(round(sum(b["revenue"] for b in buckets.values()), 2)),
            "cost": float(round(sum(b["cost"] for b in buckets.values()), 2)),
            "expenses": float(round(sum(b["expenses"] for b in buckets.values()), 2)),
            "profit": float(round(sum(b["revenue"] - b["cost"] - b["expenses"] for b in buckets.values()), 2)),
            "invoices": sum(b["count"] for b in buckets.values()),
        },
    }


@require_http_methods(["GET", "POST"])
def reports(request):
    company = CompanyProfile.load()
    if request.method == "POST":
        title = (request.POST.get("title") or "").strip()
        amount = _d(request.POST.get("amount"))
        date = request.POST.get("date") or timezone.localdate().isoformat()
        if title and amount > 0:
            Expense.objects.create(
                title=title,
                category=(request.POST.get("category") or "Other"),
                amount=amount,
                date=date,
                notes=(request.POST.get("notes") or "").strip(),
            )
            messages.success(request, "Expense added.")
        else:
            messages.error(request, "Provide an expense title and a positive amount.")
        return redirect("reports")

    if request.GET.get("delete_expense"):
        get_object_or_404(Expense, pk=request.GET.get("delete_expense")).delete()
        messages.success(request, "Expense removed.")
        return redirect("reports")

    context = {
        "page": "reports",
        "weekly": _series("weekly"),
        "monthly": _series("monthly"),
        "yearly": _series("yearly"),
        "expenses": list(Expense.objects.all()[:60]),
        "expense_categories": Expense._meta.get_field("category").choices,
        "today": timezone.localdate().isoformat(),
        "company": company,
        "bill_status": request.GET.get("status", ""),
        "bill_from": request.GET.get("from", ""),
        "bill_to": request.GET.get("to", ""),
        "bill_recipient": request.GET.get("email", "") or company.email,
        "bill_from_addr": company.from_email or settings.DEFAULT_FROM_EMAIL,
    }
    return render(request, "reports.html", context)


# --------------------------------------------------------------------------- #
# Reports → bill delivery: download a ZIP of GST PDFs or e-mail them
# --------------------------------------------------------------------------- #
BILLS_MAX = 300  # hard cap so one action never renders an unbounded batch


def _bills_queryset(request):
    """The invoice selection shared by the download + e-mail actions."""
    date_from = (request.POST.get("from") or "").strip()
    date_to = (request.POST.get("to") or "").strip()
    status = (request.POST.get("status") or "").strip()

    qs = Invoice.objects.prefetch_related("items").order_by("-invoice_date", "-pk")
    if date_from:
        qs = qs.filter(invoice_date__gte=date_from)
    if date_to:
        qs = qs.filter(invoice_date__lte=date_to)
    if status in ("Paid", "Due", "Partial"):
        qs = qs.filter(payment_status=status)
    return qs[:BILLS_MAX]


def _render_invoice_pdf(invoice: Invoice) -> bytes:
    """Render one invoice to PDF bytes (fresh render, no cache)."""
    with TemporaryDirectory() as tmp:
        out = Path(tmp) / f"{invoice.invoice_number}.pdf"
        render_pdf(_invoice_html(None, invoice), out)
        return out.read_bytes()


@require_POST
def bills_delivery(request):
    action = (request.POST.get("action") or "download").strip()
    invoices_qs = _bills_queryset(request)
    invoice_list = list(invoices_qs)

    if not invoice_list:
        messages.error(request, "No bills match the selected date range and status.")
        return redirect("reports")

    date_from = (request.POST.get("from") or "").strip() or "oldest"
    date_to = (request.POST.get("to") or "").strip() or "latest"
    stamp = timezone.localdate().isoformat()

    if action == "email":
        recipient = (request.POST.get("email") or "").strip() or CompanyProfile.load().email
        if not recipient or "@" not in recipient:
            messages.error(request, "Enter a valid e-mail address to send the bills to.")
            return redirect("reports")
        company = CompanyProfile.load()
        try:
            mail = EmailMessage(
                subject=f"{company.name} — {len(invoice_list)} GST bill(s) ({date_from} to {date_to})",
                body=(
                    f"Hello,\n\nPlease find attached {len(invoice_list)} GST invoice(s) from "
                    f"{company.name} for the period {date_from} to {date_to}.\n\n"
                    + "\n".join(
                        f"- {inv.invoice_number} | {inv.consignee_name} | "
                        f"Rs. {inv.total_amount} | {inv.payment_status}"
                        for inv in invoice_list
                    )
                    + f"\n\n— Sent from the {company.name} billing portal."
                ),
                from_email=company.from_email or settings.DEFAULT_FROM_EMAIL,
                to=[recipient],
            )
            for inv in invoice_list:
                mail.attach(f"{inv.invoice_number}.pdf", _render_invoice_pdf(inv), "application/pdf")
            sent = mail.send(fail_silently=False)
        except Exception as exc:  # SMTP mis-configuration must not 500 the page
            messages.error(request, f"E-mail could not be sent ({exc}). Configure SMTP under Settings.")
            return redirect("reports")
        messages.success(
            request,
            f"{sent} e-mail queued with {len(invoice_list)} PDF attachment(s) → {recipient}",
        )
        return redirect("reports")

    # Default action: download every selected bill as one ZIP archive.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for inv in invoice_list:
            zf.writestr(f"{inv.invoice_number}.pdf", _render_invoice_pdf(inv))
    buffer.seek(0)
    filename = f"bills_{date_from}_{date_to}_{stamp}.zip".replace(" ", "-")
    return FileResponse(buffer, as_attachment=True, filename=filename, content_type="application/zip")


# --------------------------------------------------------------------------- #
# Company settings
# --------------------------------------------------------------------------- #
def _smtp_console_hint() -> str:
    """Why SMTP is off, in the operator's terms — never prints a secret.

    Reads `.env` again *now*, so it can tell the difference between "file is
    missing", "key was never added" and "key was added after the last Reload".
    """
    if not DOTENV_PATH.exists():
        return (
            f"No .env file at {DOTENV_PATH} — create it in that exact folder "
            f"(the one holding manage.py, not your home folder): copy "
            f".env.example to .env, fill in EMAIL_HOST_USER / EMAIL_HOST_PASSWORD, "
            f"save, then Reload."
        )
    current = read_dotenv_keys(DOTENV_PATH)
    if not (current.get("EMAIL_HOST_USER") or "").strip():
        return (
            f"{DOTENV_PATH} exists but has no EMAIL_HOST_USER line (or it is "
            f"blank) — add EMAIL_HOST_USER= and EMAIL_HOST_PASSWORD= there, save, "
            f"then Reload."
        )
    if "EMAIL_HOST_USER" not in DOTENV_KEYS:
        return (
            f"EMAIL_HOST_USER is inside {DOTENV_PATH}, but this worker started "
            f"before it was saved — press Reload in the PythonAnywhere Web tab."
        )
    if not (current.get("EMAIL_HOST_PASSWORD") or "").strip():
        return (
            f"EMAIL_HOST_PASSWORD in {DOTENV_PATH} is blank — paste the 16-char "
            f"Gmail App Password, save, then Reload."
        )
    return (
        f"{DOTENV_PATH} has the credentials but {settings.EMAIL_BACKEND} is "
        f"active — check EMAIL_HOST / EMAIL_HOST_PORT there (README §12)."
    )


def _smtp_info(company) -> dict:
    """Live SMTP configuration shown on the Settings page (never the password)."""
    host = settings.EMAIL_HOST
    using_smtp = settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")
    login = settings.EMAIL_HOST_USER
    sender = (company.from_email or "").strip() or settings.DEFAULT_FROM_EMAIL
    gmail = "smtp.gmail.com" in (host or "").lower()
    return {
        "configured": using_smtp,
        "console": not using_smtp,
        # actionable reason + the absolute path we looked at (console mode only)
        "console_hint": "" if using_smtp else _smtp_console_hint(),
        "dotenv_path": str(DOTENV_PATH),
        "host": host or "—",
        "port": settings.EMAIL_PORT,
        "tls": settings.EMAIL_USE_TLS,
        "login": login,
        "sender": sender,
        "gmail": gmail,
        # Gmail rejects a From address that is neither the logged-in account
        # nor one of its verified aliases — flag it before the first real send.
        "gmail_warning": bool(gmail and login and sender and sender.lower() != login.lower()),
    }


@require_POST
def settings_test_email(request):
    """Settings → E-mail (SMTP) → "Send test e-mail" (proves the Gmail path)."""
    company = CompanyProfile.load()
    recipient = (request.POST.get("test_email_to") or "").strip() or company.email
    if not recipient or "@" not in recipient:
        messages.error(request, "Enter a valid e-mail address for the test message.")
        return redirect("settings")

    info = _smtp_info(company)
    if info["console"]:
        messages.error(request, "No SMTP server configured — " + info["console_hint"])
        return redirect("settings")

    try:
        mail = EmailMessage(
            subject=f"Test e-mail from {company.name}",
            body=(
                f"This is a test message from the {company.name} billing portal.\n\n"
                f"SMTP     : {info['host']}:{info['port']} "
                f"({'STARTTLS' if info['tls'] else 'no TLS'})\n"
                f"Login    : {info['login'] or '(none)'}\n"
                f"From     : {info['sender']}\n"
                f"To       : {recipient}\n"
                f"Sent at  : {timezone.localtime()}\n\n"
                "If this arrived, Reports → E-mail bills will deliver the GST PDFs too."
            ),
            from_email=info["sender"],
            to=[recipient],
        )
        mail.send(fail_silently=False)
    except Exception as exc:  # mis-configuration must never 500 the page
        messages.error(request, f"Test e-mail failed: {exc}")
    else:
        messages.success(
            request,
            f"Test e-mail sent to {recipient} via {info['host']}:{info['port']}.",
        )
    return redirect("settings")


@require_http_methods(["GET", "POST"])
def settings_view(request):
    company = CompanyProfile.load()
    if request.method == "POST":
        if (request.POST.get("action") or "") == "test_email":
            return settings_test_email(request)

        for field in (
            "name",
            "address",
            "phone",
            "gstin",
            "state_name",
            "state_code",
            "email",
            "from_email",
            "website",
            "pan",
            "bank_name",
            "account_number",
            "branch_ifsc",
            "terms_conditions",
            "declaration",
            "footer",
            "site_url",
            "default_payment_terms",
        ):
            if field in request.POST:
                setattr(company, field, (request.POST.get(field) or "").strip())
        logo = request.FILES.get("logo")
        if logo:
            company.logo = logo
        company.save()
        messages.success(request, "Company settings saved.")
        return redirect("settings")

    return render(
        request,
        "settings.html",
        {
            "page": "settings",
            "profile": company,
            "from_email_default": settings.DEFAULT_FROM_EMAIL,
            "next_invoice_number": peek_next_invoice_number(),
            "smtp": _smtp_info(company),
            # WhatsApp PDF links would404 for anyone but the developer
            "site_url_local": company.site_url.startswith("http://localhost")
            and not settings.DEBUG,
        },
    )


# --------------------------------------------------------------------------- #
# JSON APIs used by the POS
# --------------------------------------------------------------------------- #
@require_GET
def api_products(request):
    q = request.GET.get("q", "").strip()
    qs = Product.objects.filter(is_active=True)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(hsn_sac__icontains=q) | Q(category__icontains=q))
    data = [
        {
            "id": p.id,
            "name": p.name,
            "hsn_sac": p.hsn_sac,
            "gst_rate": p.gst_rate,
            "unit": p.unit,
            "rate": p.selling_price,
            "cost": p.cost_price,
            "stock": p.stock,
            "category": p.category,
        }
        for p in qs[:300]
    ]
    return JsonResponse({"products": data})


@require_POST
def api_quote(request):
    """Live cart totals (CGST/SGST or IGST + round off + amount in words)."""
    payload = _json_body(request)
    same_state = bool(payload.get("same_state", True))
    totals = quote_totals(payload.get("items") or [], same_state)
    return JsonResponse({"totals": totals}, encoder=DecimalEncoder)


@require_POST
def api_create_invoice(request):
    """
    Creates an invoice from the POS cart.

    Payload:
    {
      "invoice_date": "YYYY-MM-DD",
      "customer_id": 1|null,
      "consignee": {"name","address","gstin","state_name","state_code"},
      "has_buyer": false,
      "buyer": {...},
      "meta": {"delivery_note","payment_terms","supplier_ref","other_references",
               "buyer_order_no","order_date"},
      "dispatch": {"despatch_doc_number","delivery_note_date","despatched_through",
                   "destination","terms_conditions","notes"},
      "payment_mode": "Cash|UPI|Card|Bank Transfer|Cheque|Credit",
      "payment_status": "Paid|Due|Partial",
      "items": [{"product_id","description","hsn_sac","gst_rate","qty","unit","rate","cost"}]
    }
    """
    payload = _json_body(request)
    try:
        invoice = create_invoice(payload)
    except InvoiceError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    except Exception as exc:  # pragma: no cover - defensive
        return JsonResponse({"ok": False, "error": f"Could not create invoice: {exc}"}, status=500)

    company = CompanyProfile.load()
    pdf_url = request.build_absolute_uri(reverse("invoice_pdf", args=[invoice.pk]))
    message = build_whatsapp_message(invoice, company)
    return JsonResponse(
        {
            "ok": True,
            "id": invoice.pk,
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date.isoformat(),
            "subtotal": invoice.subtotal,
            "cgst_amount": invoice.cgst_amount,
            "sgst_amount": invoice.sgst_amount,
            "igst_amount": invoice.igst_amount,
            # what the Output IGST row shows: CGST + SGST on intra-state bills
            "igst_display": invoice.igst_display,
            "tax_amount": invoice.tax_amount,
            "round_off": invoice.round_off,
            "total_amount": invoice.total_amount,
            "amount_in_words": invoice.amount_in_words,
            "tax_in_words": invoice.tax_in_words,
            "same_state": invoice.same_state,
            "payment_status": invoice.payment_status,
            "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
            "amount_paid": invoice.amount_paid,
            "balance_due": invoice.balance_due,
            "pdf_url": pdf_url,
            "download_url": f"{pdf_url}?download=1",
            "whatsapp_url": whatsapp_link(invoice.whatsapp_number, message),
            "detail_url": reverse("invoice_detail", args=[invoice.pk]),
            # so the POS can refresh the "next bill no" hint without a reload
            "next_invoice_number": peek_next_invoice_number(),
        },
        encoder=DecimalEncoder,
    )


# --------------------------------------------------------------------------- #
# Purchases — supplier stock-in bills (auto-synced with stock + Expenses)
# --------------------------------------------------------------------------- #
def _purchase_items_from_post(request) -> list:
    """The purchase form serialises its grid to a JSON `items` field."""
    try:
        raw = json.loads(request.POST.get("items") or "[]")
    except (TypeError, ValueError):
        raw = []
    return raw if isinstance(raw, list) else []


@require_http_methods(["GET", "POST"])
def purchases(request):
    if request.method == "POST":
        return purchase_new(request)

    q = request.GET.get("q", "").strip()
    mode = request.GET.get("mode", "").strip()
    status = request.GET.get("status", "").strip()
    qs = PurchaseBill.objects.all()
    if q:
        qs = qs.filter(Q(bill_no__icontains=q) | Q(supplier_name__icontains=q))
    if mode:
        qs = qs.filter(payment_mode=mode)

    base_qs = qs
    if status in ("Paid", "Due", "Partial"):
        qs = qs.filter(payment_status=status)
    rows = list(qs.select_related("expense")[:500])

    # Separate buckets so Due / Partially Paid supplier bills list on their own.
    status_counts = {"All": base_qs.count()}
    for value in ("Paid", "Due", "Partial"):
        status_counts[value] = base_qs.filter(payment_status=value).count()

    # Dealer (supplier) ledger — Paid / Due / Partial per supplier, ignoring
    # the list filters so the panel always shows the full picture.
    dealers: dict = {}
    for bill in PurchaseBill.objects.all().only(
        "supplier_name", "payment_status", "total_amount", "amount_paid"
    ):
        row = dealers.setdefault(
            bill.supplier_name,
            {"name": bill.supplier_name, "bills": 0, "total": Decimal("0"),
             "paid": Decimal("0"), "outstanding": Decimal("0"),
             "due_count": 0, "partial_count": 0, "paid_count": 0},
        )
        row["bills"] += 1
        row["total"] += bill.total_amount
        row["paid"] += bill.amount_paid or Decimal("0")
        row["outstanding"] += bill.balance_due
        if bill.payment_status == "Paid":
            row["paid_count"] += 1
        elif bill.payment_status == "Partial":
            row["partial_count"] += 1
        else:
            row["due_count"] += 1
    dealer_rows = sorted(
        dealers.values(), key=lambda r: (-r["outstanding"], r["name"].lower())
    )

    return render(
        request,
        "purchases.html",
        {
            "page": "purchases",
            "bills": rows,
            "q": q,
            "mode": mode,
            "status": status,
            "modes": PURCHASE_PAYMENT_MODE_CHOICES,
            "status_counts": status_counts,
            "stock_in_total": sum((b.total_amount for b in rows), Decimal("0")),
            "outstanding_total": sum(
                (b.balance_due for b in base_qs if b.payment_status != "Paid"),
                Decimal("0"),
            ),
            "dealer_rows": dealer_rows,
            "dealer_total": sum((r["total"] for r in dealer_rows), Decimal("0")),
            "dealer_outstanding": sum((r["outstanding"] for r in dealer_rows), Decimal("0")),
        },
    )


def _purchase_form_context(bill=None) -> dict:
    products = list(Product.objects.filter(is_active=True).order_by("name"))
    products_json = json.dumps(
        [
            {"id": p.id, "name": p.name, "unit": p.unit, "cost_price": float(p.cost_price or 0)}
            for p in products
        ]
    )
    existing = []
    if bill:
        existing = [
            {"product_id": i.product_id, "quantity": i.quantity, "unit_cost": float(i.unit_cost)}
            for i in bill.items.all()
        ]
    return {
        "page": "purchases",
        "bill": bill,
        "modes": PURCHASE_PAYMENT_MODE_CHOICES,
        "payment_statuses": PAYMENT_STATUS_CHOICES,
        "today": timezone.localdate().isoformat(),
        "products": products,
        "products_json": products_json,
        "existing_items_json": json.dumps(existing),
    }


@require_http_methods(["GET", "POST"])
def purchase_new(request):
    if request.method == "POST":
        try:
            bill = create_purchase(
                {
                    "bill_no": request.POST.get("bill_no"),
                    "supplier_name": request.POST.get("supplier_name"),
                    "supplier_phone": request.POST.get("supplier_phone"),
                    "supplier_gstin": request.POST.get("supplier_gstin"),
                    "bill_date": request.POST.get("bill_date"),
                    "payment_mode": request.POST.get("payment_mode"),
                    "payment_status": request.POST.get("payment_status"),
                    "amount_paid": request.POST.get("amount_paid"),
                    "notes": request.POST.get("notes"),
                    "items": _purchase_items_from_post(request),
                },
                bill_file=request.FILES.get("bill_file"),
            )
        except InvoiceError as exc:
            messages.error(request, str(exc))
            return redirect("purchases")
        messages.success(
            request,
            f"Purchase {bill.bill_no} saved — stock updated, expense of ₹{bill.total_amount:,.2f} added.",
        )
        return redirect("purchases")

    return render(request, "purchase_form.html", _purchase_form_context())


@require_http_methods(["GET", "POST"])
def purchase_edit(request, pk):
    bill = get_object_or_404(PurchaseBill.objects.prefetch_related("items"), pk=pk)
    if request.method == "POST":
        try:
            update_purchase(
                bill,
                {
                    "bill_no": request.POST.get("bill_no"),
                    "supplier_name": request.POST.get("supplier_name"),
                    "supplier_phone": request.POST.get("supplier_phone"),
                    "supplier_gstin": request.POST.get("supplier_gstin"),
                    "bill_date": request.POST.get("bill_date"),
                    "payment_mode": request.POST.get("payment_mode"),
                    "payment_status": request.POST.get("payment_status"),
                    "amount_paid": request.POST.get("amount_paid"),
                    "notes": request.POST.get("notes"),
                    "items": _purchase_items_from_post(request),
                },
                bill_file=request.FILES.get("bill_file"),
            )
        except InvoiceError as exc:
            messages.error(request, str(exc))
            return redirect("purchase_edit", pk=pk)
        messages.success(request, f"Purchase {bill.bill_no} updated — stock and expense re-synced.")
        return redirect("purchases")

    return render(request, "purchase_form.html", _purchase_form_context(bill))


@require_POST
def purchase_delete(request, pk):
    bill = get_object_or_404(PurchaseBill, pk=pk)
    number, amount = bill.bill_no, bill.total_amount
    delete_purchase(bill)
    messages.success(
        request,
        f"Purchase {number} deleted — stock reversed and the ₹{amount:,.2f} expense removed.",
    )
    return redirect("purchases")


@require_POST
def purchase_payment(request, pk):
    """Record a payment to the supplier against a Due / Partially Paid bill.

    Paying the full balance moves the bill to **Paid** (the settled amount is
    stored in `amount_paid`, so partial payments stay auditable).
    """
    bill = get_object_or_404(PurchaseBill, pk=pk)
    amount = _d(request.POST.get("amount"))

    if bill.payment_status == "Paid":
        messages.info(request, f"Purchase {bill.bill_no} is already fully paid.")
        return redirect("purchases")
    if amount <= 0:
        messages.error(request, "Enter an amount greater than zero.")
        return redirect("purchases")

    balance = bill.balance_due
    if amount > balance:
        messages.error(
            request,
            f"Amount exceeds the balance due (₹{balance:,.2f}) on {bill.bill_no}.",
        )
        return redirect("purchases")

    bill.amount_paid = (bill.amount_paid or Decimal("0")) + amount
    if bill.amount_paid >= bill.total_amount:
        bill.payment_status = "Paid"
        bill.amount_paid = bill.total_amount
        messages.success(
            request,
            f"{bill.bill_no} fully paid — ₹{amount:,.2f} sent to {bill.supplier_name}, moved to Paid.",
        )
    else:
        bill.payment_status = "Partial"
        messages.success(
            request,
            f"₹{amount:,.2f} paid on {bill.bill_no} — balance ₹{bill.balance_due:,.2f} still due.",
        )
    bill.save(update_fields=["amount_paid", "payment_status", "updated_at"])
    return redirect("purchases")


# --------------------------------------------------------------------------- #
# Quotations — create, Approve → Invoice, Deny, PDF, WhatsApp
# --------------------------------------------------------------------------- #
@require_http_methods(["GET", "POST"])
def quotations(request):
    if request.method == "POST":
        return quotation_new(request)

    status = (request.GET.get("status") or "").strip().upper()
    qs = Quotation.objects.select_related("converted_invoice")
    if status in ("PENDING", "APPROVED", "DENIED"):
        qs = qs.filter(status=status)
    rows = list(qs[:500])
    # Pre-build the WhatsApp message per row so the modal can share the
    # quotation PDF + details through the system share sheet (app.js).
    company = CompanyProfile.load()
    for q in rows:
        q.wa_text = build_quotation_message(q, company)
    counts = {
        "ALL": Quotation.objects.count(),
        "PENDING": Quotation.objects.filter(status="PENDING").count(),
        "APPROVED": Quotation.objects.filter(status="APPROVED").count(),
        "DENIED": Quotation.objects.filter(status="DENIED").count(),
    }
    return render(
        request,
        "quotations.html",
        {
            "page": "quotations",
            "quotations_list": rows,
            "status": status,
            "counts": counts,
            "pending_total": sum(
                (q.total_amount for q in rows if q.status == "PENDING"), Decimal("0")
            ),
        },
    )


@require_http_methods(["GET", "POST"])
def quotation_new(request):
    if request.method == "POST":
        try:
            quotation = create_quotation(_json_body(request) if request.content_type == "application/json" else _quotation_payload(request))
        except InvoiceError as exc:
            messages.error(request, str(exc))
            return redirect("quotations")
        messages.success(request, f"Quotation {quotation.quote_no} created — awaiting approval.")
        return redirect("quotations")

    return render(request, "quotation_form.html", _quotation_form_context())


def _quotation_form_context(quotation=None) -> dict:
    """Shared context for the new-quotation and edit-quotation forms."""
    company = CompanyProfile.load()
    existing = []
    if quotation:
        existing = [
            {
                "product_id": i.product_id,
                "description": i.product_name,
                "hsn_sac": i.hsn_sac,
                "gst_rate": i.gst_rate,
                "qty": float(i.quantity),
                "unit": i.unit,
                "rate": float(i.unit_price),
                "cost": float(i.unit_cost),
            }
            for i in quotation.items.all()
        ]
    return {
        "page": "quotations",
        "quotation": quotation,
        "next_quote_no": peek_next_quotation_number(),
        "existing_items_json": json.dumps(existing),
        "today": timezone.localdate().isoformat(),
        "default_valid": (timezone.localdate() + timedelta(days=15)).isoformat(),
        "products": Product.objects.filter(is_active=True).order_by("name"),
        "customers": Customer.objects.all().order_by("name"),
        "company_state_code": company.state_code,
        "company_state_name": company.state_name,
        "terms_conditions": company.terms_conditions,
        "default_payment_terms": company.default_payment_terms,
    }


@require_http_methods(["GET", "POST"])
def quotation_edit(request, pk):
    """Edit a quotation that has not been invoiced yet (quote no. stays)."""
    quotation = get_object_or_404(Quotation.objects.prefetch_related("items"), pk=pk)
    if quotation.status == "APPROVED" and quotation.converted_invoice_id:
        messages.error(
            request,
            f"{quotation.quote_no} was already invoiced as "
            f"{quotation.converted_invoice.invoice_number} — edit that invoice instead.",
        )
        return redirect("quotations")

    if request.method == "POST":
        try:
            update_quotation(
                quotation,
                _json_body(request)
                if request.content_type == "application/json"
                else _quotation_payload(request),
            )
        except InvoiceError as exc:
            messages.error(request, str(exc))
            return redirect("quotation_edit", pk=pk)
        messages.success(request, f"Quotation {quotation.quote_no} updated.")
        return redirect("quotations")

    return render(request, "quotation_form.html", _quotation_form_context(quotation))


def _quotation_payload(request) -> dict:
    """Builds the `create_quotation` payload from the HTML form (JSON items)."""
    payload = {
        "quote_date": request.POST.get("quote_date"),
        "valid_until": request.POST.get("valid_until"),
        "customer_id": request.POST.get("customer_id") or None,
        "consignee": {
            "name": request.POST.get("consignee_name"),
            "address": request.POST.get("consignee_address"),
            "gstin": request.POST.get("consignee_gstin"),
            "state_name": request.POST.get("consignee_state_name"),
            "state_code": request.POST.get("consignee_state_code"),
        },
        "has_buyer": request.POST.get("has_buyer") == "on",
        "buyer": {
            "name": request.POST.get("buyer_name"),
            "address": request.POST.get("buyer_address"),
            "gstin": request.POST.get("buyer_gstin"),
            "state_name": request.POST.get("buyer_state_name"),
            "state_code": request.POST.get("buyer_state_code"),
        },
        "meta": {
            "delivery_note": request.POST.get("delivery_note"),
            "payment_terms": request.POST.get("payment_terms"),
            "supplier_ref": request.POST.get("supplier_ref"),
            "other_references": request.POST.get("other_references"),
            "buyer_order_no": request.POST.get("buyer_order_no"),
            "order_date": request.POST.get("order_date"),
        },
        "dispatch": {
            "despatch_doc_number": request.POST.get("despatch_doc_number"),
            "delivery_note_date": request.POST.get("delivery_note_date"),
            "despatched_through": request.POST.get("despatched_through"),
            "destination": request.POST.get("destination"),
            "terms_conditions": request.POST.get("terms_conditions"),
            "notes": request.POST.get("notes"),
        },
        "items": _purchase_items_from_post(request),
    }
    return payload


def _invoice_edit_payload(request) -> dict:
    """Builds the `update_invoice` payload from the edit form (JSON items)."""
    return {
        "invoice_date": request.POST.get("invoice_date"),
        "due_date": request.POST.get("due_date"),
        "customer_id": request.POST.get("customer_id") or None,
        "payment_mode": request.POST.get("payment_mode"),
        "payment_status": request.POST.get("payment_status"),
        "amount_paid": request.POST.get("amount_paid"),
        "consignee": {
            "name": request.POST.get("consignee_name"),
            "address": request.POST.get("consignee_address"),
            "gstin": request.POST.get("consignee_gstin"),
            "state_name": request.POST.get("consignee_state_name"),
            "state_code": request.POST.get("consignee_state_code"),
        },
        "has_buyer": request.POST.get("has_buyer") == "on",
        "buyer": {
            "name": request.POST.get("buyer_name"),
            "address": request.POST.get("buyer_address"),
            "gstin": request.POST.get("buyer_gstin"),
            "state_name": request.POST.get("buyer_state_name"),
            "state_code": request.POST.get("buyer_state_code"),
        },
        "meta": {
            "delivery_note": request.POST.get("delivery_note"),
            "payment_terms": request.POST.get("payment_terms"),
            "supplier_ref": request.POST.get("supplier_ref"),
            "other_references": request.POST.get("other_references"),
            "buyer_order_no": request.POST.get("buyer_order_no"),
            "order_date": request.POST.get("order_date"),
        },
        "dispatch": {
            "despatch_doc_number": request.POST.get("despatch_doc_number"),
            "delivery_note_date": request.POST.get("delivery_note_date"),
            "despatched_through": request.POST.get("despatched_through"),
            "destination": request.POST.get("destination"),
            "terms_conditions": request.POST.get("terms_conditions"),
            "notes": request.POST.get("notes"),
        },
    }


@require_POST
def quotation_approve(request, pk):
    """Approve → creates the INF-26/27-0001 invoice, deducts stock (idempotent)."""
    quotation = get_object_or_404(Quotation, pk=pk)
    try:
        invoice = approve_quotation(quotation)
    except InvoiceError as exc:
        messages.error(request, str(exc))
        return redirect("quotations")
    messages.success(
        request,
        f"{quotation.quote_no} approved — invoice {invoice.invoice_number} created, stock deducted.",
    )
    return redirect("invoice_detail", pk=invoice.pk)


@require_POST
def quotation_deny(request, pk):
    quotation = get_object_or_404(Quotation, pk=pk)
    try:
        deny_quotation(quotation, request.POST.get("reason") or "")
    except InvoiceError as exc:
        messages.error(request, str(exc))
        return redirect("quotations")
    messages.info(request, f"{quotation.quote_no} denied — no invoice or stock impact.")
    return redirect("quotations")


@require_POST
def quotation_delete(request, pk):
    quotation = get_object_or_404(Quotation, pk=pk)
    if quotation.status == "APPROVED" and quotation.converted_invoice_id:
        messages.error(
            request,
            f"{quotation.quote_no} was already invoiced as {quotation.converted_invoice.invoice_number} — delete that invoice first.",
        )
        return redirect("quotations")
    number = quotation.quote_no
    quotation.delete()
    messages.success(request, f"Quotation {number} deleted.")
    return redirect("quotations")


def _quotation_html(request, quotation: Quotation) -> str:
    """Same context shape as `_invoice_html` so the shared GST template works."""
    from .gst import rate_label

    company = CompanyProfile.load()
    items = list(quotation.items.all())
    totals = compute_totals(
        [{"hsn_sac": i.hsn_sac, "gst_rate": i.gst_rate, "amount": i.line_total} for i in items],
        quotation.same_state,
    )
    return render_to_string(
        "invoice_pdf.html",
        {
            "invoice": quotation,
            "items": items,
            "hsn_groups": quotation.hsn_groups(),
            "company": company,
            "rate_rows": totals["rate_rows"],
            "cgst_label": rate_label(totals["rate_rows"], "cgst"),
            "sgst_label": rate_label(totals["rate_rows"], "sgst"),
            "igst_label": (
                rate_label(totals["rate_rows"], "gst")
                if quotation.same_state
                else rate_label(totals["rate_rows"], "igst")
            ),
            "blank_rows": range(max(0, 4 - len(items))),
            "doc_kind": "quotation",
        },
        request=request,
    )


def quotation_pdf(request, pk):
    quotation = get_object_or_404(Quotation.objects.prefetch_related("items"), pk=pk)
    output = render_pdf(_quotation_html(request, quotation), _pdf_path(quotation, prefix="qtn"))
    return _pdf_response(request, output, quotation.quote_no)


@require_GET
def quotation_send(request, pk):
    quotation = get_object_or_404(Quotation, pk=pk)
    company = CompanyProfile.load()
    return redirect(whatsapp_link(quotation.whatsapp_number, build_quotation_message(quotation, company)))


@require_GET
def quotation_view(request, pk):
    """Dedicated full-screen PDF viewer page for a quotation."""
    quotation = get_object_or_404(Quotation, pk=pk)
    company = CompanyProfile.load()
    pdf_url = reverse("quotation_pdf", args=[quotation.pk])
    return render(
        request,
        "pdf_viewer_page.html",
        {
            "page": "quotations",
            "doc_title": quotation.quote_no,
            "pdf_url": pdf_url,
            "download_url": f"{pdf_url}?mode=download",
            "whatsapp_url": whatsapp_link(
                quotation.whatsapp_number, build_quotation_message(quotation, company)
            ),
            "back_url": reverse("quotations"),
            "back_label": "Back to quotations",
        },
    )
