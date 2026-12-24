"""Ask each DHS address once, with the project's own user agent, if robots.txt allows."""
import collections, csv, io, re, time, urllib.error, urllib.request
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

UA = "unitedstats-mcp (+https://github.com/laboratoriolide/unitedstats-mcp)"
RULES = {}

def fetch(url):
    time.sleep(2)
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60)
        body = r.read()
        print("\n=====", r.status, url, r.headers.get("content-type"), r.headers.get("last-modified"), len(body))
        return body.decode("utf-8-sig", "replace")
    except urllib.error.HTTPError as e:
        print("\n===== HTTP", e.code, url, e.read()[:300])
    except Exception as e:
        print("\n===== FAIL", url, repr(e))
    return ""

def get(url):
    host = urlsplit(url).netloc
    if host not in RULES or not RULES[host].can_fetch(UA, url):
        print("\n===== SKIPPED (robots.txt missing or disallows)", url)
        return ""
    return fetch(url)

for h in ("ohss.dhs.gov", "www.cbp.gov"):
    text = fetch(f"https://{h}/robots.txt")
    print(text[:3000])
    if text:
        RULES[h] = RobotFileParser()
        RULES[h].parse(text.splitlines())

y = "https://ohss.dhs.gov/topics/immigration/yearbook/2024"
print(sorted(set(re.findall(r'href="([^"]*(?:yearbook|files)[^"]*)"', get(y)))))
for t in ("table3", "table22", "table10"):
    body = get(f"{y}/{t}")
    i = body.find("<table")
    if i < 0:
        print("no table", body[:500])
        continue
    print(body[max(i - 600, 0): i + 2500])
    for name in ("Ecuador", "Korea", "Total", "Unknown"):
        for m in list(re.finditer(name, body[i:]))[:2]:
            print("--", name, body[i + m.start() - 80: i + m.start() + 700])
    j = body.find("</table>")
    print("-- END", body[j - 300: j + 2500])

p = "https://www.cbp.gov/document/stats/nationwide-encounters"
page = get(p)
links = re.findall(r'href="([^"]+\.(?:csv|pdf|xlsx))"', page)
print(links)
print(re.findall(r"Last Modified:.{0,80}", page))
for u in [urljoin(p, x) for x in links if x.endswith(".csv") and "aor" in x][:3]:
    text = get(u)
    print(text[:600])
    rows = list(csv.DictReader(io.StringIO(text)))
    if rows:
        for c in rows[0]:
            n = collections.Counter(r[c] for r in rows)
            print(c, len(n), n.most_common(40))
        e = collections.Counter()
        for r in rows:
            if "ECUADOR" in str(r.get("Citizenship")):
                e[r["Fiscal Year"], r["Land Border Region"]] += int(r["Encounter Count"])
        print(e)
