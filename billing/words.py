"""Indian currency number-to-words helpers (num2words, en_IN)."""
from decimal import ROUND_HALF_UP, Decimal

from num2words import num2words


def _clean(text: str) -> str:
    text = text.replace("-", " ").replace(",", " ")
    text = " ".join(text.split())
    return " ".join(
        word if word.lower() == "and" else word[:1].upper() + word[1:] for word in text.split()
    )


def amount_in_words(value, prefix: str = "Rupees", suffix: str = "Only") -> str:
    """e.g. 1234567.55 -> 'Rupees Twelve Lakh Thirty Four Thousand Five Hundred and Sixty Seven Paise Only'"""
    amount = Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    rupees = int(amount)
    paise = int((amount - rupees) * 100)

    parts = []
    if rupees > 0:
        parts.append(_clean(num2words(rupees, lang="en_IN")))
    elif paise == 0:
        parts.append("Zero")

    body = " ".join(parts) if parts else "Zero"
    if paise > 0:
        body = f"{body} and {_clean(num2words(paise, lang='en_IN'))} Paise"

    result = f"{prefix} {body}"
    if suffix:
        result = f"{result} {suffix}"
    return result


def tax_in_words(value) -> str:
    return amount_in_words(value, prefix="Rupees", suffix="Only")
