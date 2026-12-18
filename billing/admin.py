from django.contrib import admin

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
    Quotation,
    QuotationItem,
)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "hsn_sac", "gst_rate", "unit", "cost_price", "selling_price", "category", "is_active")
    list_filter = ("gst_rate", "category", "is_active")
    search_fields = ("name", "hsn_sac", "category")


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "gstin", "state_name", "state_code")
    search_fields = ("name", "phone", "gstin")


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0
    readonly_fields = ("description", "hsn_sac", "gst_rate", "qty", "unit", "unit_price", "amount")


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "invoice_date", "consignee_name", "total_amount", "payment_mode", "payment_status")
    list_filter = ("payment_status", "payment_mode", "invoice_date")
    search_fields = ("invoice_number", "consignee_name", "buyer_name")
    inlines = [InvoiceItemInline]
    readonly_fields = [f.name for f in Invoice._meta.fields]


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("date", "title", "category", "amount")
    list_filter = ("category", "date")
    search_fields = ("title", "notes")


@admin.register(CompanyProfile)
class CompanyProfileAdmin(admin.ModelAdmin):
    list_display = ("name", "gstin", "phone", "site_url")


class PurchaseBillItemInline(admin.TabularInline):
    model = PurchaseBillItem
    extra = 0


@admin.register(PurchaseBill)
class PurchaseBillAdmin(admin.ModelAdmin):
    list_display = ("bill_no", "supplier_name", "bill_date", "payment_mode", "total_amount")
    list_filter = ("payment_mode", "bill_date")
    search_fields = ("bill_no", "supplier_name", "supplier_gstin")
    inlines = [PurchaseBillItemInline]


class QuotationItemInline(admin.TabularInline):
    model = QuotationItem
    extra = 0
    readonly_fields = ("product", "product_name", "hsn_sac", "gst_rate", "unit", "quantity", "unit_price", "line_total")


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
    list_display = ("quote_no", "quote_date", "consignee_name", "total_amount", "status", "valid_until")
    list_filter = ("status", "quote_date")
    search_fields = ("quote_no", "consignee_name", "buyer_name")
    inlines = [QuotationItemInline]
    readonly_fields = [f.name for f in Quotation._meta.fields]


@admin.register(YearSequence)
class YearSequenceAdmin(admin.ModelAdmin):
    list_display = ("kind", "year", "last_no", "updated_at")
    list_filter = ("kind",)
