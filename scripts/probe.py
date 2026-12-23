import io, zipfile, re, urllib.request, sys
UA="unitedstats-mcp (+https://github.com/laboratoriolide/unitedstats-mcp)"
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=90) as r:
            b=r.read(); print("\n#####",r.status,len(b),r.headers.get("Last-Modified"),r.headers.get("Content-Type"),u); return b
    except Exception as e:
        print("\n##### FAIL",u,repr(e)[:200]); return None
import openpyxl
def xl(b,n,grep=None):
    wb=openpyxl.load_workbook(io.BytesIO(b),data_only=True)
    for ws in wb:
        print("sheet",ws.title,ws.dimensions,"merged",len(ws.merged_cells.ranges))
        for i,row in enumerate(ws.iter_rows(),1):
            v=[c.value for c in row]
            if i<=n or (grep and any(grep in str(x) for x in v)): print(i,v)
F="https://www.census.gov/foreign-trade/balance/"
b=get(F+"country.xlsx"); b and xl(b,4,"Ecuador")
S="https://www2.census.gov/programs-surveys/acs/summary_file/"
for y in (2025,2024,2023,2022,2021,2019):
    D=f"{S}{y}/table-based-SF/"
    for t in ("b19013","b03001"):
        b=get(f"{D}data/1YRData/acsdt1y{y}-{t}.dat")
        if b:
            L=b.decode("utf-8","replace").splitlines(); print(len(L)); [print(l[:400]) for l in L[:4]]
            if y==2025: print([l for l in L if "|-" in l][:3], [l for l in L if "||" in l][:3])
    for p in ("documentation/",f"documentation/Geos{y}1YR.txt",f"documentation/ACS{y}1YR_Table_Shells.txt",f"documentation/ACS{y}5YR_Table_Shells.txt",f"documentation/Geos{y}5YR.txt"):
        if y<2024 and p=="documentation/": continue
        b=get(D+p)
        if b:
            L=b.decode("utf-8","replace").splitlines()
            if p.endswith("/"): print(re.findall(r'href="([^"?/][^"]*)"',"\n".join(L)))
            else: print(len(L)); [print(l[:500]) for l in L[:4]]; [print(l) for l in L if re.search(r"B19013\||B19013_|B03001_0(01|2)",l)][:25] if y==2025 else 0; [print(l[:300]) for l in L if l.startswith("0400000US06") or "|0500000US06037|" in "|"+l or l.startswith("0500000US06037")][:3]
b=get(S+"2024/table-based-SF/data/5YRData/"); b and print(re.findall(r'href="([^"?/][^"]*)"',b.decode())[:8])
b=get(S); b and print(re.findall(r'href="([^"?/][^"]*)"',b.decode()))
R="https://www2.census.gov/programs-surveys/demo/tables/p60/"
for r in ("289/","286/"):
    b=get(R+r); b and print(re.findall(r'href="([^"?]*)"',b.decode()))
for i in range(1,9):
    b=get(f"{R}289/table{i}.xlsx"); b and xl(b,40 if i==1 else 12)
for i in "1234567":
    b=get(f"{R}289/tableA{i}.xlsx"); b and xl(b,14)
b=get("https://www.census.gov/library/publications/2026/demo/p60-289.html"); b and print(sorted(set(re.findall(r'href="([^"]*(?:xlsx|xls|pdf))"',b.decode()))))
b=get(F+"c3310.html")
if b: t=re.sub(r"<[^>]+>"," ",b.decode()); t=re.sub(r"\s+"," ",t); i=t.find("Month"); print(t[i-600:i+1500]); print(t[-2500:])
