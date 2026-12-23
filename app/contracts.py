"""The contract a job offers: "uop" (umowa o pracę, a regular employment contract), "b2b" (you invoice as a business),
"both", or None when nobody says.
"""
import re

from app.connectors.boards import BOARD_PROVIDERS

CONTRACTS = ("uop", "b2b", "both")

_B2B = re.compile(
    r"\bB2B[\s:-]*(?:contract\w*|agreement|rate|cooperation|basis|netto|net|\+ ?VAT|umow\w*|kontrakt\w*)\b"
    r"|(?:umow\w*|kontrakt\w*|form\w* (?:zatrudnienia|współpracy)|contract type|type of contract|employment type)"
    r"[:\s-]*(?:[\w()]+[\s,/]+){0,3}B2B\b", re.I)
_UOP = re.compile(r"umow\w* o prac[eę]|\bUoP\b|contract of employment|employment contract|permanent contract", re.I)
STATED_BY = BOARD_PROVIDERS


def contract_for(provider: str | None, employment_type: str | None, description: str | None) -> str | None:
    uop = b2b = False
    if provider in STATED_BY and employment_type:
        kinds = employment_type.lower()
        uop = "full time" in kinds or "permanent" in kinds
        b2b = "contractor" in kinds or "b2b" in kinds
    text = (description or "")[:15000]
    uop = uop or bool(_UOP.search(text))
    b2b = b2b or bool(_B2B.search(text))
    return "both" if uop and b2b else "uop" if uop else "b2b" if b2b else None
