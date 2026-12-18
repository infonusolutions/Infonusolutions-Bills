# Infonusolutions — Django PWA Billing & GST POS Software Prompt

## 1. Project Overview
Build a complete, responsive **Progressive Web App (PWA)** billing and GST POS software for **Infonusolutions** using **Django**. The application must run seamlessly across **Web, Desktop (Windows/macOS), and Mobile (Android/iOS)** from a single codebase, with installable PWA support (`manifest.json` and `service-worker.js`).

## 2. Tech Stack & Architecture
- **Backend:** Django 5.x + SQLite (development) / PostgreSQL (production)
- **Frontend:** HTML5 + Tailwind CSS (responsive POS grid) + Vanilla JavaScript (instant cart updates without page reloads)
- **PWA Support:** `manifest.json` + `service-worker.js` (via `django-pwa` or custom setup) for home-screen installation on desktop and mobile
- **PDF Generation:** WeasyPrint (exact HTML/CSS rendering of the mandatory GST Tax Invoice layout to downloadable PDF)
- **Number-to-Words Conversion:** `num2words` (Indian currency format for "Amount Chargeable (in words)" and "Tax Amount (in words)")
- **WhatsApp Integration:** `wa.me` deep links (instant sharing on Mobile & WhatsApp Web) with pre-filled invoice summary and PDF download link
- **Charts & Analytics:** Chart.js + Django ORM date truncation (`TruncWeek`, `TruncMonth`, `TruncYear`)

## 3. UI & Color Palette
Use the following Color Hunt palette (`https://colorhunt.co/palette/f33535d8e9f033425b29252c`) across the dashboard, POS interface, and app UI:

| Role | Color Name | Hex Code | Usage |
| :--- | :--- | :--- | :--- |
| **Primary Accent / CTA** | Vibrant Red | `#F33535` | "Generate Bill" button, primary CTAs, active highlights, delete/alert states |
| **Background / Surface** | Soft Ice Blue | `#D8E9F0` | Main page background, subtle card highlights, active item tints, table row hovers |
| **Primary Structure** | Slate Navy | `#33425B` | Top navigation bar, sidebar, section headers, table headers, secondary buttons, revenue chart bars |
| **Dark Text / Contrast** | Deep Charcoal | `#29252C` | Primary typography, headings, dark footer, high-contrast labels |
| **Card / Print Base** | Pure White | `#FFFFFF` | Product cards, billing cart panel, modals, and clean printable PDF backgrounds |

### Ready-to-Use CSS Variables
```css
:root {
  --infonu-red: #F33535;
  --infonu-red-dark: #D42222;
  --infonu-ice: #D8E9F0;
  --infonu-slate: #33425B;
  --infonu-slate-dark: #253145;
  --infonu-charcoal: #29252C;
  --infonu-white: #FFFFFF;
}
```

---

## 4. Mandatory Bill / Invoice Layout (STRICT — NO CHANGES ALLOWED)
**CRITICAL REQUIREMENT:** The generated PDF bill (`invoice_pdf.html`) MUST strictly follow the exact structure, section placement, labels, columns, and order of `Generic_GST_Invoice_Keyword_Template.pdf` with **zero structural changes, omitted fields, or renamed columns**.

### Page 1 — Tax Invoice Header, Parties, Line Items & Totals
1. **Document Title:** `TAX INVOICE`
2. **Top-Left Block (Company Details):**
   - `[COMPANY LOGO]`
   - `[COMPANY NAME]` (Infonusolutions)
   - `[Company Address]`
   - `[Phone Number]`
   - `[GSTIN / UIN]`
   - `[State Name & Code]`
   - `[Email Address]`
   - `[Website URL]` (`www.infonusolutions.com`)
3. **Top-Right Block (Invoice Metadata Grid — Exact Labels):**
   - `Invoice No.` | `[Invoice Number]` (Prefix: `INF-`)
   - `Dated` | `[Invoice Date]`
   - `Delivery Note` | `[Delivery Note]`
   - `Mode / Terms of Payment` | `[Payment Terms]`
   - `Supplier's Ref.` | `[Supplier Reference]`
   - `Other Reference(s)` | `[Other References]`
   - `Buyer's Order No.` | `[Purchase Order Number]`
   - `Order Date` | `[Order Date]`
4. **Middle-Left Block (Consignee & Buyer):**
   - **Consignee:**
     - `[Customer / Consignee Name]`
     - `[Customer Address]`
     - `[Customer GSTIN / UIN]`
     - `[Customer State Name & Code]`
   - **Buyer (if other than consignee):**
     - `[Buyer Name]`
     - `[Buyer Address]`
     - `[Buyer GSTIN / UIN]`
     - `[Buyer State Name & Code]`
5. **Middle-Right Block (Dispatch, Terms & Note):**
   - **Dispatch / Delivery Details:**
     - `[Despatch Document Number]`
     - `[Delivery Note Date]`
     - `[Despatched Through]`
     - `[Destination]`
   - **Terms & Conditions:** `[Terms and Conditions]`
   - **Note:** `[Additional Notes]`
6. **Main Line Items Table (Exact Columns & Order):**
   | Sl. No. | Description of Goods / Services | HSN/SAC | GST | Qty | Rate | Per | Amount |
   | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
   | `[1]` | `[Product/Service Description]` | `[HSN/SAC]` | `[GST %]` | `[Qty]` | `[Rate]` | `[Unit]` | `[Amount]` |
7. **Totals & GST Summary Block (Exact Rows):**
   - `Taxable Amount / Subtotal` — `[Subtotal]`
   - `Output CGST [Rate]%` — `[CGST Amount]`
   - `Output SGST [Rate]%` — `[SGST Amount]`
   - `Output IGST [Rate]% (if applicable)` — `[IGST Amount]`
   - `Round Off (+/-)` — `[Round Off Amount]`
   - `GRAND TOTAL` — `[TOTAL AMOUNT]`
8. **Amount in Words & Legal Marker:**
   - `Amount Chargeable (in words)` — `[Total Amount in Words]`
   - `E. & O.E.`

### Page 2 (or Bottom Tax Summary Section) — HSN/SAC Tax Breakdown, Bank Details & Signatory
9. **HSN/SAC Tax Breakdown Table (Exact Columns & Grouped Headers):**
   | HSN/SAC | Taxable Value | Central Tax (Rate) | Central Tax (Amount) | State Tax (Rate) | State Tax (Amount) | Tax Total |
   | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
   | `[HSN/SAC]` | `[Value]` | `[Rate]` | `[Amount]` | `[Rate]` | `[Amount]` | `[Tax Total]` |
   | **Total** | `[Total Value]` | | `[Total]` | | `[Total]` | `[Total Tax]` |
10. **Tax Amount in Words & PAN:**
    - `Tax Amount (in words): [Tax Amount in Words]`
    - `Company PAN: [PAN Number]`
11. **Bottom-Left Block:**
    - **Declaration:** `[Declaration Text]`
    - `Customer Seal and Signature`
12. **Bottom-Right Block:**
    - **Company's Bank Details:**
      - `Bank Name: [Bank Name]`
      - `A/c No.: [Account Number]`
      - `Branch & IFSC Code: [Branch Name / IFSC Code]`
    - `For [Company Name]`
    - `Authorised Signatory`
13. **Footer:**
    - `[Invoice Footer / This is a Computer Generated Invoice]`

---

## 5. Main Pages & URL Routing
| Page | URL Route | Core Functionality |
| :--- | :--- | :--- |
| **Dashboard** | `/` | Daily sales summary, net profit/loss KPIs, recent invoices, quick trend chart |
| **Billing (POS)** | `/billing/` | Clickable product/service grid, live cart with `+`/`-` buttons, Consignee/Buyer & GST details, Dispatch/Order metadata, payment mode, instant PDF download & WhatsApp share |
| **Invoices** | `/invoices/` | Searchable bill history, view details, re-download exact GST PDF, re-send via WhatsApp |
| **Manage Customers** | `/customers/` | Customer directory with phone, address, GSTIN/UIN, state name & code, total spend, purchase history |
| **Manage Items** | `/items/` | Add, edit, and remove products/services; manage `hsn_sac`, `gst_rate`, `unit` (`Per`), `cost_price`, `selling_price`, category, and stock |
| **Financial Reports** | `/reports/` | Weekly, monthly, and yearly Revenue vs. Cost vs. Profit/Loss interactive charts |
| **Company Settings** | `/settings/` | Configure Company Logo, Address, Phone, GSTIN/UIN, State Name & Code, Email, Website, PAN, Bank Details, Default Terms & Conditions, and Declaration |

## 6. Core Functional Requirements
1. **Interactive Click-to-Add Billing (POS):**
   - Display all active items/services as responsive, tappable cards.
   - Clicking an item immediately adds it to the live bill with live **increment (`+`)** and **decrement (`-`)** buttons.
   - Automatically calculate Taxable Subtotal, CGST + SGST (intra-state) or IGST (inter-state), Round Off, Grand Total, HSN/SAC tax summary rows, and Indian currency words (`Amount Chargeable in words` & `Tax Amount in words`).
2. **Full GST Invoice Data Capture:**
   - Capture Consignee details and optional separate Buyer details (Name, Address, GSTIN/UIN, State Name & Code).
   - Capture optional invoice metadata (`Delivery Note`, `Mode / Terms of Payment`, `Supplier's Ref.`, `Other Reference(s)`, `Buyer's Order No.`, `Order Date`) and Dispatch details (`Despatch Document Number`, `Delivery Note Date`, `Despatched Through`, `Destination`, `Terms & Conditions`, `Note`).
3. **Instant PDF & WhatsApp Delivery:**
   - Generate an immediate downloadable PDF matching the exact mandatory GST Tax Invoice layout above without any changes.
   - Generate a one-click **Send via WhatsApp** button (`wa.me`) pre-filled with the invoice number, customer name, grand total, payment mode, and PDF download link.
4. **Profit & Loss Tracking + Financial Charts:**
   - Store `cost_price` and `selling_price` on every product and snapshot `hsn_sac`, `gst_rate`, `unit`, `unit_price`, and `unit_cost` on every `InvoiceItem` so historical GST and Profit & Loss remain accurate even after edits.
   - Include an `Expense` model for operational costs to compute true net profit/loss.
   - Render interactive **Weekly, Monthly, and Yearly** charts comparing Revenue, Cost, and Profit/Loss.

## 7. Deliverables Requested
Please generate:
1. Django models (`CompanyProfile`, `Product`, `Customer`, `Invoice`, `InvoiceItem`, `Expense`) supporting every field in the mandatory GST invoice template.
2. URL routing (`urls.py`) and views (`views.py`) for all pages, invoice creation API (with CGST/SGST/IGST, HSN grouping, round-off, and `num2words`), PDF generation, and financial reports.
3. Responsive HTML templates styled with the Infonusolutions color palette (`pos.html`, `reports.html`, `dashboard.html`, CRUD templates) plus `invoice_pdf.html` implementing the **exact** GST Tax Invoice layout with no changes.
4. PWA configuration (`manifest.json` and `service-worker.js`).