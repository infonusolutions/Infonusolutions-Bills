"""URL routing for the Infonusolutions Billing & GST POS."""
from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    # Login gate (billing/middleware.py redirects every request here)
    path(
        "login/",
        auth_views.LoginView.as_view(template_name="login.html"),
        name="login",
    ),
    path("logout/", views.logout_view, name="logout"),

    # Pages
    path("", views.dashboard, name="dashboard"),
    path("billing/", views.pos, name="pos"),
    path("invoices/", views.invoices, name="invoices"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("invoices/<int:pk>/pdf/", views.invoice_pdf, name="invoice_pdf"),
    path("invoices/<int:pk>/view/", views.invoice_view, name="invoice_view"),
    path("invoices/<int:pk>/whatsapp/", views.invoice_whatsapp, name="invoice_whatsapp"),
    path("invoices/<int:pk>/send/", views.invoice_send, name="invoice_send"),
    path("invoices/<int:pk>/delete/", views.invoice_delete, name="invoice_delete"),
    path("invoices/<int:pk>/edit/", views.invoice_edit, name="invoice_edit"),
    path("invoices/<int:pk>/payment/", views.invoice_payment, name="invoice_payment"),
    # Purchases (supplier stock-in → auto Expense)
    path("purchases/", views.purchases, name="purchases"),
    path("purchases/new/", views.purchase_new, name="purchase_new"),
    path("purchases/<int:pk>/edit/", views.purchase_edit, name="purchase_edit"),
    path("purchases/<int:pk>/payment/", views.purchase_payment, name="purchase_payment"),
    path("purchases/<int:pk>/delete/", views.purchase_delete, name="purchase_delete"),
    # Quotations (Approve → Invoice / Deny)
    path("quotations/", views.quotations, name="quotations"),
    path("quotations/new/", views.quotation_new, name="quotation_new"),
    path("quotations/<int:pk>/edit/", views.quotation_edit, name="quotation_edit"),
    path("quotations/<int:pk>/approve/", views.quotation_approve, name="quotation_approve"),
    path("quotations/<int:pk>/deny/", views.quotation_deny, name="quotation_deny"),
    path("quotations/<int:pk>/delete/", views.quotation_delete, name="quotation_delete"),
    path("quotations/<int:pk>/pdf/", views.quotation_pdf, name="quotation_pdf"),
    path("quotations/<int:pk>/send/", views.quotation_send, name="quotation_send"),
    path("quotations/<int:pk>/view/", views.quotation_view, name="quotation_view"),
    path("customers/", views.customers, name="customers"),
    path("customers/<int:pk>/edit/", views.customer_edit, name="customer_edit"),
    path("customers/<int:pk>/delete/", views.customer_delete, name="customer_delete"),
    path("items/", views.items, name="items"),
    path("items/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("items/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("reports/", views.reports, name="reports"),
    path("reports/bills/", views.bills_delivery, name="bills_delivery"),
    path("settings/", views.settings_view, name="settings"),

    # JSON APIs (POS)
    path("api/products/", views.api_products, name="api_products"),
    path("api/quote/", views.api_quote, name="api_quote"),
    path("api/invoice/", views.api_create_invoice, name="api_create_invoice"),
]
