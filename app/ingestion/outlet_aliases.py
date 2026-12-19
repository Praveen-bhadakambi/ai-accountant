"""
Outlet name/code inconsistencies, as actually found and verified in
DATA_ANALYSIS.md Section 3-B. Nothing here is guessed or fuzzy-matched -
each entry corresponds to a specific raw value we confirmed exists in the
workbook. If a future workbook version introduces a new raw value not
covered here, ingestion logs it to data_quality_log instead of guessing
(see cleaning.normalize_outlet).
"""

# Misspellings found in the "Cash-UPI variance" sheet, mapped to the
# correct outlet NAME as it appears in the "Outlets" sheet.
KNOWN_MISSPELLINGS: dict[str, str] = {
    "Malleswaram": "Malleshwaram",
    "Kormangala": "Koramangala",
    "Indira Nagar": "Indiranagar",
}

# Found while running Phase 3 ingestion: "Purchase invoices.Bill to" refers
# to the Central Kitchen outlet (code CK, name "Central Kitchen") using two
# different labels not present anywhere else in the workbook. Verified by
# checking both against the Outlets sheet before adding here - not guessed.
KNOWN_ALTERNATE_NAMES: dict[str, str] = {
    "Central Kitchen - Bommasandra": "Central Kitchen",
    "Staff Canteen (CK)": "Central Kitchen",
}
