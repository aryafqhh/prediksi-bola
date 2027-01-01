import os, json, time, math, datetime as dt
import requests

API = "https://api.football-data.org/v4"
COMPS = ["PL", "ELC", "PD", "SA", "BL1", "FL1", "PPL", "DED", "CL"]
PAUSE = 7
WIB = dt.timezone(dt.timedelta(hours=7))
BAND = (0.55, 0.72)


def load_key():
    k = os.getenv("FOOTBALL_DATA_KEY")
    if k:
        return k
    if os.path.exists(".env"):
        for line in open(".env", encoding="utf-8"):
            if line.startswith("FOOTBALL_DATA_KEY="):
                return line.split("=", 1)[1].strip()
    raise SystemExit("Isi FOOTBALL_DATA_KEY dulu di file .env")


HEAD = {"X-Auth-Token": load_key()}


def get(path, params=None):
    for _ in range(2):
        r = requests.get(API + path, headers=HEAD, params=params, timeout=30)
        if r.status_code == 429:
            time.sleep(30)
            continue
        break
    r.raise_for_status()
    time.sleep(PAUSE)
    return r.json()


def pois(l, k):
    return math.exp(-l) * l**k / math.factorial(k)


def strengths(table):
    rows = [t for t in table if t["playedGames"] > 0]
    played = sum(t["playedGames"] for t in rows)
    if played == 0:
        return None, {}
    avg = sum(t["goalsFor"] for t in rows) / played
    out = {}
    for t in rows:
        pg = t["playedGames"]
        w = pg / (pg + 5)
        att = 1 + w * ((t["goalsFor"] / pg) / avg - 1)
        dfn = 1 + w * ((t["goalsAgainst"] / pg) / avg - 1)
        out[t["team"]["id"]] = (att, dfn)
    return avg, out


def halves(L):
    return [L] if (L * 2) == int(L * 2) else [L - 0.25, L + 0.25]


def sg(x):
    return 1 if x > 0 else (0 if x == 0 else -1)


def vfun(spec):
    k = spec[0]
    if k == "1x2":
        s = spec[1]
        return lambda h, a: 1 if ((s == "1" and h > a) or (s == "X" and h == a)
                                  or (s == "2" and a > h)) else -1
    if k == "dc":
        s = spec[1]
        def f(h, a):
            ok = (h >= a) if s == "1X" else ((a >= h) if s == "X2" else (h != a))
            return 1 if ok else -1
        return f
    if k == "tot":
        side, L = spec[1], spec[2]
        hv = halves(L)
        def f(h, a):
            t = h + a
            return sum(sg(t - x if side == "over" else x - t) for x in hv) / len(hv)
        return f
    if k == "btts":
        return lambda h, a: 1 if ((h > 0 and a > 0) == bool(spec[1])) else -1
    if k == "ah":
        side, L = spec[1], spec[2]
        hv = halves(L)
        def f(h, a):
            d = h - a if side == "1" else a - h
            return sum(sg(d + x) for x in hv) / len(hv)
        return f
    if k == "combo":
        side, ou, L = spec[1], spec[2], spec[3]
        def f(h, a):
            t = h + a
            r = (h > a) if side == "1" else ((a > h) if side == "2" else h == a)
            tt = t > L if ou == "over" else t < L
            return 1 if (r and tt) else -1
        return f
    return None


def sgn(x):
    return "0" if x == 0 else f"{x:+g}"


def group(spec):
    k = spec[0]
    if k == "1x2": return "1X2"
    if k == "dc": return "Double Chance"
    if k == "btts": return "BTTS"
    if k == "ah": return "Handicap Asia"
    if k == "next": return "Gol Berikutnya"
    if k == "combo": return "Seri + Total" if spec[1] == "X" else "Hasil + Total"
    return "Total" if (spec[2] * 2) % 2 == 1 else "Total Asia"


def label(spec):
    k, g = spec[0], group(spec)
    if k == "1x2":
        return {"1": "1X2 → W1 (tuan rumah menang)", "X": "1X2 → Seri",
                "2": "1X2 → W2 (tandang menang)"}[spec[1]]
    if k == "dc":
        return {"1X": "Double Chance → 1X (rumah menang/seri)",
                "X2": "Double Chance → X2 (tandang menang/seri)",
                "12": "Double Chance → 12 (tidak seri)"}[spec[1]]
    if k == "btts":
        return "BTTS → " + ("Ya" if spec[1] else "Tidak")
    if k == "ah":
        return f"Handicap Asia → Tim {spec[1]} ({sgn(spec[2])})"
    if k == "combo":
        nm = "Seri" if spec[1] == "X" else f"Tim {spec[1]}"
        return f"{g} → {nm} & {spec[2].capitalize()} {spec[3]:g}"
    if k == "next":
        return f"Gol Berikutnya (1) → Tim {spec[1]}"
    return f"{g} → {spec[1].capitalize()} {spec[2]:g}"


def all_specs():
    sp = [["1x2", s] for s in "1X2"] + [["dc", s] for s in ("1X", "X2", "12")]
    for L in (1.5, 1.75, 2, 2.25, 2.5, 2.75, 3, 3.25, 3.5):
        sp += [["tot", "over", L], ["tot", "under", L]]
    sp += [["btts", 1], ["btts", 0]]
    for s in "12":
        for L in (-1.5, -1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1, 1.5):
            sp.append(["ah", s, L])
        sp += [["combo", s, "over", 1.5], ["combo", s, "over", 2.5],
               ["combo", s, "under", 3.5]]
    sp.append(["combo", "X", "under", 2.5])
    return sp


def stats(f, grid):
    w = hw = hl = l = 0.0
    for (i, j), p in grid.items():
        v = f(i, j)
        if v == 1: w += p
        elif v == 0.5: hw += p
        elif v == -0.5: hl += p
        elif v == -1: l += p
    a, b = w + 0.5 * hw, l + 0.5 * hl
    return a / (a + b) if a + b > 0 else None


def mk(spec, q):
    return dict(label=label(spec), group=group(spec), spec=spec,
                q=round(q * 100), odds=round(1 / q, 2), result="Menunggu")


def model(avg, st, hid, aid):
    if hid not in st or aid not in st:
        return None
    lh = min(max(avg * 1.12 * st[hid][0] * st[aid][1], 0.3), 3.5)
    la = min(max(avg * 0.92 * st[aid][0] * st[hid][1], 0.3), 3.5)
    grid = {(i, j): pois(lh, i) * pois(la, j) for i in range(9) for j in range(9)}
    s = sum(grid.values())
    grid = {k: v / s for k, v in grid.items()}
    p1 = sum(p for (i, j), p in grid.items() if i > j)
    px = sum(p for (i, j), p in grid.items() if i == j)
    p2 = 1 - p1 - px
    btts = sum(p for (i, j), p in grid.items() if i > 0 and j > 0)
    best = max(grid, key=grid.get)

    dm = lh - la
    cands = []
    for sp in all_specs():
        if sp[0] == "tot" and abs(sp[2] - (lh + la)) > 0.8:
            continue
        if sp[0] == "ah":
            fair = -dm if sp[1] == "1" else dm
            if abs(sp[2] - fair) > 0.8:
                continue
        q = stats(vfun(sp), grid)
        if q:
            cands.append((sp, q))
    p00 = grid[(0, 0)]
    cands.append((["next", 1], lh / (lh + la) * (1 - p00)))
    cands.append((["next", 2], la / (lh + la) * (1 - p00)))

    bg = {}
    for c in sorted(cands, key=lambda c: abs(c[1] - 0.64)):
        g = group(c[0])
        if g not in bg and 0.5 <= c[1] <= 0.80:
            bg[g] = c
    ranked = sorted(bg.values(), key=lambda c: (
        not (BAND[0] <= c[1] <= BAND[1]), -c[1]))
    if not ranked:
        ranked = sorted(cands, key=lambda c: abs(c[1] - 0.64))[:1]
    main, alts = ranked[0], ranked[1:5]
    return dict(score=f"{best[0]}-{best[1]}", p1=round(p1 * 100), px=round(px * 100),
                p2=round(p2 * 100), btts=round(btts * 100), exp=round(lh + la, 2),
                picks=[mk(*main)] + [mk(*c) for c in alts])


def grade(spec, h, a):
    f = vfun(spec)
    if f is None:
        return "Cek manual"
    v = f(h, a)
    return {1: "Masuk", 0.5: "Menang setengah", 0: "Push (kembali)",
            -0.5: "Kalah setengah", -1: "Kalah"}[v]


def wib(utc):
    return dt.datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone(WIB)


def prune(hist, now):
    keep = {}
    for k, h in hist.items():
        if h.get("done_at"):
            if now - dt.datetime.fromisoformat(h["done_at"]) > dt.timedelta(hours=24):
                continue
        elif h.get("utc"):
            ko = dt.datetime.fromisoformat(h["utc"].replace("Z", "+00:00"))
            if now - ko > dt.timedelta(hours=72):
                continue
        keep[k] = h
    return keep


def main():
    now = dt.datetime.now(WIB)
    today = now.date()
    d_from = (today - dt.timedelta(days=3)).isoformat()
    d_to = (today + dt.timedelta(days=2)).isoformat()

    hist = {}
    if os.path.exists("history.json"):
        for h in json.load(open("history.json", encoding="utf-8")):
            if "picks" in h:
                hist[h["id"]] = h

    shown = []
    for code in COMPS:
        try:
            tbl = get(f"/competitions/{code}/standings")
            table = next(s for s in tbl["standings"] if s["type"] == "TOTAL")["table"]
            avg, st = strengths(table)
            ms = get(f"/competitions/{code}/matches",
                     {"dateFrom": d_from, "dateTo": d_to})["matches"]
        except Exception as e:
            print("Lewati", code, e)
            continue
        if not avg:
            continue
        for m in ms:
            hid, aid = m["homeTeam"]["id"], m["awayTeam"]["id"]
            ko = wib(m["utcDate"])
            if m["status"] in ("SCHEDULED", "TIMED") and (ko.date() - today).days in (0, 1, 2):
                if m["id"] in hist:
                    shown.append(hist[m["id"]])
                    continue
                pr = model(avg, st, hid, aid)
                if not pr:
                    continue
                row = dict(id=m["id"], comp=code, utc=m["utcDate"],
                           kickoff=ko.strftime("%d/%m %H:%M"),
                           home=m["homeTeam"]["shortName"] or m["homeTeam"]["name"],
                           away=m["awayTeam"]["shortName"] or m["awayTeam"]["name"],
                           final="", result="Menunggu", **pr)
                hist[m["id"]] = row
                shown.append(row)
            elif m["status"] == "FINISHED" and m["id"] in hist:
                ft = m["score"]["fullTime"]
                if ft["home"] is None:
                    continue
                h = hist[m["id"]]
                h["final"] = f'{ft["home"]}-{ft["away"]}'
                if not h.get("done_at"):
                    h["done_at"] = now.isoformat()
                for p in h["picks"]:
                    p["result"] = grade(p["spec"], ft["home"], ft["away"])
                h["result"] = h["picks"][0]["result"]

    hist = prune(hist, now)
    shown.sort(key=lambda r: r["kickoff"][6:] + r["kickoff"][:5])
    json.dump(dict(updated=now.strftime("%d/%m/%Y %H:%M WIB"), matches=shown),
              open("data.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(sorted(hist.values(), key=lambda r: r["id"], reverse=True),
              open("history.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("Selesai:", len(shown), "laga")


if __name__ == "__main__":
    main()