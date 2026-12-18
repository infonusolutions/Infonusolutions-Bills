"""Seed the database with demo company, items, customers, invoices and expenses.

    python manage.py seed_demo
"""
import random
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.utils import timezone

from billing.models import CompanyProfile, Customer, Expense, Product, PurchaseBill, Quotation
from billing.service import approve_quotation, create_invoice, create_purchase, create_quotation

PRODUCTS = [
    # (name, HSN/SAC, gst, unit, cost, selling, category)
    ("Website Development (Basic)", "998383", 18, "Service", 15000, 35000, "Web Services"),
    ("Website Development (Business)", "998383", 18, "Service", 30000, 75000, "Web Services"),
    ("GST Billing Software License", "852349", 18, "License", 0, 12000, "Software"),
    ("Annual Support & Maintenance", "998516", 18, "Year", 0, 9000, "Support"),
    ("Domain Name Registration (1 yr)", "998383", 18, "Year", 700, 1499, "Hosting"),
    ("Shared Hosting (1 yr)", "998383", 18, "Year", 2500, 5999, "Hosting"),
    ("SSL Certificate", "998383", 18, "Year", 800, 2499, "Hosting"),
    ("Digital Marketing Package", "998385", 18, "Month", 5000, 15000, "Marketing"),
    ("Logo Design", "998386", 18, "Service", 1500, 6000, "Design"),
    ("Business Card Printing (100 pcs)", "491110", 12, "Box", 250, 900, "Printing"),
    ("Brochure Printing (A4, 4 color)", "491110", 12, "Pack", 400, 1500, "Printing"),
    ("Laptop Charger 65W", "850440", 18, "Nos", 900, 1999, "Hardware"),
    ("Wireless Mouse", "847160", 18, "Nos", 350, 899, "Hardware"),
    ("A4 Copier Paper (500 sheets)", "480255", 12, "Box", 220, 449, "Consumables"),
    ("Toner Cartridge (HP 88A)", "844399", 18, "Nos", 900, 2100, "Consumables"),
]

CUSTOMERS = [
    ("Acme Traders Pvt Ltd", "9876543210", "12AABCA1234A1Z5", "Maharashtra", "27",
     "Shop 12, Andheri East, Mumbai 400069"),
    ("Sunrise Enterprises", "9820011223", "27AACCS9876B1Z2", "Maharashtra", "27",
     "201, Borivali West, Mumbai 400092"),
    ("Bluebell Infosystems", "9845066778", "29AAECB4567C1Z9", "Karnataka", "29",
     "No. 44, Indiranagar, Bengaluru 560038"),
    ("Global Pharma Distributors", "9811022334", "07AAGCG1122D1Z4", "Delhi", "07",
     "B-14, Okhla Industrial Area, New Delhi 110020"),
    ("Kumar & Sons", "9765432109", "", "Maharashtra", "27",
     "Gandhi Chowk, Nashik 422001"),
    ("Shree Logistics", "9890055441", "24AADCS5566E1Z7", "Gujarat", "24",
     "Survey 45, SG Highway, Ahmedabad 380015"),
    ("TechNova Solutions", "9830077889", "19AABCT7788F1Z3", "West Bengal", "19",
     "Salt Lake Sector V, Kolkata 700091"),
    ("Patel General Store", "9702033445", "", "Maharashtra", "27",
     "Station Road, Thane 400601"),
]

TERMS = (
    "1. Goods once sold will not be taken back or exchanged.\n"
    "2. Interest @18% p.a. is charged on all overdue bills.\n"
    "3. Subject to Mumbai jurisdiction."
)

DECLARATION = (
    "We declare that this invoice shows the actual price of the goods and services "
    "described and that all particulars are true and correct."
)


class Command(BaseCommand):
    help = "Seed demo data (company profile, items, customers, invoices, expenses)."

    def add_arguments(self, parser):
        parser.add_argument("--invoices", type=int, default=35, help="Number of demo invoices")
        parser.add_argument("--clear", action="store_true", help="Delete existing billing data first")

    def handle(self, *args, **options):
        if options["clear"]:
            from billing.models import YearSequence, Invoice

            Invoice.objects.all().delete()
            Quotation.objects.all().delete()
            PurchaseBill.objects.all().delete()
            Expense.objects.all().delete()
            Product.objects.all().delete()
            Customer.objects.all().delete()
            YearSequence.objects.all().delete()
            self.stdout.write(
                self.style.WARNING("Cleared products, customers, invoices, quotations, purchases, expenses and sequences.")
            )

        random.seed(42)
        today = timezone.localdate()

        # ---------------- Company profile ---------------- #
        company = CompanyProfile.load()
        company.name = "Infonusolutions"
        company.address = "101, Sunrise Plaza, MG Road, Mumbai 400001, Maharashtra, India"
        company.phone = "+91 98765 43210"
        company.gstin = "27AABCI1234K1ZP"
        company.state_name = "Maharashtra"
        company.state_code = "27"
        company.email = "billing@infonusolutions.com"
        company.website = "https://www.infonusolutions.com"
        company.pan = "AABCI1234K"
        company.bank_name = "HDFC Bank"
        company.account_number = "50200012345678"
        company.branch_ifsc = "Mumbai Fort / HDFC0000123"
        company.terms_conditions = TERMS
        company.declaration = DECLARATION
        company.footer = "This is a Computer Generated Invoice"
        company.site_url = "http://localhost:8080"
        company.default_payment_terms = "Immediate"
        company.save()
        self.stdout.write(self.style.SUCCESS("Company profile saved."))

        # ---------------- Products ---------------- #
        products = []
        for name, hsn_sac, gst, unit, cost, price, category in PRODUCTS:
            product, created = Product.objects.get_or_create(
                name=name,
                defaults={
                    "hsn_sac": hsn_sac,
                    "gst_rate": gst,
                    "unit": unit,
                    "cost_price": Decimal(cost),
                    "selling_price": Decimal(price),
                    "category": category,
                    "stock": Decimal("100"),
                    "is_active": True,
                },
            )
            products.append(product)
        self.stdout.write(self.style.SUCCESS(f"{len(products)} items ready."))

        # ---------------- Customers ---------------- #
        customers = []
        for name, phone, gstin, state, code, address in CUSTOMERS:
            customer, created = Customer.objects.get_or_create(
                name=name,
                defaults={
                    "phone": phone,
                    "gstin": gstin,
                    "state_name": state,
                    "state_code": code,
                    "address": address,
                },
            )
            customers.append(customer)
        self.stdout.write(self.style.SUCCESS(f"{len(customers)} customers ready."))

        # ---------------- Invoices ---------------- #
        modes = ["Cash", "UPI", "Card", "Bank Transfer", "Cheque", "Credit"]
        count = options["invoices"]
        created_count = 0

        for i in range(count):
            age = random.randint(0, 75)
            invoice_date = today - timedelta(days=age)
            customer = random.choice(customers)

            line_count = random.randint(1, 4)
            chosen = random.sample(products, line_count)
            items = []
            for product in chosen:
                qty = random.choice([1, 1, 2, 3, 5]) if product.unit != "Service" else 1
                items.append(
                    {
                        "product_id": product.id,
                        "description": product.name,
                        "hsn_sac": product.hsn_sac,
                        "gst_rate": product.gst_rate,
                        "qty": qty,
                        "unit": product.unit,
                        "rate": product.selling_price,
                        "cost": product.cost_price,
                    }
                )

            mode = random.choice(modes)
            roll = random.random()
            if mode == "Credit":
                status = "Due"
            elif roll < 0.12:
                status = "Due"
            elif roll < 0.24:
                status = "Partial"
            else:
                status = "Paid"
            # Due / Partial bills need a due date (enforced by create_invoice)
            due_date = (invoice_date + timedelta(days=15)).isoformat()

            payload = {
                "invoice_date": invoice_date.isoformat(),
                "customer_id": customer.id,
                "consignee": {
                    "name": customer.name,
                    "address": customer.address,
                    "gstin": customer.gstin,
                    "state_name": customer.state_name,
                    "state_code": customer.state_code,
                },
                "has_buyer": False,
                "buyer": {},
                "meta": {
                    "delivery_note": random.choice(["", "", "DN-" + str(1000 + i)]),
                    "payment_terms": company.default_payment_terms,
                    "supplier_ref": "",
                    "other_references": "",
                    "buyer_order_no": random.choice(["", "PO-" + str(500 + i)]),
                    "order_date": (invoice_date - timedelta(days=random.randint(0, 5))).isoformat(),
                },
                "dispatch": {
                    "despatch_doc_number": random.choice(["", "LR-" + str(200 + i)]),
                    "delivery_note_date": invoice_date.isoformat(),
                    "despatched_through": random.choice(["", "Blue Dart", "Self pickup", "VRL Logistics"]),
                    "destination": customer.address.split(",")[-1].strip()[:40],
                    "terms_conditions": TERMS,
                    "notes": random.choice(["", "", "Thank you for your business!"]),
                },
                "payment_mode": mode,
                "payment_status": "Due" if status in ("Due", "Partial") else status,
                "due_date": due_date if status != "Paid" else None,
                "items": items,
            }

            try:
                invoice = create_invoice(payload)
                if status == "Partial":
                    # create_invoice only validates the amount against the real
                    # total, so settle ~40% of it after the invoice exists
                    invoice.amount_paid = (invoice.total_amount * Decimal("0.4")).quantize(Decimal("0.01"))
                    invoice.payment_status = "Partial"
                    invoice.save(update_fields=["amount_paid", "payment_status", "updated_at"])
                created_count += 1
            except Exception as exc:  # pragma: no cover
                self.stdout.write(self.style.ERROR(f"Invoice skipped: {exc}"))

        # ---------------- Expenses ---------------- #
        expense_seed = [
            ("Office rent", "Rent", 25000, 12),
            ("Internet & telephone", "Utilities", 3500, 10),
            ("Electricity bill", "Utilities", 4200, 8),
            ("Google Ads", "Marketing", 8000, 6),
            ("Part-time staff salary", "Salary", 18000, 14),
            ("Courier & postage", "Transport", 1200, 9),
            ("Stationery & supplies", "Supplies", 1800, 20),
            ("Laptop repair", "Maintenance", 4500, 30),
        ]
        expense_count = 0
        for title, category, amount, days_ago in expense_seed:
            for back in (0, 30, 60):
                Expense.objects.create(
                    title=title,
                    category=category,
                    amount=Decimal(amount),
                    date=today - timedelta(days=days_ago + back),
                    notes="",
                )
                expense_count += 1

        # ---------------- Purchases (stock-in → auto Expense) ---------------- #
        purchase_seed = [
            ("SUP/24-25/1187", "Sharma Distributors", "27AABCS1111M1Z9", 12,
             [("A4 Copier Paper (500 sheets)", 20, 215), ("Toner Cartridge (HP 88A)", 6, 880)], "UPI"),
            ("SUP/24-25/1188", "Gupta Hardware Store", "27AACCG2222N1Z2", 5,
             [("Laptop Charger 65W", 4, 870), ("Wireless Mouse", 10, 330)], "CASH"),
            ("SUP/24-25/1190", "Nova Print Supplies", "27AADCN3333P1Z6", 25,
             [("Business Card Printing (100 pcs)", 15, 240), ("Brochure Printing (A4, 4 color)", 8, 385)], "CREDIT"),
        ]
        purchases_made = 0
        for bill_no, supplier, gstin, days_ago, lines, pay_mode in purchase_seed:
            if PurchaseBill.objects.filter(bill_no=bill_no).exists():
                continue
            try:
                create_purchase(
                    {
                        "bill_no": bill_no,
                        "supplier_name": supplier,
                        "supplier_gstin": gstin,
                        "supplier_phone": "98" + str(random.randint(10000000, 99999999)),
                        "bill_date": (today - timedelta(days=days_ago)).isoformat(),
                        "payment_mode": pay_mode,
                        "notes": "Demo supplier bill",
                        "items": [
                            {
                                "product_id": Product.objects.get(name=name).id,
                                "quantity": qty,
                                "unit_cost": cost,
                            }
                            for name, qty, cost in lines
                        ],
                    }
                )
                purchases_made += 1
            except Exception as exc:  # pragma: no cover
                self.stdout.write(self.style.ERROR(f"Purchase skipped: {exc}"))
        self.stdout.write(self.style.SUCCESS(f"{purchases_made} purchase bills seeded."))

        # ---------------- Quotations (Pending / Approved / Denied) ---------------- #
        quote_specs = [
            ("PENDING", customers[0], 10, "Valid for 15 days — awaiting approval"),
            ("APPROVED", customers[2], 6, ""),
            ("DENIED", customers[5], 18, "Price higher than competitor"),
        ]
        quotes_made = 0
        for status, customer, days_ago, reason in quote_specs:
            quote_date = today - timedelta(days=days_ago)
            if Quotation.objects.filter(customer=customer, quote_date=quote_date).exists():
                continue
            try:
                product = random.choice(products)
                quotation = create_quotation(
                    {
                        "quote_date": quote_date.isoformat(),
                        "valid_until": (quote_date + timedelta(days=15)).isoformat(),
                        "customer_id": customer.id,
                        "consignee": {
                            "name": customer.name,
                            "address": customer.address,
                            "gstin": customer.gstin,
                            "state_name": customer.state_name,
                            "state_code": customer.state_code,
                        },
                        "has_buyer": False,
                        "buyer": {},
                        "meta": {"payment_terms": company.default_payment_terms},
                        "dispatch": {"terms_conditions": TERMS},
                        "items": [
                            {
                                "product_id": product.id,
                                "description": product.name,
                                "hsn_sac": product.hsn_sac,
                                "gst_rate": product.gst_rate,
                                "qty": 3,
                                "unit": product.unit,
                                "rate": product.selling_price,
                                "cost": product.cost_price,
                            }
                        ],
                    }
                )
                if status == "APPROVED":
                    approve_quotation(quotation)
                elif status == "DENIED":
                    from billing.service import deny_quotation

                    deny_quotation(quotation, reason)
                quotes_made += 1
            except Exception as exc:  # pragma: no cover
                self.stdout.write(self.style.ERROR(f"Quotation skipped: {exc}"))
        self.stdout.write(self.style.SUCCESS(f"{quotes_made} quotations seeded."))

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {created_count} invoices and {expense_count} expenses."
            )
        )
        self.stdout.write(self.style.SUCCESS("Demo data ready — run: python manage.py runserver"))
