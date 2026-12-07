"""KYC identity documents (BR-CUS-4..7).

The customer applies with one government ID. Guardrails before an admin ever sees it:
  - format and checksum per ID type (Aadhaar uses the Verhoeff check digit)
  - the name and date of birth on the ID must match the profile
  - the full ID number is never stored: only the last 4 characters and a keyed hash (HMAC-SHA256),
    which also blocks the same ID being used on two accounts
An admin then verifies or rejects the application; only VERIFIED customers can file or be paid a claim.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import unicodedata

from insurance_common.guardrails import verhoeff_check_digit, verhoeff_valid  # noqa: F401  (check digit re-exported for tests)

ID_TYPES = ("AADHAAR", "PAN", "PASSPORT", "DRIVING_LICENCE")
PATTERNS = {
    "AADHAAR": re.compile(r"^[2-9]\d{11}$"),
    "PAN": re.compile(r"^[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]$"),
    "PASSPORT": re.compile(r"^[A-Z][0-9]{7}$"),
    "DRIVING_LICENCE": re.compile(r"^[A-Z]{2}\d{2}\d{4}\d{7}$"),
}
HINTS = {
    "AADHAAR": "12 digits, not starting with 0 or 1",
    "PAN": "10 characters, for example ABCPE1234F",
    "PASSPORT": "1 letter and 7 digits, for example K1234567",
    "DRIVING_LICENCE": "state code, RTO code, year and number, for example MH1220150012345",
}


def normalize_id(id_number: str) -> str:
    return re.sub(r"[\s-]", "", id_number).upper()


def id_problem(id_type: str, id_number: str) -> str | None:
    """None when the number is well-formed for its type, otherwise a message for the customer."""
    n = normalize_id(id_number)
    if not PATTERNS[id_type].match(n):
        return f"That doesn't look like a valid {id_type.replace('_', ' ').lower()} number ({HINTS[id_type]})."
    if id_type == "AADHAAR" and not verhoeff_valid(n):
        return "That Aadhaar number fails its check digit. Please check it and try again."
    return None


def normalize_name(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z ]", " ", plain.lower()).split())


def names_match(profile_name: str, name_on_id: str) -> bool:
    """Same words regardless of order, case, punctuation and accents (e.g. "RAO, Asha" == "Asha Rao")."""
    return sorted(normalize_name(profile_name).split()) == sorted(normalize_name(name_on_id).split())


def id_hash(pepper: str, id_type: str, id_number: str) -> str:
    return hmac.new(pepper.encode(), f"{id_type}:{normalize_id(id_number)}".encode(), hashlib.sha256).hexdigest()


def mask(id_number: str) -> str:
    return normalize_id(id_number)[-4:]
