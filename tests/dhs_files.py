"""Small copies of the layouts of DHS's tables and CBP's page and files."""

from unitedstats.dhs import constants

YEARS = [str(y) for y in range(2015, 2025)]


def _table(first, columns, rows):
    head = "".join(f'<th scope="col">{c}</th>' for c in [first, *columns])
    body = "".join(
        "<tr>" + "".join(f'<td style="x">{c}</td>' for c in row) + "</tr>"
        for row in rows
    )
    return (
        f'<div><table class="usa-table" summary="s"><thead><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def _page(columns, regions, countries):
    return (
        "<!DOCTYPE html><html><body><h2>Tables</h2>"
        + _table("Region of birth", columns, regions)
        + _table("Country of birth", columns, countries)
        + "</body></html>"
    ).encode()


# Real figures, read from the DHS pages on 2026-12-24, except Côte d'Ivoire's.
TOTAL = "1,051,030 1,183,510 1,127,170 1,096,610 1,031,770 707,360 740,000 1,018,350"
TOTAL = ["Total", *TOTAL.split(), "1,172,910", "1,364,090"]
ECUADOR = "10,190 10,760 10,590 11,470 11,080 6,160 7,530 11,910 11,300 13,800"
KOREA = "17,140 21,800 19,190 17,680 18,480 16,240 12,350 16,170 15,770 15,100"
NORTH = "60 50 30 40 30 30 20 20 20 40"
UNKNOWN = "680 1,720 1,470 1,150 1,140 630 1,010 1,390 730 2,430"
AFRICA = "101,420 113,430 118,820 115,740 111,190 76,650 66,210 89,570 105,520 121,360"
RESIDENTS = _page(
    YEARS,
    [TOTAL, ["Africa", *AFRICA.split()], ["Unknown", *UNKNOWN.split()]],
    [
        TOTAL,
        ["C&ocirc;te d&#039;Ivoire", *["D"] * 9, "10"],
        ["Ecuador", *ECUADOR.split()],
        ["Korea, North", *NORTH.split()],
        ["Korea, South", *KOREA.split()],
        ["Unknown", *UNKNOWN.split()],
    ],
)
CLASSES = [
    "Total",
    "Immediate relatives of U.S. citizens",
    "Family-sponsored preferences",
    "Employment-based preferences",
    "Diversity",
    "Refugees and asylees",
    "Other",
]
ALL = [
    "Total",
    "1,364,090",
    "672,240",
    "188,190",
    "171,120",
    "49,890",
    "219,850",
    "62,810",
]
BY_CLASS = _page(
    CLASSES,
    [ALL],
    [ALL, ["Ecuador", "13,800", "9,730", "2,340", "530", "200", "470", "520"]],
)

HEADER = (
    "Fiscal Year,Month Grouping,Month (abbv),Component,Land Border Region,"
    "Area of Responsibility,AOR (Abbv),Demographic,Citizenship,Title of Authority,"
    "Encounter Type,Encounter Count\n"
)
MONTHS = [
    "OCT",
    "NOV",
    "DEC",
    "JAN",
    "FEB",
    "MAR",
    "APR",
    "MAY",
    "JUN",
    "JUL",
    "AUG",
    "SEP",
]


def row(year, month, border, who, kind, count):
    return (
        f'{year},FYTD,{month},C,{border},A,A,Single Adults,"{who}",Title 8,'
        f"{kind},{count}\n"
    )


def year_rows(year, count, months=MONTHS):
    southwest, other = "Southwest Land Border", "Other"
    return "".join(
        row(year, m, southwest, "ECUADOR", "Apprehensions", count)
        + row(year, m, other, "ECUADOR", "Inadmissibles", 1)
        + row(year, m, southwest, "MYANMAR (BURMA)", "Apprehensions", 2)
        + row(year, m, southwest, "OTHER", "Apprehensions", 5000)
        for m in months
    )


FOLDER = "/sites/default/files"
FILES = {
    # Fiscal 2026 differs between the two files: the newest has to win.
    f"{FOLDER}/2026-12/nationwide-encounters-fy26-fy27-nov-aor_0.csv": year_rows(2026, 20)
    + row(2026, "MAR", "Northern Land Border", "CHINA, PEOPLES REPUBLIC OF",
          "Inadmissibles", 7)
    + year_rows("2027 (FYTD)", 30, MONTHS[:2]),
    # Replaced by the file above, which CBP put up under the same name.
    f"{FOLDER}/2026-12/nationwide-encounters-fy26-fy27-nov-aor.csv": "never read",
    f"{FOLDER}/2026-11/nationwide-encounters-fy26-fy27-october-aor.csv": "never read",
    f"{FOLDER}/2025-11/nationwide-encounters-fy24-fy26-aor.csv": year_rows(2024, 100)
    + row(2024, "OCT", "Southwest Land Border", "ECUADOR", "Expulsions", 9)
    + year_rows(2025, 50)
    + year_rows(2026, 999),
}  # fmt: skip
FILES = {path: (HEADER + text).encode() for path, text in FILES.items()}
CLOSED = f"{constants.CLOSED_FOLDER}2023-Nov/nationwide-encounters-fy20-fy23-aor.csv"
ENCOUNTERS = (
    "<!DOCTYPE html><html>"
    + "".join(f'<a href="{path}">x</a>' for path in [CLOSED, *reversed(FILES)] * 2)
    + f'<a href="{FOLDER}/2026-12/nationwide-encounters-fy26-fy27-nov-state.csv">x</a>'
    + "</html>"
).encode()

PAGES = {
    constants.TABLES["permanent_residents"].url: RESIDENTS,
    constants.TABLES["naturalizations"].url: RESIDENTS,
    constants.CLASS_TABLE.url: BY_CLASS,
    constants.ENCOUNTERS_PAGE: ENCOUNTERS,
    **{f"https://www.cbp.gov{path}": content for path, content in FILES.items()},
}
