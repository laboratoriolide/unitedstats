"""One bank at a time: finding it, and its quarterly reports."""

from unitedstats.core.errors import InvalidInput, NotFound
from unitedstats.fdic import constants
from unitedstats.fdic.client import (
    Request,
    Row,
    between,
    both,
    check_order,
    check_quarter,
    check_state,
    cite,
    fetch,
    iso_date,
    number,
    quarter_day,
    quarter_of,
    text,
    whole,
)
from unitedstats.fdic.schemas import (
    Bank,
    BanksResult,
    FinancialsResult,
    FinancialsRow,
)

MAX_BANKS = 50
MAX_CERTS = 10
# Without dates, quarters given for each bank.
DEFAULT_QUARTERS = 8
FINANCIALS_UNITS = f"{constants.THOUSANDS}. Rates and ratios in percent"
FINANCIALS_WARNINGS = [
    (
        "Figures are for the bank, not its holding company, whose published earnings are "
        "different."
    ),
    "Banks can correct past reports, so a figure can differ from an older source.",
    (
        "Most banks with less than $1 billion in assets do not report uninsured "
        "deposits. FDIC writes 0 for them, and here they are null: it does not mean "
        "that every deposit is insured."
    ),
]


def _uninsured(row: Row) -> float | None:
    """Uninsured deposits, or None for the 0 that FDIC writes when a bank reports none."""
    return number(row, "DEPUNA") or None


def _words(name: str) -> list[str]:
    return "".join(c if c.isalnum() else " " for c in name.casefold()).split()


def _bank(row: Row) -> Bank:
    is_open = row["ACTIVE"] == 1
    return Bank(
        cert=int(row["CERT"]),
        name=row["NAME"],
        city=text(row, "CITY"),
        state=text(row, "STALP"),
        open=is_open,
        closed=None if is_open else iso_date(text(row, "ENDEFYMD")),
        established=iso_date(text(row, "ESTYMD")),
        holding_company=text(row, "NAMEHCR"),
        regulator=text(row, "REGAGNT"),
        report_date=iso_date(text(row, "REPDTE")),
        assets=number(row, "ASSET"),
        deposits=number(row, "DEP"),
        offices=whole(row, "OFFDOM"),
    )


async def search_banks(
    name: str | None, state: str | None, include_closed: bool, limit: int
) -> BanksResult:
    if not 1 <= limit <= MAX_BANKS:
        raise InvalidInput(f"limit goes from 1 to {MAX_BANKS}.")
    # Letters and digits only: other characters have a meaning in the API's search.
    words = _words(name or "")
    if name is not None and not words:
        raise InvalidInput("Give a name with letters or numbers, or leave it out.")
    code = check_state(state)
    filters = both(
        None if include_closed else "ACTIVE:1", f"STALP:{code}" if code else None
    )
    # FDIC's own order puts small banks above large ones of nearly the same name, so
    # every match is read and sorted here.
    request = (
        Request(constants.BANKS, filters, name=" ".join(words))
        if words
        else Request(constants.BANKS, filters, largest="ASSET", limit=limit)
    )
    reply = await fetch(request)
    if not reply.rows:
        raise NotFound(
            "No bank matches."
            + ("" if include_closed else " Set include_closed to look for old ones.")
            + " Credit unions are in ncua_search_credit_unions."
        )

    def rank(row: Row) -> tuple[bool, float]:
        found = _words(row["NAME"])
        return not all(w in found for w in words), -(number(row, "ASSET") or 0)

    banks = [_bank(row) for row in sorted(reply.rows, key=rank)[:limit]]
    dates = [b.report_date for b in banks if b.report_date]
    warnings = [
        (
            "Figures are for the bank, not its holding company, which can own several "
            "banks and other businesses."
        )
    ]
    if any(not b.open for b in banks):
        warnings.append(
            "For a closed bank, the figures are from its last report. See report_date."
        )
    return BanksResult(
        total=reply.total,
        banks=banks,
        units=constants.THOUSANDS,
        citation=cite(
            constants.BANKS,
            f"figures through {max(dates)}" if dates else "without figures",
            reply,
        ),
        warnings=warnings,
        provenance=reply.provenance,
    )


def resolve_financials(
    certs: list[int], start: str | None, end: str | None
) -> tuple[Request, list[int], bool]:
    """The request, the banks once each, and whether to keep only recent quarters."""
    certs = list(dict.fromkeys(certs))
    if not 1 <= len(certs) <= MAX_CERTS:
        raise InvalidInput(f"Give 1 to {MAX_CERTS} certificate numbers.")
    if min(certs) < 1:
        raise InvalidInput("Certificate numbers are positive. See fdic_search_banks.")
    start, end = check_quarter(start), check_quarter(end)
    check_order(start, end)
    banks = "(" + " OR ".join(f"CERT:{cert}" for cert in certs) + ")"
    period = (
        between("REPDTE", start and quarter_day(start), end and quarter_day(end))
        if start or end
        else None
    )
    request = Request(constants.FINANCIALS, both(banks, period))
    return request, certs, period is None


async def get_financials(
    certs: list[int], start: str | None, end: str | None
) -> FinancialsResult:
    request, certs, recent = resolve_financials(certs, start, end)
    reply = await fetch(request)
    by_bank: dict[int, list[Row]] = {cert: [] for cert in certs}
    for row in sorted(reply.rows, key=lambda r: r["REPDTE"], reverse=True):
        by_bank[int(row["CERT"])].append(row)
    if recent:
        by_bank = {c: found[:DEFAULT_QUARTERS] for c, found in by_bank.items()}
    rows = [
        FinancialsRow(
            cert=cert,
            name=row["NAME"],
            quarter=quarter_of(row["REPDTE"]),
            assets=number(row, "ASSET"),
            deposits=number(row, "DEP"),
            domestic_deposits=number(row, "DEPDOM"),
            uninsured_deposits=_uninsured(row),
            net_loans=number(row, "LNLSNET"),
            equity=number(row, "EQ"),
            net_income=number(row, "NETINCQ"),
            net_income_year_to_date=number(row, "NETINC"),
            return_on_assets=number(row, "ROAQ"),
            return_on_equity=number(row, "ROEQ"),
            net_interest_margin=number(row, "NIMYQ"),
            noncurrent_loan_rate=number(row, "NCLNLSR"),
            net_charge_off_rate=number(row, "NTLNLSQR"),
            cet1_ratio=number(row, "RBCT1CER"),
            offices=whole(row, "OFFDOM"),
            employees=whole(row, "NUMEMP"),
        )
        for cert, found in by_bank.items()
        for row in found
    ]
    if not rows:
        raise NotFound(
            "FDIC has no reports of that bank for that period. Reports start in "
            f"{constants.FIRST_QUARTER}, and fdic_search_banks gives certificate "
            "numbers."
        )
    warnings = list(FINANCIALS_WARNINGS)
    missing = [str(cert) for cert, found in by_bank.items() if not found]
    if missing:
        warnings.append(f"No reports in that period for {', '.join(missing)}.")
    return FinancialsResult(
        rows=rows,
        units=FINANCIALS_UNITS,
        citation=cite(
            constants.FINANCIALS,
            f"data through {max(r.quarter for r in rows)}",
            reply,
        ),
        warnings=warnings,
        provenance=reply.provenance,
    )
