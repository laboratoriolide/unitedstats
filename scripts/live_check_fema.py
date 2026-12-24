import json,urllib.request,time
from collections import Counter,defaultdict
A={"User-Agent":"unitedstats-mcp (+https://github.com/laboratoriolide/unitedstats-mcp)"}
D={}
for e in("FemaWebDisasterDeclarations","FemaWebDisasterSummaries"):
    u=f"https://www.fema.gov/api/open/v1/{e}?$top=10000&$count=true".replace("$","%24")
    t=time.time();r=urllib.request.urlopen(urllib.request.Request(u,headers=A),timeout=120);b=r.read()
    j=json.loads(b);D[e]=j[e];print(e,r.status,len(b),round(time.time()-t,1),json.dumps(j["metadata"]))
    R=j[e];print("rows",len(R),"unique",len({x["disasterNumber"] for x in R}))
    for k in R[0]:
        v=[x.get(k) for x in R]; n=sum(a is None for a in v)
        print(k,Counter(type(a).__name__ for a in v),"min/max",min((a for a in v if a is not None),default=None),max((a for a in v if a is not None),default=None))
    print(json.dumps(R[-2:]))
d,s=D.values()
for k in("declarationType","incidentType","stateName","stateCode","region"):print(k,Counter(repr(x[k]) for x in d))
N={x["disasterNumber"]:x for x in d}
print("orphans",[x for x in s if x["disasterNumber"] not in N][:20])
c=Counter(x["disasterNumber"] for x in d);print("dups",[x for x in d if c[x["disasterNumber"]]>1][:6])
c=Counter(x["disasterNumber"] for x in s);print("dups",[x for x in s if c[x["disasterNumber"]]>1][:6])
S={x["disasterNumber"]:x for x in s}
F=["totalNumberIaApproved","totalAmountIhpApproved","totalAmountHaApproved","totalAmountOnaApproved","totalObligatedAmountPa","totalObligatedAmountHmgp"]
Y=defaultdict(lambda:defaultdict(float));C=defaultdict(Counter)
for x in d:
    y=x["declarationDate"][:4];C[y][x["declarationType"]]+=1;C[y]["has"]+=x["disasterNumber"] in S
    for f in F:
        v=S.get(x["disasterNumber"],{}).get(f)
        if v is not None:Y[y][f]+=float(v);C[y][f]+=1
for y in sorted(C):print(y,dict(C[y]),{k:round(v) for k,v in Y[y].items()})
for n in(1603,4827,4332,4339,4337,1577,4673):print(json.dumps(N.get(n)),json.dumps(S.get(n)))
print([ (x["stateCode"],x["stateName"]) for x in d if x["stateName"]!=x["stateName"].strip()][:5])
print("SAMPLE",json.dumps([S.get(n) for n in(1,91,3000,5000,2000)]),json.dumps([N.get(n) for n in(1,91,3000,5000,2000)]))
