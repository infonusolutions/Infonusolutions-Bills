# Infonusolutions — Django PWA Billing & GST POS

A complete, responsive **Progressive Web App** for billing and GST invoicing. One Django
codebase runs on **Web, Desktop (Windows/macOS) and Mobile (Android/iOS)** and installs to
the home screen via `manifest.json` + `service-worker.js`.

---

## 1. Quick start

```bash
cd "D:\Infonusolutions Bills"

pip install -r requirements.txt      # Django, num2words, Pillow, weasyprint, whitenoise
python make_icons.py                 # (re)generate the PWA icons
npx tailwindcss@3.4.17 -c tailwind.config.js -i static/src/input.css -o static/css/app.css --minify

python manage.py migrate             # creates db.sqlite3
python manage.py seed_demo           # optional: demo company, 15 items, 8 customers, ~35 invoices
python manage.py runserver 8080      # http://127.0.0.1:8080
```

| Purpose | URL |
| :--- | :--- |
| **Sign in (app login)** | `/login/` — **Kamesh / Javas1503** (everything is gated behind it) |
| Dashboard | `/` |
| Billing (POS) | `/billing/` |
| Invoices | `/invoices/` |
| Quotations | `/quotations/` |
| Purchases (stock in) | `/purchases/` |
| Customers | `/customers/` |
| Items | `/items/` |
| Financial Reports | `/reports/` |
| Company Settings | `/settings/` |
| Django admin (panel) | `/admin/` — login **infonu / infonu1503** |
| PWA manifest / worker | `/manifest.json` · `/sw.js` |

> **Admin panel** — open `/admin/` (or the *Admin* link in the top nav) and sign in with
> `infonu` / `infonu1503`. It is a full Django superuser: manage products, customers,
> invoices, expenses and company settings, and change the password from there.

---

## 2. Feature highlights

- **Company logo everywhere** — *Company Settings → logo* stores it in `media/logos/`;
  it is used in the top nav header, on the GST invoice PDF, on the settings page and it
  automatically becomes the PWA / favicon icon (`python make_icons.py` picks it up).
- **Separate bill lists** — the Invoices page has **All bills · Paid · Due ·
  Partially Paid** tabs with live counts, plus the status filter in the search bar.
  Payment status is `Paid | Due | Partial` (the POS offers all three).
- **Due dates & part payments** — a **Due** bill must carry a *due date*; a
  **Partially Paid** bill must carry a *due date* **and** an *amount paid*, so the
  **balance due** is always known. Every list shows the balance + due date (red **overdue**
  marker once the date passes), and the invoice page has a **Record payment** box:
  pay the balance → the bill automatically moves to **Paid**; pay part of it → it stays
  **Partially Paid** with the remaining balance. Over-payments are rejected.
- **Bill delivery** — *Reports → Bill Delivery* downloads any period/status selection as
  a **ZIP of GST PDFs**, or **e-mails the PDFs as attachments** to the company inbox
  (pre-filled with the e-mail from Company Settings, sender = *Default from e-mail*).
- **Category dropdown** — *Add Item* and *Edit Item* use a `<select>` of existing
  categories with a **“➕ New category…”** option that reveals a free-text box.
- **`INF-26/27-0001` / `QTN-26/27-0001` document numbers** — every invoice and quotation
  number is allocated atomically with a **financial-year** (1 Apr – 31 Mar) serial
  (`INF-26/27-0040`, `QTN-26/27-0005`, serial 0001–9999 restarting each 1 April);
  see §4a.
- **Purchases (stock in)** — supplier bills at `/purchases/` raise stock, update cost
  price and post an automatic *Stock Purchase* expense; **All · Paid · Due · Partially
  Paid** filter chips, a **Pay** action per unpaid bill and a dealer/supplier payments
  ledger; see §4b.
- **Quotations** — `/quotations/` with **Approve → GST invoice** (Due / Credit, +15 days)
  or **Deny with a reason**; a **PENDING / DENIED quote can be edited** (parties, dates,
  terms, full line grid) until it is invoiced; see §4c.
- **Customer payment totals** — the Customers list has a **Payments** column per customer:
  Paid (settled invoices) plus **Due** and **Partial** balances with counts, so you can see
  at a glance who still owes money.
- **In-app PDF viewer** — PDF.js modal on every page plus a standalone
  `/invoices/<id>/view/` page with zoom / fit / print / download / WhatsApp; see §4d.
- **KreatiV branding** — a sticky *Powered by KreatiV* app footer on every page and
  `… | KreatiV` in the PDF footer; see §4e.

---

## 3. Tech stack

| Layer | Choice |
| :--- | :--- |
| Backend | Django (SQLite in development, PostgreSQL-ready settings) |
| Frontend | HTML5 + **Tailwind CSS** (local build, no CDN) + vanilla JS (no page reloads in the POS) |
| PWA | `static/manifest.json` + `static/sw.js` (cache-first app shell, network-first navigations) |
| PDF | **WeasyPrint** (primary) with an automatic **headless Chrome/Edge** fallback |
| PDF viewer | **PDF.js v4.10.38**, vendored locally in `static/vendor/pdfjs/` (no CDN) |
| Numbers → words | `num2words` (`en_IN`) for *Amount Chargeable (in words)* and *Tax Amount (in words)* |
| WhatsApp | share sheet with the **PDF attached** (`navigator.share({files, text})`); `wa.me/<phone>?text=<summary>` text-only fallback |
| Charts | Chart.js (vendored locally in `static/vendor/`) + `TruncWeek/TruncMonth/TruncYear` |

### PDF engines
`billing/pdf.py` tries WeasyPrint first. WeasyPrint needs the GTK/Pango runtime, which is
**not** installed on this machine, so the app automatically falls back to
`chrome --headless --print-to-pdf`. Both engines render the very same
`templates/invoice_pdf.html`, so the layout is identical. The dashboard shows which engine
is active. To use WeasyPrint, install
[the GTK runtime](https://doc.courtbouillon.org/weasyprint/stable/first_steps.html) and
restart the server — no code changes needed.

---

## 4. Mandatory GST Tax Invoice layout

`templates/invoice_pdf.html` follows `Generic_GST_Invoice_Keyword_Template.pdf`
**exactly** — same sections, placement, labels, columns and order:

**Page 1** — `TAX INVOICE` · company block (logo, name, address, phone, GSTIN, state, e-mail,
website) · metadata grid (`Invoice No.`, `Dated`, `Delivery Note`, `Mode / Terms of Payment`,
`Supplier's Ref.`, `Other Reference(s)`, `Buyer's Order No.`, `Order Date`) · `Consignee` +
`Buyer (if other than consignee)` · `Dispatch / Delivery Details` + `Terms & Conditions` +
`Note` · line-items table `Sl. No. | Description of Goods / Services | HSN/SAC | GST | Qty |
Rate | Per | Amount` · totals block (`Taxable Amount / Subtotal`, `Output CGST %`,
`Output SGST %`, `Output IGST % (if applicable)`, `Round Off (+/-)`, `GRAND TOTAL`) ·
`Amount Chargeable (in words)` + `E. & O.E.` · `Payment Details` strip (payment mode, status —
`Paid` / `Due` / `Partially Paid` — amount paid, balance due or `Nil`, due date with `(overdue)`
marker; added content below the mandated sections, page count stays at 2)

**Page 2** — HSN/SAC tax breakdown with grouped headers `HSN/SAC | Taxable Value |
Central Tax (Rate, Amount) | State Tax (Rate, Amount) | Tax Total` + `Total` row ·
`Tax Amount (in words)` · `Company PAN` · `Declaration` + `Customer Seal and Signature` ·
`Company's Bank Details` (Bank Name, A/c No., Branch & IFSC Code) + `For <Company>` +
`Authorised Signatory` · footer

Notes:
- Intra-state supply (consignee/buyer state = company state) → **CGST + SGST**.
  Inter-state supply → **IGST**, reported in the *Central Tax* columns of the page-2 table so
  the mandated column set stays unchanged (`Tax Total = Central + State` remains correct).
- **Output IGST row** always carries the full tax: on an intra-state bill the GST rate is split
  into two equal halves (CGST + SGST) and those halves are re-combined for this row — so
  `Output IGST = Output CGST + Output SGST` (labelled with the un-split rate, e.g. `12%`), while
  the `GRAND TOTAL` keeps using the stored `total_amount` (no double counting). Inter-state bills
  are unchanged: IGST = full GST, CGST/SGST = 0. Shown on the POS totals, quotation form,
  invoice detail page and the PDF (`Invoice.igst_display`); stored `igst_amount` is untouched.
- `Mode / Terms of Payment` prints `<payment mode> · <terms>` (e.g. `Bank Transfer · Immediate`).
- Empty fields print as `—`; the items table is padded to at least 4 rows like a printed bill.
- GST is charged **on top of** the taxable value: `Amount = Qty × Rate`, then tax rows.

---

## 4a. Document numbering — `INF-26/27-0001` / `QTN-26/27-0001`

- `billing/service.py` → `allocate_invoice_number()` / `allocate_quotation_number()`
  allocate **`INF-` + `YY/YY` + `-NNNN`** (e.g. `INF-26/27-0040`) and
  **`QTN-` + `YY/YY` + `-NNNN`** (e.g. `QTN-26/27-0005`) — the `YY/YY` label is the
  **financial year** (1 April – 31 March), so December 2026 bills read `26/27` and
  April 2027 bills read `27/28`.
- The 4-digit serial `0001–9999` is **per financial year, per document kind**, and
  restarts fresh from `0001` every **1 April** — 1 January does *not* reset it
  (keyed off `_fy_start(document date)`).
- Concurrency-safe: a `YearSequence` row (`kind + year`, unique) is locked with
  `select_for_update()` inside `transaction.atomic()`; an `IntegrityError` on first
  creation is retried, so two simultaneous bills can never share a number. The serial
  only ever grows, so deleting a document never re-issues its number.
- The exact string is used for `Invoice.invoice_number`, the `Invoice No.` field in the
  PDF, WhatsApp messages, e-mail bodies and the PDF filename — `/` is stripped for the
  file name (`INF-2627-0040.pdf`).
- Applies to POS bills **and** invoices converted from quotations. **Purchases keep the
  supplier's own bill number** (e.g. `SUP/24-25/1187`) — it is typed in, never allocated.
- **Existing documents are not renumbered**: the 39 invoices and 4 quotations already in
  the database keep their old `INF-DDMMYYNNNN` numbers (migration `0006` re-keyed them
  once, before this scheme); only documents created after the change get the FY format.
  The yearly counter continues from the stored `year=2026` row, so the next number is
  `INF-26/27-0040`.
- *Company Settings* shows the scheme (`Numbering: INF-26/27-0001 · QTN-26/27-0001`)
  with a live preview of the next number. The old prefix/digits/next fields were dropped
  in `0005`.

## 4b. Purchases (stock-in bills) → Expenses

- `/purchases/` lists supplier bills; `/purchases/new/` and `/purchases/<id>/edit/` use a
  line grid (product, qty, unit cost, line total) plus **Payment Mode · Payment Status ·
  Amount Paid** fields (status follows the mode — Credit → Due, else Paid — until you
  pick it yourself).
- `billing/service.py` → `create_purchase` / `update_purchase` / `delete_purchase`, all
  atomic:
  - **Save** → `Product.stock += qty`, `Product.cost_price = unit_cost`, and an automatic
    `Expense` (`title`: `Purchase Bill #<bill_no> - <supplier>`, `category`:
    `Stock Purchase`, `amount`: total, `date`: bill date) that flows into the dashboard
    KPIs, the Reports expense trend and the P&L.
  - **Edit** → reverses the old lines, applies the new ones, re-syncs the expense.
  - **Delete** → reverses stock and deletes the linked expense.
- Stock shifts always re-read the row with `select_for_update()` so a stale in-memory
  `Product` can never clobber a reversal.
- **Paid / Due / Partial view filters** — chips above the list (`?status=Paid|Due|Partial`)
  with per-status counts, the outstanding total in the summary line, and a **Pay** action
  per unpaid bill (`POST /purchases/<id>/payment/`, amount modal): partial payments move
  Due → Partial, paying the balance moves the bill to **Paid** (`payment_status` +
  `amount_paid` fields, migration `0007`; existing bills were backfilled — Credit → Due,
  everything else → Paid).
- **Dealer / Supplier payments ledger** — a collapsible panel above the list totals each
  supplier's billed / paid / outstanding amounts and their bill status split
  (paid · partial · due), sorted by what you still owe.

## 4c. Quotations → invoices

- `/quotations/` has **All · Pending · Approved · Denied** tabs with a *Pending value*
  total; `/quotations/new/` is a POS-style click-to-add grid (same GST maths as the POS,
  mirrored in `static/js/quotation_form.js`).
- `Quotation` mirrors the full GST/party structure of an invoice (consignee, buyer,
  metadata grid, dispatch block, terms) and carries `valid_until`, `status`
  (`PENDING | APPROVED | DENIED`) and an optional `denial_reason`.
- **Approve** (`POST /quotations/<id>/approve/`, confirm dialog, idempotent): allocates a
  fresh `INF-26/27-NNNN` invoice, deducts stock, links it via a `OneToOneField`, and opens
  the bill as **Due · Credit · due + 15 days**. Approving twice does not double-charge.
- **Edit** (`GET/POST /quotations/<id>/edit/`): every field — parties, dates, metadata,
  dispatch block, terms and the full line grid — can be changed while the quote is
  `PENDING` or `DENIED` (same form as *New Quotation*, prefilled, cart seeded from the
  stored items). Once approved **and** converted to an invoice the quote is locked: the
  invoice it produced is the live document, and the edit route redirects with an error.
  The quote number never changes.
- **Deny** (`POST /quotations/<id>/deny/`): stores `DENIED` + optional reason — no
  invoice, no stock movement, no revenue impact.
- **PDF**: `GET /quotations/<id>/pdf/` renders the *same* `invoice_pdf.html` layout with
  the heading `QUOTATION`, the label `Quotation No.` and a *Quotation Details* strip
  (quote date, valid until, status) instead of the *Payment Details* strip. The invoice
  output itself is unchanged (still exactly 2 GST pages).
- Actions available: View PDF · Approve · Deny (with reason modal) · Delete · Send on
  WhatsApp (`/quotations/<id>/send/`).

## 4d. In-app PDF viewer (PDF.js)

- `static/js/pdf_viewer.js` + `templates/partials/pdf_viewer_modal.html` open any
  invoice/quotation PDF in a responsive modal; `/invoices/<id>/view/` renders the same
  viewer standalone (Close returns to the invoice).
- PDF.js **v4.10.38** is vendored locally in `static/vendor/pdfjs/` (no CDN). Pages are
  drawn to `<canvas>` (multi-page, device-pixel-ratio aware, mobile + desktop).
- Sticky Slate Navy `#33425B` toolbar: **Zoom In / Out / Fit width · Page X of Y ·
  Print · Download PDF** (`#F33535`) **· WhatsApp · Close**. Re-renders are serialised
  so rapid zoom/scroll can never collide on one canvas.
- Entry points: the POS post-bill screen (*View PDF*), the Invoices list/detail and the
  Quotations list — any element with `data-pdf-url` works via delegated click.

## 4e. KreatiV branding

- `templates/base.html` renders a sticky-bottom app footer on every page:
  `© KreatiV · Billing & GST POS` — **Powered by KreatiV** chip (`#29252C` /
  `#33425B`, linking to `https://kreativ2214.pythonanywhere.com/`) — the company
  website shown bare as `infonusolutions.com` (scheme/`www.` stripped) and linking
  to the full URL.
- The GST PDF footer appends ` | KreatiV` after the existing footer text — flag-guarded
  extra content only, so the mandated 2-page structure/labels/columns are untouched.

### PDF endpoints

All PDF routes accept `?mode=inline` (default — `Content-Disposition: inline;
filename="<no>.pdf"`, which the viewer relies on) or `?mode=download`. The legacy
`?download=1` query still works.

---

## 5. GST & money engine

| File | Responsibility |
| :--- | :--- |
| `billing/gst.py` | `line_amount`, `tax_for` (CGST/SGST split or IGST), `compute_totals` (subtotal → tax → round-off), `build_hsn_groups` (HSN/SAC + rate grouping), `rate_label` |
| `billing/words.py` | `amount_in_words`, `tax_in_words` via `num2words(en_IN)` |
| `billing/service.py` | invoice creation: validation, atomic `INF-26/27-0001` number allocation, line snapshots, totals, stock sync, WhatsApp message; also quotations (`create/update/approve/deny_quotation`) and purchases (`create/update/delete_purchase` + payment status) |
| `static/js/pos.js` | mirrors `compute_totals` client-side so the screen matches the PDF to the paisa, with an offline number-to-words implementation |

Rounding is `Decimal` + `ROUND_HALF_UP` to 2 decimals; the grand total is rounded to the
nearest rupee and the difference is printed as `Round Off (+/-)`.

---

## 6. JSON APIs (used by the POS)

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/api/products/?q=` | searchable catalogue |
| `POST` | `/api/quote/` | `{items, same_state}` → subtotal, CGST/SGST/IGST, round-off, amount in words, HSN groups |
| `POST` | `/api/invoice/` | creates the invoice and returns `invoice_number`, totals, `pdf_url`, `download_url`, `whatsapp_url` |

Example invoice payload:

```json
{
  "invoice_date": "2026-12-15",
  "customer_id": 1,
  "consignee": {"name": "Acme Traders", "address": "...", "gstin": "...",
                "state_name": "Maharashtra", "state_code": "27"},
  "has_buyer": false,
  "buyer": {},
  "meta": {"delivery_note": "", "payment_terms": "Immediate", "supplier_ref": "",
           "other_references": "", "buyer_order_no": "", "order_date": null},
  "dispatch": {"despatch_doc_number": "", "delivery_note_date": null,
               "despatched_through": "", "destination": "",
               "terms_conditions": "", "notes": ""},
  "payment_mode": "UPI",
  "payment_status": "Paid",        // Paid | Due | Partial
  "due_date": null,                // required when status is Due or Partial
  "amount_paid": 0,                // rupees paid so far; Partial needs > 0 and < total
  "items": [{"product_id": 3, "description": "...", "hsn_sac": "998383",
             "gst_rate": 18, "qty": 1, "unit": "Service",
             "rate": 12000, "cost": 5000}]
}
```

Validation (all return `400` with a clear `error`): Due/Partial without `due_date`,
Partial without `amount_paid`, Partial with `amount_paid ≥ grand total`.
Paying an existing bill is a form post: `POST /invoices/<id>/payment/ {amount}`.

---

## 7. Data model

`CompanyProfile` (singleton settings row) · `Product` (`hsn_sac`, `gst_rate`, `unit`,
`cost_price`, `selling_price`, `category`, `stock`) · `Customer` (phone, address, GSTIN,
state name & code, total spend) · `Invoice` (consignee + optional buyer, metadata grid,
dispatch block, payment (`payment_mode`, `payment_status`, **`due_date`**,
**`amount_paid`** → derived **`balance_due`** and **`is_overdue`**), snapshotted totals,
amount/tax in words) · `InvoiceItem`
(**snapshots** `hsn_sac`, `gst_rate`, `qty`, `unit`, `unit_price`, `unit_cost`, `amount` so
history survives product edits) · `Expense` (for true net profit/loss).

Add-ons (migrations `0005` + `0006`):

- `YearSequence` — `kind` (`invoice | quotation`) + `year` (unique) + `last_no`; powers
  the atomic `INF-26/27-0001` / `QTN-26/27-0001` allocators (replaced the per-day
  `DailySequence` counter in migration `0006`, which also re-keyed existing documents).
- `PurchaseBill` + `PurchaseBillItem` — supplier stock-in bills; `expense` FK links the
  auto-created `Expense`; migration `0007` adds `payment_status` (`Paid | Due | Partial`)
  + `amount_paid` → derived `balance_due` (supplier payments, see §4b).
- `Quotation` + `QuotationItem` — GST quotations with `status`, `valid_until`,
  `denial_reason` and `converted_invoice` (`OneToOneField → Invoice`); `QuotationItem`
  exposes `description` / `qty` / `amount` aliases so the shared PDF template renders
  both document kinds.

Profit = `subtotal − Σ(unit_cost × qty)`; net profit also subtracts `Expense` rows.

---

## 8. WhatsApp sharing

**Share sheet with the PDF attached (preferred).** Every *Send on WhatsApp* button /
viewer-toolbar link carries `data-share-pdf` (+ `data-share-name`/`data-share-text`).
On click, `static/js/app.js` fetches the document PDF, wraps it in a `File` and calls
the **Web Share API** (`navigator.share({files, text})`) — the phone's share sheet opens
with the GST PDF and the pre-filled message; pick WhatsApp and send. The message carries
the invoice number, date, customer, grand total and payment mode only — **no link**:
the PDF travels as an attachment, so the customer never needs to log in.

**Automatic fallback.** Where file sharing is unavailable (desktop browsers, insecure
origins, `canShare({files})` false) or the share fails, the click falls through to the
classic `https://wa.me/91XXXXXXXXXX?text=...` message with the same details (text only —
no PDF). Cancelling the share sheet does nothing (no fallback window).

Wired up on: the POS success panel, the invoice detail page, the invoices list (row
link + PDF-viewer toolbar), the quotations list viewer and the standalone viewer page.

> **Note:** the Web Share API needs a **secure context** (HTTPS or `localhost`), so on
> PythonAnywhere the share sheet works out of the box; over plain-HTTP LAN testing the
> app silently uses the `wa.me` fallback.

---

## 9. PWA

- `static/manifest.json` — name, colours (`#33425B` / `#D8E9F0`), `standalone` display,
  192/512/maskable icons and shortcuts (New Bill, Invoices, Reports).
- `static/sw.js` — served from `/` with `Service-Worker-Allowed: /`; precaches the app shell,
  **stale-while-revalidate** for static assets (cached copy paints instantly, the network
  copy replaces it in the background so JS/CSS edits show up on the next reload), network-first
  for navigations, and **never** caches `/api/*` or `*/pdf/`.
- Icons are generated by `python make_icons.py` (Pillow).

---

## 10. Colour palette

| Role | Hex |
| :--- | :--- |
| Primary accent / CTA | `#F33535` (dark `#D42222`) |
| Background / surface | `#D8E9F0` |
| Primary structure | `#33425B` (dark `#253145`) |
| Dark text / contrast | `#29252C` |
| Card / print base | `#FFFFFF` |

Available as CSS variables (`--infonu-*`) and as Tailwind `brand.*` colours
(`bg-brand-slate`, `text-brand-red`, `bg-brand-ice`, …).

---

## 11. Production notes

Configuration comes from the environment, with an optional `.env` file next to
`manage.py` that `infonusolutions/settings.py` loads automatically (template:
`.env.example`). Real environment variables always win over the file, so the
same `.env` serves `manage.py runserver` and the PythonAnywhere worker.

| Variable | Default (dev) | Production |
|---|---|---|
| `DJANGO_DEBUG` | `1` | `0` |
| `DJANGO_SECRET_KEY` | dev key | random 50+ char key |
| `DJANGO_ALLOWED_HOSTS` | `*` | blank → `localhost,127.0.0.1,.pythonanywhere.com,infonusolutions.com,www.infonusolutions.com` |
| `EMAIL_HOST_USER` / `EMAIL_HOST_PASSWORD` | — | Gmail address + App Password (§12) |
| `LOGIN_USERNAME` / `LOGIN_PASSWORD` | `Kamesh` / `Javas1503` | change them in `.env` (§15) |

```bash
python manage.py collectstatic     # verified: 144 files → /staticfiles (WhiteNoise serves them)
python manage.py migrate
python manage.py check --deploy    # W008/W019 silenced on purpose — see settings.py
```

- With `DJANGO_DEBUG=0` Django also turns on secure session/CSRF cookies and
  HSTS, trusts `https://…` origins for CSRF, and serves `/media/` itself
  (PythonAnywhere has no media mapping).
- Set **Company Settings → Site URL** to your public URL (your public address);
  Settings shows a red warning while it still says `localhost`.
- **App login** — the whole app sits behind `/login/` (§15); set
  `LOGIN_USERNAME` / `LOGIN_PASSWORD` in `.env`.
- **Admin panel** — `/admin/`, superuser `infonu` / `infonu1503` (change it in production).
- `db.sqlite3`, `media/` and `staticfiles/` are build/runtime artefacts.

## 12. E-mail through Gmail

Reports → *E-mail bills* and Settings → *Send test e-mail* deliver through SMTP
configured in `.env`:

```bash
cp .env.example .env
# then edit .env:
EMAIL_HOST_USER=you@gmail.com
EMAIL_HOST_PASSWORD=abcdefghijklmnop      # 16-char Gmail App Password (spaces ignored)
```

1. **Create the App Password** — Google Account → *Security* → *2-Step
   Verification* (must be on) → *App passwords* → generate one for “Mail”.
   Gmail rejects your normal Google password (`535-5.7.8 Username and Password
   not accepted`).
2. **Restart the server** — `settings.py` reads `.env` at import time, so restart
   `runserver` (or press *Reload* on PythonAnywhere).
3. **Read the Settings page** — the *E-mail (SMTP)* card shows the server
   (`smtp.gmail.com`), port, STARTTLS, login and From address, plus a red
   **From ≠ login** warning when Gmail would refuse the sender.
4. **Press Send test e-mail** — success shows
   `Test e-mail sent to … via smtp.gmail.com:587`, which proves the same path the
   PDF bill delivery uses.

Notes:

- `EMAIL_HOST` / `EMAIL_PORT` default to `smtp.gmail.com:587` + STARTTLS as soon
  as a login exists; override them for any other provider.
- `EMAIL_TIMEOUT` (default **300 s**) is the SMTP socket timeout. Multi-PDF
  sends upload several MB of base64 — too small a value fails mid-DATA with
  *"Server not connected"* (Gmail throttles fast uploads).
- **Verified live against Gmail:** test e-mail, 1 bill, 9 bills and all 38
  invoices in a single message (≈13 MB of PDFs) were accepted by
  `smtp.gmail.com:587`.
- `DEFAULT_FROM_EMAIL` defaults to the Gmail login itself because Gmail only
  accepts a From address equal to the account (or a verified alias).
  *Company Settings → Default from e-mail* overrides it per send — if you point it
  elsewhere, add that address as a **“Send mail as”** alias in Gmail.
- **To (delivery)** → *Company Settings → Email* pre-fills the Reports *Send to* box.
- Without credentials the backend is *console*: every message (PDF attachments
  included) is printed to the server terminal, so nothing is ever silently lost.
- **Testing without real credentials** (what was used to verify the app):

  ```bash
  pip install aiosmtpd
  python smtp_test_server.py 2525          # local sink -> <temp>\opencode\smtp_outbox\*.eml

  # in another shell, point Django at it:
  set EMAIL_HOST=127.0.0.1
  set EMAIL_PORT=2525
  set EMAIL_USE_TLS=0
  python manage.py runserver
  ```

  With a closed port the page shows *"E-mail could not be sent (…)"* and redirects
  — never a 500.

### Troubleshooting — “No SMTP server configured”

The Settings card and the test-e-mail flash now say **why** SMTP is off and which
absolute path was inspected (the password is never printed):

| The hint ends with | Meaning | Fix |
|---|---|---|
| `No .env file at …` | `.env` is missing, or it lives in another folder | copy `.env.example` → `.env` **in the project folder** (the one holding `manage.py`), fill in the Gmail pair, save |
| `… exists but has no EMAIL_HOST_USER line` | the file is there but the keys were never added | add `EMAIL_HOST_USER=` and `EMAIL_HOST_PASSWORD=`, save |
| `… this worker started before it was saved` | the keys were added *after* the last reload | PythonAnywhere → **Web** tab → **Reload** (settings are read once, when the worker imports them) |
| `EMAIL_HOST_PASSWORD … is blank` | only the user name was filled in | paste the 16-char Gmail App Password, save, Reload |
| `… but <backend> is active` | credentials exist, host/port do not | check `EMAIL_HOST` / `EMAIL_HOST_PORT` in `.env` |

On PythonAnywhere the file must sit at `~/<project-folder>/.env` — a copy in your
home folder, or a file named `.env.txt`, is never picked up.

## 13. Deploying to PythonAnywhere

Everything in the repo is deployment-ready; below is the click-path. **PDFs work
there because PythonAnywhere ships WeasyPrint system-wide** (their *batteries
included* list), which is the primary engine in `billing/pdf.py` — the headless
Chrome fallback is a Windows/macOS convenience and is not needed.

1. **Upload the project** — *Files* tab or `git clone` into e.g.
   `~/infonusolutions-bills` (the folder containing `manage.py`).
2. **Create `.env`** in that folder from `.env.example` with:
   `DJANGO_DEBUG=0`, a fresh `DJANGO_SECRET_KEY`, the Gmail pair from §12 and a
   `LOGIN_PASSWORD` of your own (the app login, §15).
   Leave `DJANGO_ALLOWED_HOSTS` blank — the built-in defaults already cover
   `.pythonanywhere.com` and your domain.

   ```bash
   python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
   ```
3. **Install dependencies** (Bash console):

   ```bash
   cd ~/infonusolutions-bills
   pip install -r requirements.txt
   python -c "import weasyprint; print('weasyprint', weasyprint.__version__)"
   ```

   If `pip install weasyprint` trips over system libraries, uninstall it from the
   virtualenv (`pip uninstall -y weasyprint`) — the preinstalled copy is used instead.
4. **Migrate + collectstatic:**

   ```bash
   python manage.py migrate
   python manage.py collectstatic --noinput     # WhiteNoise serves /static/ from here
   python manage.py check --deploy
   ```
5. **Web tab → New web app → Manual configuration** (not the Django preset — that
   is for new projects), pick the same Python version, enter the virtualenv name,
   and set *Source code* / *Working directory* to the project folder.
6. **WSGI file** — open the file linked in the Web tab
   (`/var/www/<you>_pythonanywhere_com_wsgi.py`), replace its contents with
   `deploy/pythonanywhere_wsgi.py`, edit the `PROJECT_DIR` line to your path, save.
7. **Static files (optional, just faster)** — Web tab → *Static files*: map
   `/static/` → `~/infonusolutions-bills/staticfiles`. WhiteNoise already serves
   them, so this only saves worker time. `/media/` has **no** mapping — Django
   serves it (logo + saved quotation PDFs).
8. **Reload** the web app, then open `https://<you>.pythonanywhere.com`.
9. **Finishing touches in the app:**
   - Sign in at `/login/` (§15) — `Kamesh` / `Javas1503`, or your own pair from `.env`.
   - *Company Settings → Site URL* → `https://<you>.pythonanywhere.com` (your public address).
   - *Company Settings → Default from e-mail* → the Gmail login (Gmail From rule).
   - *Settings → E-mail (SMTP) → Send test e-mail*.
   - *Admin* → change the `infonu` password.

**PWA:** `*.pythonanywhere.com` is always HTTPS, so the service worker, manifest
and install prompt work as-is; a custom domain can add an autorenewing
certificate later (Web tab → HTTPS). Keep `.env` out of any upload/commit — it
holds the Gmail App Password and the secret key.

## 14. Rebuilding the frontend

```bash
# after editing templates or static/js
npx tailwindcss@3.4.17 -c tailwind.config.js -i static/src/input.css -o static/css/app.css --minify
```

---

## 15. Login (app gate)

Every page, PDF, JSON API and download sits behind a single-operator login.

- **URL** — `/login/` (Django's `LoginView` + `templates/login.html`, brand colours,
  friendly error state, and the `?next=` deep link preserved even after a failed
  attempt, so you land back on the page you asked for).
- **Credentials** — `LOGIN_USERNAME` / `LOGIN_PASSWORD` in `.env`, defaults
  **`Kamesh` / `Javas1503`** (username compared case-insensitively). There is no user
  table to maintain: `billing/auth.py` checks the credentials and creates one
  `auth.User` row behind the scenes so sessions, `request.user` and the admin keep
  working normally.
- **Gate** — `billing/middleware.py` redirects every unauthenticated request to
  `/login/?next=…`. Exempt: `/login/`, `/logout/`, `/admin/` (its own login),
  `/static/`, `/media/` (the company logo is loaded by e-mail recipients, who have
  no session) and the PWA endpoints (`/sw.js`, `/manifest.json`, `/favicon.ico`).
  `/api/*` answers **401 JSON** instead of redirecting, so the POS fails cleanly
  if a session ever expires.
- **Why nothing is public** — WhatsApp messages carry **no PDF link**; the GST PDF is
  attached as a file through the share sheet (§8), and e-mails attach the PDFs too,
  so customers never need to open a URL from this app.
- **Logout** — the *Logout* link in the desktop and mobile nav (`/logout/`) ends the
  session and returns to `/login/`.
