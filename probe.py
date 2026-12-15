"""One round of checks for status.useland.dev's data: each monitor once, appended to data/history/<id>.csv
(unix time, HTTP status, milliseconds, 1 if healthy, land's own answer time in microseconds from its
Server-Timing header or -1), then data/summary.json rebuilt from the whole history.
A monitor is healthy when it answers with its expected status (and, if set, its body contains the expected text)
within 15 s. Run from outside land's own machines, so an outage of land's host is seen."""
import json, os, re, ssl, time, urllib.request, urllib.error

D = "data"
MON = json.load(open("monitors.json"))
os.makedirs(f"{D}/history", exist_ok=True)
now = int(time.time())

def installer_version():
    # the version the installer hands out today, so the download check follows each release instead of pinning one
    with urllib.request.urlopen("https://useland.dev/install", timeout=15) as r:
        return re.search(r'LAND_VERSION:-([0-9.]+)', r.read().decode()).group(1)

for m in MON:
    if "{version}" in m["url"]:
        try:
            m["url"] = m["url"].replace("{version}", installer_version())
        except Exception:
            pass  # the URL keeps its placeholder and the check fails, which is the truth: no installable version

# built once, outside the timing: loading the certificate store is the probe's own cost, not the service's
TLS = ssl.create_default_context()

def land_ms(headers):
    # land's own answer time from its Server-Timing header ("land;dur=0.52"), in microseconds; -1 when absent
    m = re.search(r"land;dur=([0-9.]+)", headers.get("Server-Timing", "") if headers else "")
    return int(float(m.group(1)) * 1000) if m else -1

def check(m):
    req = urllib.request.Request(m["url"], method=m.get("method", "GET"), headers={"User-Agent": "useland-status/1"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15, context=TLS) as r:
            code, body, hdrs = r.status, (r.read(65536) if m.get("contains") else b""), r.headers
    except urllib.error.HTTPError as e:
        code, body, hdrs = e.code, b"", e.headers
    except Exception:
        return 0, int((time.perf_counter() - t0) * 1000), False, -1
    ms = int((time.perf_counter() - t0) * 1000)
    ok = code == m["expect"] and (not m.get("contains") or m["contains"].encode() in body)
    return code, ms, ok, land_ms(hdrs)

def last_ok(i):
    try:
        lines = [l for l in open(f"{D}/history/{i}.csv") if l.strip()]
        return lines[-1].strip().endswith(",1") if lines else True
    except FileNotFoundError:
        return True

newly_down = []
for m in MON:
    was_up = last_ok(m["id"])
    code, ms, ok, us = check(m)
    if not ok:  # one retry after 20 s, so a single dropped packet is not an outage
        time.sleep(20)
        code, ms, ok, us = check(m)
    with open(f"{D}/history/{m['id']}.csv", "a") as f:
        f.write(f"{now},{code},{ms},{int(ok)},{us}\n")
    if was_up and not ok:
        newly_down.append(f"{m['name']}: {m['url']} answered {code or 'nothing'} (expected {m['expect']})")

def rows(i):
    try:
        return [tuple(int(x) for x in l.split(",")) for l in open(f"{D}/history/{i}.csv") if l.strip()]
    except FileNotFoundError:
        return []

def med(xs):
    return sorted(xs)[len(xs) // 2] if xs else None

def pct(rs):
    return None if not rs else round(100 * sum(r[3] for r in rs) / len(rs), 3)

day = 86400
today0 = now - now % day
out = {"updated": now, "monitors": []}
for m in MON:
    rs = rows(m["id"])
    days = []
    for k in range(89, -1, -1):
        s = today0 - k * day
        b = [r for r in rs if s <= r[0] < s + day]
        days.append({"day": s, "checks": len(b), "up": sum(r[3] for r in b)})
    last = rs[-1] if rs else None
    out["monitors"].append({
        "id": m["id"], "name": m["name"], "url": m["url"],
        "since": rs[0][0] if rs else None, "checks": len(rs),
        "up_now": bool(last and last[3]), "last_ms": last[2] if last else None,
        "last_land_us": last[4] if last and len(last) > 4 and last[4] >= 0 else None, "last_code": last[1] if last else None,
        "uptime_24h": pct([r for r in rs if r[0] >= now - day]),
        "uptime_7d": pct([r for r in rs if r[0] >= now - 7 * day]),
        "uptime_30d": pct([r for r in rs if r[0] >= now - 30 * day]),
        "uptime_all": pct(rs), "days": days,
        "land_us_p50_24h": med([r[4] for r in rs if r[0] >= now - day and len(r) > 4 and r[4] >= 0]),
    })
json.dump(out, open(f"{D}/summary.json", "w"), separators=(",", ":"))
# a check that just went from up to down fails the job once (the workflow reads this after saving the data), so
# GitHub emails a failed run on the first red check instead of every 5 minutes while it stays red
open("newly-down.txt", "w").write("".join(l + "\n" for l in newly_down))
print(json.dumps([[m["id"], m["up_now"], m["last_code"], m["last_ms"]] for m in out["monitors"]]))
