import io, re, urllib.request, time, collections
import openpyxl
UA="unitedstats-mcp (+https://github.com/laboratoriolide/unitedstats-mcp)"
def get(u,h={},m="GET",n=None):
    t=time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA,**h},method=m),timeout=180) as r:
            b=r.read(n) if n else r.read(); print("\n#####",r.status,len(b),dict(r.headers).get("Content-Length"),r.headers.get("Content-Encoding"),r.headers.get("Accept-Ranges"),round(time.time()-t,1),u); return b
    except Exception as e: print("\n##### FAIL",u,repr(e)[:200])
b=get("https://www.census.gov/foreign-trade/balance/country.xlsx")
t=time.time(); wb=openpyxl.load_workbook(io.BytesIO(b),read_only=True); rows=list(wb.worksheets[0].iter_rows(min_row=2,values_only=True)); print("parse",time.time()-t,len(rows))
by=collections.defaultdict(list)
for r in rows: by[(r[1],r[2])].append(r[0])
for k,v in by.items(): print(k,min(map(str,v)),max(map(str,v)),len(v))
for r in rows:
    if str(r[0])=="2026" and (r[1]<"0100" or r[2] in("Canada","Tuvalu","Cuba")): print(r)
print("types",collections.Counter(type(x).__name__ for r in rows for x in r))
print("dups",[k for k,n in collections.Counter((r[0],r[1]) for r in rows).items() if n>1][:20])
print("zeros mid", [r for r in rows if r[2]=="Tuvalu"][-3:])
P="https://www2.census.gov/programs-surveys/demo/tables/p60/289/"
for i in range(1,13):
    b=get(f"{P}table{i}.xlsx")
    ws=openpyxl.load_workbook(io.BytesIO(b),rich_text=True).worksheets[0]
    print(ws.dimensions,[str(m) for m in ws.merged_cells.ranges][:60])
    fm=collections.Counter(c.number_format for r in ws.iter_rows() for c in r if c.value is not None); print(fm)
    R=list(ws.iter_rows())
    for k,r in enumerate(R,1):
        if k in range(4,12) or k>len(R)-(22 if i<3 else 10): print(k,[ (c.value if not isinstance(c.value,(int,float)) else (c.value,c.number_format)) for c in r if c.value is not None])
    if i in (2,): print([ (k,str(r[0].value)) for k,r in enumerate(R,1) if r[0].value is not None and r[1].value is None])
S="https://www2.census.gov/programs-surveys/acs/summary_file/"
G=S+"2024/table-based-SF/documentation/Geos20245YR.txt"
get(G,{"Accept-Encoding":"gzip"},"HEAD"); g=get(G)
t=time.time(); c=collections.Counter(); first={}
for i,l in enumerate(g.split(b"\n")):
    p=l.split(b"|")
    if len(p)>5: c[(p[2],p[3]==b"00")]+=1; first.setdefault(p[2],i)
print(time.time()-t,sorted(c.items(),key=str)); print(sorted(first.items(),key=lambda x:x[1]))
c=collections.Counter(l.split(b"|")[2]+l.split(b"|")[3] for l in get(S+"2025/table-based-SF/documentation/Geos20251YR.txt").split(b"\n") if b"|" in l); print(c)
for t in ("b19013","b03001","b01001","b01003","b17001","c17002"):
    get(S+f"2024/table-based-SF/data/5YRData/acsdt5y2024-{t}.dat",m="GET")
for y in (2020,2021):
    get(S+f"{y}/table-based-SF/data/5YRData/acsdt5y{y}-b19013.dat",n=200); get(S+f"{y}/table-based-SF/data/1YRData/acsdt1y{y}-b19013.dat",n=200)
r=get(S+"2024/table-based-SF/documentation/README.txt"); r and print(r.decode()[:6000])
sh=get(S+"2025/table-based-SF/documentation/ACS20251YR_Table_Shells.txt").decode().splitlines()
print(collections.Counter(l.split("|")[-1] for l in sh)); print([l for l in sh if l.split("|")[-1] not in("int",)][:8]); print(len({l.split("|")[0] for l in sh}), [l for l in sh if '"' in l][:3])
for u in ("https://www.census.gov/programs-surveys/acs/technical-documentation/code-lists.html","https://www.census.gov/data/developers/data-sets/acs-1year/notes-on-acs-estimate-and-annotation-values.html","https://www.census.gov/programs-surveys/acs/guidance/statistical-testing-tool.html"):
    b=get(u)
    if b: x=re.sub(r"\s+"," ",re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>"," ",b.decode())); i=max(x.find("555555555"),0) or x.find("statistical test"); print(x[max(0,i-3000):i+2500])
