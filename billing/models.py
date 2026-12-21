"""
Models for the Infonusolutions GST Billing & POS application.

Every field required by the mandatory GST Tax Invoice layout is captured
either on the company profile (seller side), on the invoice header (buyer,
dispatch and metadata blocks) or snapshotted onto each InvoiceItem so that
historical GST and Profit & Loss figures never drift when a product is edited.
"""
from decimal import Decimal

from django.db import models
from django.db.models import Sum
from django.urls import reverse


# --------------------------------------------------------------------------- #
# Choice sets
# --------------------------------------------------------------------------- #
GST_RATE_CHOICES = [
    (0, "0%"),
    (5, "5%"),
    (12, "12%"),
    (18, "18%"),
    (28, "28%"),
]

UNIT_CHOICES = [
    ("Nos", "Nos"),
    ("Pcs", "Pcs"),
    ("Pair", "Pair"),
    ("Set", "Set"),
    ("Box", "Box"),
    ("Pack", "Pack"),
    ("Kg", "Kg"),
    ("Gm", "Gm"),
    ("Ltr", "Ltr"),
    ("Mtr", "Mtr"),
    ("Ton", "Ton"),
    ("Hour", "Hour"),
    ("Day", "Day"),
    ("Month", "Month"),
    ("Year", "Year"),
    ("Service", "Service"),
]

PAYMENT_MODE_CHOICES = [
    ("Cash", "Cash"),
    ("UPI", "UPI"),
    ("Card", "Card"),
    ("Bank Transfer", "Bank Transfer"),
    ("Cheque", "Cheque"),
    ("Credit", "Credit"),
]

PAYMENT_STATUS_CHOICES = [
    ("Paid", "Paid"),
    ("Due", "Due"),
    ("Partial", "Partially Paid"),
]

EXPENSE_CATEGORY_CHOICES = [
    ("Rent", "Rent"),
    ("Salary", "Salary"),
    ("Utilities", "Utilities"),
    ("Marketing", "Marketing"),
    ("Transport", "Transport"),
    ("Supplies", "Supplies"),
    ("Maintenance", "Maintenance"),
    ("Stock Purchase", "Stock Purchase"),
    ("Other", "Other"),
]

PURCHASE_PAYMENT_MODE_CHOICES = [
    ("CASH", "Cash"),
    ("UPI", "UPI"),
    ("CARD", "Card"),
    ("BANK", "Bank Transfer"),
    ("CREDIT", "Credit"),
]

QUOTATION_STATUS_CHOICES = [
    ("PENDING", "Pending"),
    ("APPROVED", "Approved"),
    ("DENIED", "Denied"),
]


# --------------------------------------------------------------------------- #
# CompanyProfile — the seller / settings block of the invoice
# --------------------------------------------------------------------------- #
class CompanyProfile(models.Model):
    """Singleton-style row holding the company settings of the invoice."""

    name = models.CharField(max_length=200, default="Infonusolutions")
    logo = models.ImageField(upload_to="logos/", blank=True, null=True)
    address = models.TextField(blank=True, default="")
    phone = models.CharField(max_length=50, blank=True, default="")
    gstin = models.CharField("GSTIN / UIN", max_length=20, blank=True, default="")
    state_name = models.CharField(max_length=100, blank=True, default="")
    state_code = models.CharField("State Code", max_length=10, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    from_email = models.EmailField(
        "Default from e-mail",
        max_length=254,
        blank=True,
        default="",
        help_text="Sender address for e-mailed bills; blank = DEFAULT_FROM_EMAIL",
    )
    website = models.URLField(blank=True, default="https://www.infonusolutions.com")
    pan = models.CharField("Company PAN", max_length=20, blank=True, default="")

    # Bank details block (page 2)
    bank_name = models.CharField(max_length=200, blank=True, default="")
    account_number = models.CharField(max_length=50, blank=True, default="")
    branch_ifsc = models.CharField("Branch & IFSC Code", max_length=100, blank=True, default="")

    # Legal blocks (page 2)
    terms_conditions = models.TextField(blank=True, default="")
    declaration = models.TextField(
        blank=True,
        default=(
            "We declare that this invoice shows the actual price of the goods "
            "and services described and that all particulars are true and correct."
        ),
    )
    footer = models.CharField(
        max_length=255,
        blank=True,
        default="This is a Computer Generated Invoice",
    )

    # Integrations (numbering is INF-26/27-0001, FY serial via YearSequence)
    site_url = models.URLField(
        default="http://localhost:8000",
        help_text="Public base URL used inside WhatsApp PDF links.",
    )
    default_payment_terms = models.CharField(max_length=200, blank=True, default="Immediate")

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Company Profile"
        verbose_name_plural = "Company Profile"

    def __str__(self) -> str:
        return self.name

    @classmethod
    def load(cls) -> "CompanyProfile":
        profile, _ = cls.objects.get_or_create(pk=1)
        return profile

    @property
    def state_label(self) -> str:
        if self.state_name and self.state_code:
            return f"{self.state_name} ({self.state_code})"
        return self.state_name or self.state_code

    @property
    def logo_url(self) -> str:
        return self.logo.url if self.logo else ""


# --------------------------------------------------------------------------- #
# Product / Service catalogue
# --------------------------------------------------------------------------- #
class Product(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    hsn_sac = models.CharField("HSN/SAC", max_length=20, blank=True, default="")
    gst_rate = models.IntegerField("GST %", choices=GST_RATE_CHOICES, default=18)
    unit = models.CharField("Unit (Per)", max_length=20, choices=UNIT_CHOICES, default="Nos", blank=True)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    selling_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    category = models.CharField(max_length=100, blank=True, default="")
    stock = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="0 means stock is not tracked for this item.",
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def margin(self) -> Decimal:
        return self.selling_price - self.cost_price

    @property
    def low_stock(self) -> bool:
        return self.stock > 0 and self.stock <= 5


# --------------------------------------------------------------------------- #
# Customer directory
# --------------------------------------------------------------------------- #
class Customer(models.Model):
    name = models.CharField(max_length=200)
    phone = models.CharField(max_length=50, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    gstin = models.CharField("GSTIN / UIN", max_length=20, blank=True, default="")
    state_name = models.CharField(max_length=100, blank=True, default="")
    state_code = models.CharField("State Code", max_length=10, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    @property
    def state_label(self) -> str:
        if self.state_name and self.state_code:
            return f"{self.state_name} ({self.state_code})"
        return self.state_name or self.state_code

    @property
    def total_spend(self) -> Decimal:
        return (
            self.invoices.aggregate(t=Sum("total_amount"))["t"] or Decimal("0.00")
        )

    @property
    def invoice_count(self) -> int:
        return self.invoices.count()


# --------------------------------------------------------------------------- #
# Invoice + line items
# --------------------------------------------------------------------------- #
class Invoice(models.Model):
    invoice_number = models.CharField(max_length=40, unique=True)
    invoice_date = models.DateField()

    # Consignee (ship-to) — always required
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoices"
    )
    consignee_name = models.CharField(max_length=200)
    consignee_address = models.TextField(blank=True, default="")
    consignee_gstin = models.CharField("Consignee GSTIN / UIN", max_length=20, blank=True, default="")
    consignee_state_name = models.CharField(max_length=100, blank=True, default="")
    consignee_state_code = models.CharField(max_length=10, blank=True, default="")

    # Buyer (bill-to) — optional, if other than consignee
    has_buyer = models.BooleanField(default=False)
    buyer_name = models.CharField(max_length=200, blank=True, default="")
    buyer_address = models.TextField(blank=True, default="")
    buyer_gstin = models.CharField("Buyer GSTIN / UIN", max_length=20, blank=True, default="")
    buyer_state_name = models.CharField(max_length=100, blank=True, default="")
    buyer_state_code = models.CharField(max_length=10, blank=True, default="")

    # Invoice metadata grid (top-right block)
    delivery_note = models.CharField(max_length=100, blank=True, default="")
    payment_terms = models.CharField(max_length=200, blank=True, default="")
    supplier_ref = models.CharField("Supplier's Ref.", max_length=100, blank=True, default="")
    other_references = models.CharField("Other Reference(s)", max_length=200, blank=True, default="")
    buyer_order_no = models.CharField("Buyer's Order No.", max_length=100, blank=True, default="")
    order_date = models.DateField(null=True, blank=True)

    # Dispatch / delivery details, terms and note (middle-right block)
    despatch_doc_number = models.CharField(max_length=100, blank=True, default="")
    delivery_note_date = models.DateField(null=True, blank=True)
    despatched_through = models.CharField(max_length=200, blank=True, default="")
    destination = models.CharField(max_length=200, blank=True, default="")
    terms_conditions = models.TextField(blank=True, default="")
    notes = models.TextField("Note", blank=True, default="")

    # Payment
    payment_mode = models.CharField(max_length=30, choices=PAYMENT_MODE_CHOICES, default="Cash")
    payment_status = models.CharField(max_length=10, choices=PAYMENT_STATUS_CHOICES, default="Paid")
    due_date = models.DateField(
        "Due date",
        null=True,
        blank=True,
        help_text="Payment due date — required for Due and Partially Paid bills",
    )
    amount_paid = models.DecimalField("Amount paid", max_digits=14, decimal_places=2, default=Decimal("0"))

    # Snapshot of the calculated totals
    same_state = models.BooleanField(default=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    igst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    round_off = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    amount_in_words = models.CharField(max_length=400, blank=True, default="")
    tax_in_words = models.CharField(max_length=400, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-invoice_date", "-id"]

    def __str__(self) -> str:
        return self.invoice_number

    def get_absolute_url(self) -> str:
        return reverse("invoice_detail", args=[self.pk])

    @property
    def pdf_url(self) -> str:
        return reverse("invoice_pdf", args=[self.pk])

    @property
    def buyer_state_label(self) -> str:
        if self.buyer_state_name and self.buyer_state_code:
            return f"{self.buyer_state_name} ({self.buyer_state_code})"
        return self.buyer_state_name or self.buyer_state_code

    @property
    def consignee_state_label(self) -> str:
        if self.consignee_state_name and self.consignee_state_code:
            return f"{self.consignee_state_name} ({self.consignee_state_code})"
        return self.consignee_state_name or self.consignee_state_code

    @property
    def display_tax_label(self) -> str:
        """Human readable tax summary, e.g. 'CGST 9% + SGST 9%'."""
        if self.igst_amount or not self.same_state:
            rate = self.items.first().gst_rate if self.items.exists() else 0
            return f"IGST {rate}%" if self.igst_amount else "IGST"
        return f"CGST + SGST"

    @property
    def igst_display(self) -> Decimal:
        """Output IGST as shown on the bill (POS, detail page and PDF).

        The GST rate is always split into two equal halves — CGST and SGST —
        on intra-state supply, so this re-combines those halves (CGST + SGST)
        to carry the full tax in the Output IGST row. Inter-state supply keeps
        the IGST itself. Stored values are untouched, so `display_tax_label`
        and the HSN breakdown on page 2 keep working as before.
        """
        if self.same_state:
            return (self.cgst_amount or Decimal("0")) + (self.sgst_amount or Decimal("0"))
        return self.igst_amount or Decimal("0")

    @property
    def gst_rates(self):
        return sorted({i.gst_rate for i in self.items.all()})

    @property
    def profit(self) -> Decimal:
        cost = sum((i.unit_cost * i.qty for i in self.items.all()), Decimal("0.00"))
        return self.subtotal - cost

    @property
    def balance_due(self) -> Decimal:
        """Still to be collected: 0 once the bill is fully paid."""
        if self.payment_status == "Paid":
            return Decimal("0.00")
        balance = self.total_amount - (self.amount_paid or Decimal("0"))
        return balance if balance > 0 else Decimal("0.00")

    @property
    def is_overdue(self) -> bool:
        from django.utils import timezone

        return bool(
            self.due_date
            and self.payment_status != "Paid"
            and self.due_date < timezone.localdate()
        )

    def hsn_groups(self):
        """HSN/SAC grouped tax breakdown rows for page 2 of the invoice."""
        from billing.gst import build_hsn_groups

        rows = build_hsn_groups(
            [
                {
                    "hsn_sac": i.hsn_sac,
                    "gst_rate": i.gst_rate,
                    "taxable": i.amount,
                    "same_state": self.same_state,
                }
                for i in self.items.all()
            ]
        )
        return rows

    @property
    def whatsapp_number(self) -> str:
        phone = (self.customer.phone if self.customer_id else "") or ""
        digits = "".join(ch for ch in phone if ch.isdigit())
        if len(digits) == 10:
            digits = "91" + digits
        return digits


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="invoice_items"
    )
    description = models.CharField(max_length=400)

    # Snapshots so history survives product edits
    hsn_sac = models.CharField("HSN/SAC", max_length=20, blank=True, default="")
    gst_rate = models.IntegerField("GST %", default=18)
    qty = models.DecimalField(max_digits=12, decimal_places=2, default=1)
    unit = models.CharField(max_length=20, blank=True, default="Nos", db_column="unit_per")
    unit_price = models.DecimalField("Rate", max_digits=12, decimal_places=2, default=0)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.description} x {self.qty}"

    @property
    def taxable_value(self) -> Decimal:
        return self.amount

    @property
    def tax_value(self) -> Decimal:
        return self.amount * Decimal(self.gst_rate) / Decimal(100)


# --------------------------------------------------------------------------- #
# Expenses — required for true net profit / loss
# --------------------------------------------------------------------------- #
class Expense(models.Model):
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=50, choices=EXPENSE_CATEGORY_CHOICES, default="Other")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    date = models.DateField()
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self) -> str:
        return f"{self.title} ({self.amount})"


# --------------------------------------------------------------------------- #
# YearSequence — concurrency-safe INF-26/27-0001 document numbering
# --------------------------------------------------------------------------- #
class YearSequence(models.Model):
    """Per-financial-year serial counter so `INF-26/27-0001` numbers can never collide.

    One row per (document kind, financial year). `year` holds the *start* year
    of the financial year (FY 2026-27 → 2026) and `last_no` is the highest
    serial handed out for that year — it only ever grows, so deleting a document
    can never make a number be reused. The row is locked with
    `select_for_update()` inside `transaction.atomic()` while a number is
    allocated, which serialises concurrent billing even on multi-worker
    deployments (and SQLite takes a whole-DB write lock anyway). Serials run
    0001–9999 per financial year and restart fresh from 0001 every 1 April
    (1 January does not reset the counter).
    """

    KIND_INVOICE = "invoice"
    KIND_QUOTATION = "quotation"
    KIND_CHOICES = [(KIND_INVOICE, "Invoice"), (KIND_QUOTATION, "Quotation")]

    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=KIND_INVOICE)
    year = models.PositiveIntegerField()
    last_no = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["kind", "year"], name="uniq_year_sequence_kind_year")
        ]
        ordering = ["-year", "kind"]

    def __str__(self) -> str:
        return f"{self.kind} {self.year} → {self.last_no}"


# --------------------------------------------------------------------------- #
# PurchaseBill — supplier stock-in, auto-synced with stock + Expenses
# --------------------------------------------------------------------------- #
class PurchaseBill(models.Model):
    bill_no = models.CharField("Supplier Bill / Invoice No.", max_length=100)
    supplier_name = models.CharField(max_length=200)
    supplier_phone = models.CharField(max_length=50, blank=True, default="")
    supplier_gstin = models.CharField("Supplier GSTIN / UIN", max_length=20, blank=True, default="")
    bill_date = models.DateField()
    payment_mode = models.CharField(max_length=10, choices=PURCHASE_PAYMENT_MODE_CHOICES, default="CASH")
    payment_status = models.CharField(
        max_length=10,
        choices=PAYMENT_STATUS_CHOICES,
        default="Paid",
        help_text="Paid = settled with the supplier, Due = nothing paid, Partial = part paid.",
    )
    amount_paid = models.DecimalField(
        "Amount paid",
        max_digits=14,
        decimal_places=2,
        default=Decimal("0"),
        help_text="How much of this bill has already been paid to the supplier.",
    )
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    bill_file = models.FileField(
        "Supplier bill scan / PDF",
        upload_to="purchases/%Y/%m/",
        blank=True,
        null=True,
        help_text="Optional photo or PDF of the supplier's bill.",
    )
    notes = models.TextField(blank=True, default="")
    expense = models.OneToOneField(
        Expense, on_delete=models.SET_NULL, null=True, blank=True, related_name="purchase_bill"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-bill_date", "-id"]

    def __str__(self) -> str:
        return f"Purchase {self.bill_no} — {self.supplier_name}"

    @property
    def payment_mode_display_short(self) -> str:
        return self.get_payment_mode_display()

    @property
    def balance_due(self) -> Decimal:
        """Still to be paid to the supplier: 0 once the bill is fully paid."""
        if self.payment_status == "Paid":
            return Decimal("0.00")
        balance = self.total_amount - (self.amount_paid or Decimal("0"))
        return balance if balance > 0 else Decimal("0.00")


class PurchaseBillItem(models.Model):
    purchase_bill = models.ForeignKey(PurchaseBill, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="purchase_items"
    )
    quantity = models.PositiveIntegerField(default=1)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        name = self.product.name if self.product_id else "—"
        return f"{name} × {self.quantity}"


# --------------------------------------------------------------------------- #
# Quotation — GST quotation with Approve / Deny → Invoice workflow
# --------------------------------------------------------------------------- #
class Quotation(models.Model):
    quote_no = models.CharField(max_length=40, unique=True)
    quote_date = models.DateField()
    status = models.CharField(max_length=10, choices=QUOTATION_STATUS_CHOICES, default="PENDING")
    valid_until = models.DateField(null=True, blank=True)
    denial_reason = models.CharField(max_length=255, blank=True, default="")
    converted_invoice = models.OneToOneField(
        Invoice, on_delete=models.SET_NULL, null=True, blank=True, related_name="source_quotation"
    )

    # Consignee (ship-to) — always required
    customer = models.ForeignKey(
        Customer, on_delete=models.SET_NULL, null=True, blank=True, related_name="quotations"
    )
    consignee_name = models.CharField(max_length=200)
    consignee_address = models.TextField(blank=True, default="")
    consignee_gstin = models.CharField("Consignee GSTIN / UIN", max_length=20, blank=True, default="")
    consignee_state_name = models.CharField(max_length=100, blank=True, default="")
    consignee_state_code = models.CharField(max_length=10, blank=True, default="")

    # Buyer (bill-to) — optional, if other than consignee
    has_buyer = models.BooleanField(default=False)
    buyer_name = models.CharField(max_length=200, blank=True, default="")
    buyer_address = models.TextField(blank=True, default="")
    buyer_gstin = models.CharField("Buyer GSTIN / UIN", max_length=20, blank=True, default="")
    buyer_state_name = models.CharField(max_length=100, blank=True, default="")
    buyer_state_code = models.CharField(max_length=10, blank=True, default="")

    # Metadata grid (top-right block) — mirrors Invoice
    delivery_note = models.CharField(max_length=100, blank=True, default="")
    payment_terms = models.CharField(max_length=200, blank=True, default="")
    supplier_ref = models.CharField("Supplier's Ref.", max_length=100, blank=True, default="")
    other_references = models.CharField("Other Reference(s)", max_length=200, blank=True, default="")
    buyer_order_no = models.CharField("Buyer's Order No.", max_length=100, blank=True, default="")
    order_date = models.DateField(null=True, blank=True)

    # Dispatch / delivery details, terms and note (middle-right block)
    despatch_doc_number = models.CharField(max_length=100, blank=True, default="")
    delivery_note_date = models.DateField(null=True, blank=True)
    despatched_through = models.CharField(max_length=200, blank=True, default="")
    destination = models.CharField(max_length=200, blank=True, default="")
    terms_conditions = models.TextField(blank=True, default="")
    notes = models.TextField("Note", blank=True, default="")

    # Snapshot of the calculated totals
    same_state = models.BooleanField(default=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    igst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    round_off = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    amount_in_words = models.CharField(max_length=400, blank=True, default="")
    tax_in_words = models.CharField(max_length=400, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-quote_date", "-id"]

    def __str__(self) -> str:
        return self.quote_no

    # Aliases so the shared invoice_pdf.html renders a quotation unchanged
    @property
    def invoice_number(self) -> str:
        return self.quote_no

    @property
    def invoice_date(self):
        return self.quote_date

    @property
    def payment_mode(self) -> str:
        return ""  # quotations have no payment mode — the strip shows terms only

    @property
    def igst_display(self) -> Decimal:
        """Same rule as Invoice.igst_display: intra-state shows CGST + SGST."""
        if self.same_state:
            return (self.cgst_amount or Decimal("0")) + (self.sgst_amount or Decimal("0"))
        return self.igst_amount or Decimal("0")

    def get_absolute_url(self) -> str:
        return reverse("quotations")

    @property
    def pdf_url(self) -> str:
        return reverse("quotation_pdf", args=[self.pk])

    @property
    def buyer_state_label(self) -> str:
        if self.buyer_state_name and self.buyer_state_code:
            return f"{self.buyer_state_name} ({self.buyer_state_code})"
        return self.buyer_state_name or self.buyer_state_code

    @property
    def consignee_state_label(self) -> str:
        if self.consignee_state_name and self.consignee_state_code:
            return f"{self.consignee_state_name} ({self.consignee_state_code})"
        return self.consignee_state_name or self.consignee_state_code

    @property
    def status_display(self) -> str:
        return dict(QUOTATION_STATUS_CHOICES).get(self.status, self.status)

    @property
    def is_expired(self) -> bool:
        from django.utils import timezone

        return bool(self.valid_until and self.status == "PENDING" and self.valid_until < timezone.localdate())

    @property
    def whatsapp_number(self) -> str:
        phone = (self.customer.phone if self.customer_id else "") or ""
        digits = "".join(ch for ch in phone if ch.isdigit())
        if len(digits) == 10:
            digits = "91" + digits
        return digits

    def hsn_groups(self):
        """HSN/SAC grouped tax breakdown rows for page 2 of the quotation."""
        from billing.gst import build_hsn_groups

        return build_hsn_groups(
            [
                {
                    "hsn_sac": i.hsn_sac,
                    "gst_rate": i.gst_rate,
                    "taxable": i.line_total,
                    "same_state": self.same_state,
                }
                for i in self.items.all()
            ]
        )


class QuotationItem(models.Model):
    """Mirrors InvoiceItem so the shared GST PDF template renders both."""

    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(
        Product, on_delete=models.SET_NULL, null=True, blank=True, related_name="quotation_items"
    )
    product_name = models.CharField(max_length=400)
    hsn_sac = models.CharField("HSN/SAC", max_length=20, blank=True, default="")
    gst_rate = models.IntegerField("GST %", default=18)
    unit = models.CharField(max_length=20, blank=True, default="Nos")
    quantity = models.DecimalField(max_digits=12, decimal_places=2, default=1)
    unit_price = models.DecimalField("Rate", max_digits=12, decimal_places=2, default=0)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        ordering = ["id"]

    def __str__(self) -> str:
        return f"{self.product_name} × {self.quantity}"

    # Template aliases so invoice_pdf.html can render either document type
    @property
    def description(self) -> str:
        return self.product_name

    @property
    def qty(self) -> Decimal:
        return self.quantity

    @property
    def amount(self) -> Decimal:
        return self.line_total
