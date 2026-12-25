"""Pages and workbook of DHS, cut to a few rows and years. Read 2026-12-25."""

import io

from openpyxl import Workbook

YEARBOOK = "https://ohss.dhs.gov/topics/immigration/yearbook"
# Each page -> its tables, with the rows and the last years of the real ones.
TABLES = {
    "2024/table13": """
Year | Number
1980 | 207,120
1990 | 122,070
2009 | 74,600
2020 | 11,840
2021 | 11,450
2022 | 25,520
2023 | 60,050
2024 | 100,060

Data File | File Extension
Refugees 2024 Data Tables | xlsx
""",
    "2024/table14": """
Region of nationality | 2022 | 2023 | 2024
Total | 25,520 | 60,050 | 100,060
Africa | 11,410 | 24,530 | 34,100
Asia | 9,470 | 26,890 | 37,970
Unknown | 20 | 60 | 50

Country of nationality | 2022 | 2023 | 2024
Total | 25,520 | 60,050 | 100,060
Afghanistan | 1,620 | 6,590 | 14,680
China, People's Republic | 10 | 20 | 10
Ecuador | 10 | 60 | 230
Guatemala | 1,080 | 1,760 | 5,030
Haiti | 0 | 30 | 260
Venezuela | 160 | 1,370 | 11,350
All other countries[1] | 30 | 40 | 110
Unknown[2] | 20 | 60 | 50

Data File | File Extension
Refugees 2024 Data Tables | xlsx
""",
    "2024/table16": """
Year | Total | Affirmative | Defensive
1990 | 8,470 | 5,670 | 2,800
2009 | 22,300 | 12,000 | 10,300
2020 | 30,680 | 16,080 | 14,600
2021 | 16,450 | 9,030 | 7,410
2022 | 35,160 | 12,620 | 22,540
2023 | 51,550 | 19,420 | 32,140
2024 | 68,170 | 35,840 | 32,330

Data File | File Extension
Asylees 2024 Data Tables | xlsx
""",
    "2024/table17": """
Region of nationality | 2022 | 2023 | 2024
Total | 12,620 | 19,420 | 35,840
Africa | 2,480 | 1,340 | 3,100
Asia | 5,110 | 15,850 | 29,990
Unknown | 70 | 40 | 100

Country of nationality | 2022 | 2023 | 2024
Total | 12,620 | 19,420 | 35,840
Afghanistan | 1,130 | 12,220 | 25,410
China, People's Republic | 1,460 | 1,320 | 1,560
Ecuador | 30 | 10 | 20
Guatemala | 280 | 170 | 120
Haiti | 180 | 90 | 80
Mexico | 280 | 100 | 110
Soviet Union (former)[2] | X | X | X
Venezuela | 2,110 | 760 | 1,030
All other countries[3] | 80 | 50 | 60
Unknown[4] | 70 | 40 | 100

Data File | File Extension
Asylees 2024 Data Tables | xlsx
""",
    "2024/table19": """
Region of nationality | 2022 | 2023 | 2024
Total | 22,540 | 32,140 | 32,330
Africa | 2,030 | 2,790 | 3,290
Asia | 8,310 | 10,260 | 9,830
Unknown | 230 | 260 | 180

Country of nationality | 2022 | 2023 | 2024
Total | 22,540 | 32,140 | 32,330
Afghanistan | 60 | 140 | 510
China, People's Republic | 3,060 | 3,510 | 2,970
Ecuador | 760 | 1,010 | 650
Guatemala | 2,000 | 2,370 | 1,610
Haiti | 120 | 220 | 80
Mexico | 680 | 780 | 760
Venezuela | 1,460 | 2,950 | 2,680
All other countries[1] | 100 | 150 | 110
Unknown[2] | 230 | 260 | 180

Data File | File Extension
Asylees 2024 Data Tables | xlsx
""",
    "2023/table39": """
Year | Administrative Returns[1] | Enforcement Returns[2] | Removals[3] | Expulsions[4] | Total removals and returns[5] | Total enforcement repatriations[6] | Total repatriations[7]
1892 | NA | NA | 2,800 | X | 2,800 | 2,800 | 2,800
1976 | NA | 955,370 | 38,470 | X | 993,850 | 993,850 | 993,850
1980 | NA | 719,210 | 18,010 | X | 737,220 | 737,220 | 737,220
1990 | NA | 1,022,530 | 30,040 | X | 1,052,570 | 1,052,570 | 1,052,570
2009 | 59,410 | 523,150 | 379,740 | X | 962,300 | 902,890 | 962,300
2020 | 113,430 | 53,390 | 234,510 | 206,790 | 401,330 | 494,690 | 608,120
2021 | 128,020 | 49,700 | 85,450 | 1,071,070 | 263,160 | 1,206,220 | 1,334,240
2022 | 179,840 | 80,960 | 103,840 | 1,103,970 | 364,640 | 1,288,760 | 1,468,600
2023 | 154,480 | 289,070 | 183,360 | 579,080 | 626,910 | 1,051,510 | 1,205,990

Data File | File Extension
Immigration Enforcement Actions 2023 Data Tables | xlsx
""",
    "2023/table40": """
Region of nationality | 2021 | 2022 | 2023
Total | 128,020 | 179,840 | 154,480
Africa | 1,420 | 4,620 | 4,000
Asia | 94,060 | 109,250 | 91,640
Unknown | 60 | 180 | 70

Country of nationality | 2021 | 2022 | 2023
Total | 128,020 | 179,840 | 154,480
Afghanistan | 40 | 90 | 70
China, People's Republic | 20,820 | 19,550 | 12,140
Ecuador | 10 | 60 | 90
Guatemala | 30 | 60 | 40
Haiti | 20 | 130 | 230
Korea, South | 2,210 | 3,070 | 3,070
Mexico | 5,210 | 7,690 | 7,750
Venezuela | 170 | 300 | 490
All other countries[1] | 30 | 110 | 80
Unknown | 60 | 180 | 70

Data File | File Extension
Immigration Enforcement Actions 2023 Data Tables | xlsx
""",
    "2023/table41": """
Region of nationality | 2021 | 2022 | 2023
Total | 49,700 | 80,960 | 289,070
Africa | 360 | 1,190 | 12,710
Asia | 3,050 | 7,840 | 45,270
Unknown | 30 | 20 | 80

Country of nationality | 2021 | 2022 | 2023
Total | 49,700 | 80,960 | 289,070
Afghanistan | 10 | 80 | 370
China, People's Republic | 300 | 1,850 | 9,540
Ecuador | 230 | 190 | 350
Guatemala | 760 | 520 | 3,340
Haiti | 70 | 60 | 330
Korea, South | 580 | 710 | 3,330
Mexico | 31,000 | 42,220 | 150,550
Venezuela | 180 | 200 | 4,200
All other countries[1] | 10 | 20 | 80
Unknown | 30 | 20 | 80

Data File | File Extension
Immigration Enforcement Actions 2023 Data Tables | xlsx
""",
    "2023/table42": """
Criminal status | 2021 | 2022 | 2023
Total | 85,450 | 103,840 | 183,360
Criminal removals | 39,370 | 39,720 | 59,590

Region of nationality | 2021 | 2022 | 2023
Total | 85,450 | 103,840 | 183,360
Africa | 1,010 | 760 | 1,270
Asia | 2,470 | 2,780 | 3,940
Unknown | 20 | 20 | 20

Region of nationality | 2021 | 2022 | 2023
Total | 39,370 | 39,720 | 59,590
Africa | 420 | 210 | 270
Asia | 430 | 330 | 410
Unknown | 0 | 10 | 10

Region of nationality | 2021 | 2022 | 2023
Total | 46,080 | 64,120 | 123,770
Africa | 590 | 550 | 990
Asia | 2,040 | 2,440 | 3,530
Unknown | 10 | 10 | 10

Country of nationality | 2021 | 2022 | 2023
Total | 85,450 | 103,840 | 183,360
Afghanistan | 10 | 10 | 40
China, People's Republic | 190 | 260 | 650
Ecuador | 1,870 | 1,860 | 5,830
Guatemala | 7,740 | 6,830 | 20,200
Haiti | 400 | 1,540 | 740
Korea, South | 80 | 50 | 70
Mexico | 50,000 | 57,150 | 88,650
Venezuela | 770 | 490 | 1,100
All other countries[2] | 40 | 50 | 60
Unknown | 20 | 20 | 20

Country of nationality | 2021 | 2022 | 2023
Total | 39,370 | 39,720 | 59,590
Afghanistan | 10 | 0 | 0
China, People's Republic | 30 | 50 | 50
Ecuador | 290 | 320 | 490
Guatemala | 3,910 | 3,010 | 5,230
Haiti | 150 | 110 | 150
Korea, South | 30 | 20 | 30
Mexico | 26,500 | 27,820 | 40,010
Venezuela | 70 | 20 | 150
All other countries[4] | 10 | 10 | 10
Unknown | 0 | 10 | 10

Country of nationality | 2021 | 2022 | 2023
Total | 46,080 | 64,120 | 123,770
Afghanistan | 10 | 10 | 40
China, People's Republic | 170 | 210 | 600
Ecuador | 1,580 | 1,540 | 5,340
Guatemala | 3,830 | 3,810 | 14,970
Haiti | 250 | 1,440 | 590
Korea, South | 50 | 30 | 50
Mexico | 23,500 | 29,330 | 48,640
Venezuela | 710 | 470 | 940
All other countries[6] | 30 | 50 | 50
Unknown | 10 | 10 | 10

Data File | File Extension
Immigration Enforcement Actions 2023 Data Tables | xlsx
""",
}
# Sheet of the workbook -> its headings, and some rows of fiscal 2023 to 2025.
SHEETS = {
    "Annual Repatriations": """
Fiscal Year | Quantity
2023 | 1199910
2024 | 777580
2025 | 111010
""",
    "Annual Repatriation Type": """
Fiscal Year | Repatriation Type | Quantity
2023 | Administrative Returns | 154470
2023 | Enforcement Returns | 288820
2023 | Removals | 177540
2023 | Title 42 Expulsions | 579080
2024 | Administrative Returns | 92310
2024 | Enforcement Returns | 355290
2024 | Removals | 329990
2025 | Administrative Returns | 14310
2025 | Enforcement Returns | 35070
2025 | Removals | 61630
""",
    "Annual Citizenship": """
Fiscal Year | Citizenship | Quantity
2023 | Ecuador | 20690
2023 | Haiti | 1650
2023 | Mexico | 590840
2024 | Ecuador | 13610
2024 | Haiti | 1560
2024 | Mexico | 305060
2025 | Ecuador | 1880
2025 | Haiti | 260
2025 | Mexico | 43010
""",
    "Annual Type & Citp": """
Fiscal Year | Repatriation Type | Citizenship | Quantity
2023 | Administrative Returns | Ecuador | 90
2023 | Administrative Returns | Haiti | 230
2023 | Administrative Returns | Mexico | 7750
2023 | Enforcement Returns | Ecuador | 350
2023 | Enforcement Returns | Haiti | 330
2023 | Enforcement Returns | Mexico | 150490
2023 | Removals | Ecuador | 5830
2023 | Removals | Haiti | 740
2023 | Removals | Mexico | 82920
2023 | Title 42 Expulsions | Ecuador | 14430
2023 | Title 42 Expulsions | Haiti | 350
2023 | Title 42 Expulsions | Mexico | 349680
2024 | Administrative Returns | Haiti | 150
2024 | Administrative Returns | Mexico | 90
2024 | Enforcement Returns | Ecuador | 500
2024 | Enforcement Returns | Haiti | 590
2024 | Enforcement Returns | Mexico | 164850
2024 | Removals | Ecuador | 13110
2024 | Removals | Haiti | 820
2024 | Removals | Mexico | 140130
2025 | Administrative Returns | Haiti | 30
2025 | Administrative Returns | Mexico | 20
2025 | Enforcement Returns | Ecuador | 70
2025 | Enforcement Returns | Haiti | 70
2025 | Enforcement Returns | Mexico | 7000
2025 | Removals | Ecuador | 1820
2025 | Removals | Haiti | 160
2025 | Removals | Mexico | 35990
""",
    "Monthly Repatriations": """
Fiscal Year | Month | Quantity
2023 | 01 October | 122550
2023 | 02 November | 108100
2023 | 03 December | 94290
2023 | 04 January | 109860
2023 | 05 February | 114530
2023 | 06 March | 134240
2023 | 07 April | 125750
2023 | 08 May | 96870
2023 | 09 June | 72420
2023 | 10 July | 71480
2023 | 11 August | 82090
2023 | 12 September | 67720
2024 | 01 October | 75130
2024 | 02 November | 70260
2024 | 03 December | 65480
2024 | 04 January | 69600
2024 | 05 February | 69880
2024 | 06 March | 74360
2024 | 07 April | 71930
2024 | 08 May | 69220
2024 | 09 June | 55670
2024 | 10 July | 54120
2024 | 11 August | 54460
2024 | 12 September | 47490
2025 | 01 October | 62040
2025 | 02 November | 48970
""",
    "Monthly Repatriation Type": """
Fiscal Year | Month | Repatriation Type | Quantity
2023 | 01 October | Administrative Returns | 16270
2023 | 01 October | Enforcement Returns | 9980
2023 | 01 October | Removals | 11200
2023 | 01 October | Title 42 Expulsions | 85100
2023 | 02 November | Administrative Returns | 15540
2023 | 02 November | Enforcement Returns | 8680
2023 | 02 November | Removals | 10450
2023 | 02 November | Title 42 Expulsions | 73440
2023 | 03 December | Administrative Returns | 15750
2023 | 03 December | Enforcement Returns | 13990
2023 | 03 December | Removals | 9130
2023 | 03 December | Title 42 Expulsions | 55420
2023 | 04 January | Administrative Returns | 14590
2023 | 04 January | Enforcement Returns | 15290
2023 | 04 January | Removals | 9940
2023 | 04 January | Title 42 Expulsions | 70050
2023 | 05 February | Administrative Returns | 12070
2023 | 05 February | Enforcement Returns | 11650
2023 | 05 February | Removals | 10680
2023 | 05 February | Title 42 Expulsions | 80130
2023 | 06 March | Administrative Returns | 12430
2023 | 06 March | Enforcement Returns | 14310
2023 | 06 March | Removals | 12510
2023 | 06 March | Title 42 Expulsions | 95000
2023 | 07 April | Administrative Returns | 10800
2023 | 07 April | Enforcement Returns | 15580
2023 | 07 April | Removals | 12160
2023 | 07 April | Title 42 Expulsions | 87210
2023 | 08 May | Administrative Returns | 11310
2023 | 08 May | Enforcement Returns | 35880
2023 | 08 May | Removals | 16940
2023 | 08 May | Title 42 Expulsions | 32740
2023 | 09 June | Administrative Returns | 10880
2023 | 09 June | Enforcement Returns | 40580
2023 | 09 June | Removals | 20960
2023 | 10 July | Administrative Returns | 11650
2023 | 10 July | Enforcement Returns | 40360
2023 | 10 July | Removals | 19470
2023 | 11 August | Administrative Returns | 12120
2023 | 11 August | Enforcement Returns | 44220
2023 | 11 August | Removals | 25750
2023 | 12 September | Administrative Returns | 11060
2023 | 12 September | Enforcement Returns | 38300
2023 | 12 September | Removals | 18360
2024 | 01 October | Administrative Returns | 9410
2024 | 01 October | Enforcement Returns | 37810
2024 | 01 October | Removals | 27900
2024 | 02 November | Administrative Returns | 8490
2024 | 02 November | Enforcement Returns | 34760
2024 | 02 November | Removals | 27000
2024 | 03 December | Administrative Returns | 8420
2024 | 03 December | Enforcement Returns | 32330
2024 | 03 December | Removals | 24730
2024 | 04 January | Administrative Returns | 8720
2024 | 04 January | Enforcement Returns | 32080
2024 | 04 January | Removals | 28790
2024 | 05 February | Administrative Returns | 6970
2024 | 05 February | Enforcement Returns | 34730
2024 | 05 February | Removals | 28180
2024 | 06 March | Administrative Returns | 7390
2024 | 06 March | Enforcement Returns | 36850
2024 | 06 March | Removals | 30120
2024 | 07 April | Administrative Returns | 7110
2024 | 07 April | Enforcement Returns | 34490
2024 | 07 April | Removals | 30340
2024 | 08 May | Administrative Returns | 7090
2024 | 08 May | Enforcement Returns | 29890
2024 | 08 May | Removals | 32240
2024 | 09 June | Administrative Returns | 6830
2024 | 09 June | Enforcement Returns | 21800
2024 | 09 June | Removals | 27030
2024 | 10 July | Administrative Returns | 7000
2024 | 10 July | Enforcement Returns | 19430
2024 | 10 July | Removals | 27690
2024 | 11 August | Administrative Returns | 7740
2024 | 11 August | Enforcement Returns | 21770
2024 | 11 August | Removals | 24940
2024 | 12 September | Administrative Returns | 7120
2024 | 12 September | Enforcement Returns | 19350
2024 | 12 September | Removals | 21020
2025 | 01 October | Administrative Returns | 7230
2025 | 01 October | Enforcement Returns | 18970
2025 | 01 October | Removals | 35840
2025 | 02 November | Administrative Returns | 7080
2025 | 02 November | Enforcement Returns | 16100
2025 | 02 November | Removals | 25800
""",
    "Monthly Citizenship": """
Fiscal Year | Month | Citizenship | Quantity
2024 | 01 October | Ecuador | 880
2024 | 01 October | Haiti | 180
2024 | 01 October | Mexico | 32520
2024 | 12 September | Ecuador | 1050
2024 | 12 September | Haiti | 140
2024 | 12 September | Mexico | 12620
2025 | 01 October | Ecuador | 1070
2025 | 01 October | Haiti | 200
2025 | 01 October | Mexico | 25700
2025 | 02 November | Ecuador | 810
2025 | 02 November | Haiti | 60
2025 | 02 November | Mexico | 17320
""",
    "Monthly Type & Citp": """
Fiscal Year | Month | Repatriation Type | Citizenship | Quantity
2024 | 01 October | Administrative Returns | Haiti | 50
2024 | 01 October | Administrative Returns | Mexico | 10
2024 | 01 October | Enforcement Returns | Ecuador | 50
2024 | 01 October | Enforcement Returns | Haiti | 30
2024 | 01 October | Enforcement Returns | Mexico | 22080
2024 | 01 October | Removals | Ecuador | 840
2024 | 01 October | Removals | Haiti | 100
2024 | 01 October | Removals | Mexico | 10430
2024 | 12 September | Administrative Returns | Haiti | 10
2024 | 12 September | Enforcement Returns | Ecuador | 20
2024 | 12 September | Enforcement Returns | Haiti | 40
2024 | 12 September | Enforcement Returns | Mexico | 3810
2024 | 12 September | Removals | Ecuador | 1030
2024 | 12 September | Removals | Haiti | 100
2024 | 12 September | Removals | Mexico | 8810
2025 | 01 October | Administrative Returns | Haiti | 20
2025 | 01 October | Administrative Returns | Mexico | 10
2025 | 01 October | Enforcement Returns | Ecuador | 40
2025 | 01 October | Enforcement Returns | Haiti | 40
2025 | 01 October | Enforcement Returns | Mexico | 3720
2025 | 01 October | Removals | Ecuador | 1030
2025 | 01 October | Removals | Haiti | 150
2025 | 01 October | Removals | Mexico | 21970
2025 | 02 November | Administrative Returns | Haiti | 10
2025 | 02 November | Administrative Returns | Mexico | 20
2025 | 02 November | Enforcement Returns | Ecuador | 30
2025 | 02 November | Enforcement Returns | Haiti | 30
2025 | 02 November | Enforcement Returns | Mexico | 3280
2025 | 02 November | Removals | Ecuador | 790
2025 | 02 November | Removals | Haiti | 20
2025 | 02 November | Removals | Mexico | 14020
""",
}

FOLDER = "/sites/default/files"
FILE = f"{FOLDER}/2025-01/KHSM%20Repatriations%20fy25m11.xlsx"
OLDER = f"{FOLDER}/2024-12/KHSM%20Repatriations%20fy24m09.xlsx"
METRICS = "https://ohss.dhs.gov/khsm/dhs-repatriations"
LINKS = f'<a href="{FILE}">November</a> <a href="{OLDER}">September</a>'.encode()


def _cell(text: str, tag: str) -> str:
    """With the link that a footnote has on the page."""
    name, mark, number = text.partition("[")
    note = f'<a href="#endnote"><sup>[{number}</sup></a>' if mark else ""
    return f"<{tag}>{name}{note}</{tag}>"


def page(text: str) -> bytes:
    tables = []
    for table in text.strip().split("\n\n"):
        head, *rows = [line.split(" | ") for line in table.splitlines()]
        body = "".join(
            f"<tr>{''.join(_cell(c, 'td') for c in row)}</tr>\n" for row in rows
        )
        tables.append(
            f"<table><thead><tr>{''.join(_cell(c, 'th') for c in head)}</tr></thead>"
            f"<tbody>{body}</tbody></table>"
        )
    return f"<html><h1>Table</h1>{''.join(tables)}</html>".encode()


def workbook(sheets: dict[str, str]) -> bytes:
    book = Workbook()
    for name, text in sheets.items():
        sheet = book.create_sheet(name)
        head, *rows = [line.split(" | ") for line in text.strip().splitlines()]
        # The real headings have line breaks.
        sheet.append([cell.replace(" ", "\n", 1) for cell in head])
        for row in rows:
            sheet.append([int(cell) if cell.isdecimal() else cell for cell in row])
    del book["Sheet"]
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


PAGES = {f"{YEARBOOK}/{name}": page(text) for name, text in TABLES.items()}
PAGES[METRICS] = LINKS
PAGES[f"https://ohss.dhs.gov{FILE}"] = workbook(SHEETS)
