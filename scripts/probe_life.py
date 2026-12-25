"""Temporary: print the layout of CDC's public life expectancy files."""
import io, re, urllib.request
from urllib.parse import urljoin
import openpyxl
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "unitedstats-check"}), timeout=60) as r:
            return r.read()
    except Exception as e:
        print("ERR", u, e); return b""
def listing(u):
    names = [n.rsplit("/", 1)[-1] for n in re.findall(r'(?i)<a href="([^"]+)"', get(u).decode("utf8", "replace"))]
    print("DIR", u, len(names), names[:22], names[-4:])
def show(u, head=5, tail=3):
    b = get(u)
    if not b: return
    for ws in openpyxl.load_workbook(io.BytesIO(b), data_only=True):
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        print("XLSX", u, ws.title, len(rows))
        for r in rows[:head] + ["..."] + rows[-tail:]: print("   ", r)
P = "https://ftp.cdc.gov/pub/Health_Statistics/NCHS/Publications/NVSR/"
q = "https://data.cdc.gov/resource/"
for u in ("w9j2-ggv5.json?$where=race='All Races' and year in('1900','1901','2017','2018')", "w9j2-ggv5.json?$select=race,sex,min(year),max(year),count(average_life_expectancy),count(*)&$group=race,sex",
  "a5a8-jsrq.json?$limit=4", "ncvk-7amm.json?$limit=4","ss2j-8ajj.json?$limit=4","it4f-frdc.json?$limit=4"):
    print(u, get(q + u.replace(" ", "%20")).decode())
for d in ("70-01","70-18","70-19","71-01","71-02","72-12","73-07","74-02","74-06","75-05"):
    listing(P + d + "/")
N = "https://ftp.cdc.gov/pub/Health_Statistics/NCHS/nvss/life-expectancy/"
for d in ("", "2024-state-tables/", "2023-state-tables/"): listing(N + d)
show(P + "75-1/Table.xlsx", 12)
for t in ("Table01","Table02","Table03"): show(P + f"75-05/{t}.xlsx")
show(N + "2024-state-tables/AK1.xlsx"); show(N + "2024-state-tables/AK4.xlsx")
for y in ("2024","2023","index_2022"):
    u = f"https://www.cdc.gov/nchs/data-visualization/state-life-expectancy/{y}.htm"
    t = get(u).decode("utf8","replace")
    refs = sorted(set(re.findall(r'[\w/.:\-]+\.(?:json|csv|xlsx)', t)))
    print("PAGE", u, len(t), refs)
    for r in refs:
        full = urljoin(u, r); b = get(full).decode("utf8","replace")
        print("REF", full, len(b), b[:700].replace("\n","\\n"))
        for s in sorted(set(re.findall(r'[\w/.:\-]+\.csv', b))):
            f2 = urljoin(full, s); c = get(f2).decode("utf8","replace")
            print("CSV", f2, len(c), c[:900], "....", c[-300:])
print(get("https://ftp.cdc.gov/robots.txt")[:300], get("https://www.cdc.gov/robots.txt")[:1500])
