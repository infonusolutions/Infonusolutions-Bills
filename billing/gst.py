"""
GST computation helpers: taxable subtotal, CGST/SGST (intra-state) or IGST
(inter-state), HSN/SAC grouped tax breakdown and round-off.
All money is handled with Decimal and rounded half-up to 2 decimals.
"""
from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value) -> Decimal:
    return Decimal(value or 0).quantize(CENT, rounding=ROUND_HALF_UP)


def as_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value or 0))
    except Exception:
        return ZERO


def line_amount(qty, rate) -> Decimal:
    """Amount (taxable value) of one line = qty x rate, exclusive of tax."""
    return money(as_decimal(qty) * as_decimal(rate))


def tax_for(amount: Decimal, gst_rate: int, same_state: bool) -> dict:
    """Split the tax of one taxable amount into CGST/SGST or IGST."""
    amount = money(amount)
    total_tax = money(amount * Decimal(int(gst_rate)) / Decimal(100))
    if same_state:
        half = money(total_tax / 2)
        cgst, sgst, igst = half, total_tax - half, ZERO
    else:
        cgst, sgst, igst = ZERO, ZERO, total_tax
    return {"cgst": cgst, "sgst": sgst, "igst": igst, "total": total_tax}


def build_hsn_groups(rows) -> list:
    """
    Group line items by (HSN/SAC, GST rate) for the page-2 tax breakdown table.

    Each input row: {"hsn_sac", "gst_rate", "taxable", "same_state"}
    Returns a list of dicts plus a final "is_total" summary row.
    """
    grouped: dict = {}
    same_state = True
    for row in rows:
        same_state = bool(row.get("same_state", True))
        key = (str(row.get("hsn_sac") or ""), int(row.get("gst_rate") or 0))
        g = grouped.setdefault(
            key,
            {
                "hsn_sac": key[0],
                "gst_rate": key[1],
                "taxable": ZERO,
                "cgst_rate": ZERO,
                "cgst_amount": ZERO,
                "sgst_rate": ZERO,
                "sgst_amount": ZERO,
                "igst_rate": ZERO,
                "igst_amount": ZERO,
                "tax_total": ZERO,
                "same_state": same_state,
            },
        )
        g["taxable"] += as_decimal(row.get("taxable") or 0)
        g["same_state"] = same_state

    out = []
    totals = {
        "taxable": ZERO,
        "cgst_amount": ZERO,
        "sgst_amount": ZERO,
        "igst_amount": ZERO,
        "tax_total": ZERO,
        "central_rate": ZERO,
        "central_amount": ZERO,
        "state_rate": ZERO,
        "state_amount": ZERO,
        "is_total": True,
    }
    for key in sorted(grouped, key=lambda k: (k[0], k[1])):
        g = grouped[key]
        g["taxable"] = money(g["taxable"])
        tax = tax_for(g["taxable"], g["gst_rate"], g["same_state"])
        if g["same_state"]:
            g["cgst_rate"] = Decimal(g["gst_rate"]) / 2
            g["sgst_rate"] = Decimal(g["gst_rate"]) / 2
            g["igst_rate"] = ZERO
            g["cgst_amount"], g["sgst_amount"], g["igst_amount"] = tax["cgst"], tax["sgst"], ZERO
        else:
            g["igst_rate"] = Decimal(g["gst_rate"])
            g["cgst_rate"] = g["sgst_rate"] = ZERO
            g["cgst_amount"] = g["sgst_amount"] = ZERO
            g["igst_amount"] = tax["igst"]

        # The mandatory page-2 table has Central Tax and State Tax columns only.
        # For inter-state (IGST) supply the IGST is reported under Central Tax so
        # that "Tax Total = Central + State" stays correct without adding columns.
        g["central_rate"] = g["cgst_rate"] if g["same_state"] else g["igst_rate"]
        g["central_amount"] = g["cgst_amount"] if g["same_state"] else g["igst_amount"]
        g["state_rate"] = g["sgst_rate"] if g["same_state"] else ZERO
        g["state_amount"] = g["sgst_amount"] if g["same_state"] else ZERO

        g["tax_total"] = money(g["cgst_amount"] + g["sgst_amount"] + g["igst_amount"])
        out.append(g)

        totals["taxable"] += g["taxable"]
        totals["cgst_amount"] += g["cgst_amount"]
        totals["sgst_amount"] += g["sgst_amount"]
        totals["igst_amount"] += g["igst_amount"]
        totals["tax_total"] += g["tax_total"]
        totals["central_amount"] += g["central_amount"]
        totals["state_amount"] += g["state_amount"]

    for k in ("taxable", "cgst_amount", "sgst_amount", "igst_amount", "tax_total", "central_amount", "state_amount"):
        totals[k] = money(totals[k])
    if out:
        out.append(totals)
    return out


def compute_totals(lines, same_state: bool) -> dict:
    """
    lines: iterable of dicts/objects exposing gst_rate and amount
           (amount = qty x rate, exclusive of GST).

    Returns the full totals structure used by the invoice header and by the
    POS live quote:
        subtotal, cgst_amount, sgst_amount, igst_amount, tax_amount,
        exact_total, round_off, total_amount, rate_rows (per-rate breakdown),
        hsn_groups.
    """
    subtotal = ZERO
    per_rate: dict = {}
    hsn_rows = []
    rates = []

    for line in lines:
        amount = money(line["amount"])
        gst_rate = int(line.get("gst_rate") or 0)
        subtotal += amount
        rates.append(gst_rate)
        bucket = per_rate.setdefault(gst_rate, {"rate": gst_rate, "taxable": ZERO, "cgst": ZERO, "sgst": ZERO, "igst": ZERO, "tax": ZERO})
        bucket["taxable"] += amount
        t = tax_for(amount, gst_rate, same_state)
        bucket["cgst"] += t["cgst"]
        bucket["sgst"] += t["sgst"]
        bucket["igst"] += t["igst"]
        bucket["tax"] += t["total"]
        hsn_rows.append(
            {"hsn_sac": line.get("hsn_sac") or "", "gst_rate": gst_rate, "taxable": amount, "same_state": same_state}
        )

    subtotal = money(subtotal)
    cgst_total = sgst_total = igst_total = ZERO
    rate_rows = []
    for rate in sorted(per_rate):
        b = per_rate[rate]
        row = {
            "rate": rate,
            "taxable": money(b["taxable"]),
            "cgst_rate": (Decimal(rate) / 2) if same_state else ZERO,
            "sgst_rate": (Decimal(rate) / 2) if same_state else ZERO,
            "igst_rate": ZERO if same_state else Decimal(rate),
            "cgst_amount": money(b["cgst"]),
            "sgst_amount": money(b["sgst"]),
            "igst_amount": money(b["igst"]),
            "tax_amount": money(b["tax"]),
        }
        rate_rows.append(row)
        cgst_total += row["cgst_amount"]
        sgst_total += row["sgst_amount"]
        igst_total += row["igst_amount"]

    cgst_total, sgst_total, igst_total = money(cgst_total), money(sgst_total), money(igst_total)
    tax_amount = money(cgst_total + sgst_total + igst_total)
    exact_total = money(subtotal + tax_amount)
    total_amount = Decimal(exact_total).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    round_off = money(total_amount - exact_total)

    return {
        "subtotal": subtotal,
        "cgst_amount": cgst_total,
        "sgst_amount": sgst_total,
        "igst_amount": igst_total,
        "tax_amount": tax_amount,
        "exact_total": exact_total,
        "round_off": round_off,
        "total_amount": money(total_amount),
        "rate_rows": rate_rows,
        "hsn_groups": build_hsn_groups(hsn_rows) if hsn_rows else [],
        "same_state": same_state,
        "rates": sorted(set(rates)),
    }


def rate_label(rate_rows, side: str) -> str:
    """
    Label for the totals block of the invoice, e.g. '9%', '9% + 18%' or '—'.
    side: 'cgst' | 'sgst' | 'igst' | 'gst'
    'gst' is the un-split rate — used by the Output IGST row, which carries
    CGST + SGST (the two halves re-combined) on intra-state supply.
    """
    key = "rate" if side == "gst" else f"{side}_rate"
    values = []
    for row in rate_rows:
        r = row.get(key)
        if r:
            text = fmt_rate(r)
            if text and text not in values:
                values.append(text)
    if not values:
        return "—"
    return " + ".join(value + "%" for value in values)


def fmt_rate(value) -> str:
    """9 -> '9', 9.5 -> '9.5'"""
    d = Decimal(str(value))
    if d == d.to_integral_value():
        return str(int(d))
    return format(d.normalize(), "f")
