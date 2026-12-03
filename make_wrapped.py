#!/usr/bin/env python3
"""Makes a one-off "club wrapped" page out of the tracker's CSV files.

Run it from the repo folder after pulling the latest data:
    python make_wrapped.py              names hidden, same as the dashboard default
    python make_wrapped.py --names      real names on show
The page is a frozen snapshot of the data at that moment. Delete wrapped.html to take it down.
"""
import argparse, csv, json, re, sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path


def read(folder, name):
    path = folder / name
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def anon(tag):
    # same label the dashboard shows when names are off
    h = 7
    for c in tag:
        h = (h * 31 + ord(c)) & 0xFFFFFFFF
    digits, out = "0123456789abcdefghijklmnopqrstuvwxyz", ""
    while h:
        out = digits[h % 36] + out
        h //= 36
    return "Member " + (out or "0")[:4].upper()


def pretty(s):
    return re.sub(r"(^|[ .'-])([a-z])", lambda m: m.group(1) + m.group(2).upper(), (s or "").lower())


def mode_name(m):
    return pretty(re.sub(r"([A-Z])", r" \1", m))


def add_days(d, n):
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def before(dates, d):
    ok = [x for x in dates if x <= d]
    return ok[-1] if ok else None


def nice(d):
    x = date.fromisoformat(d)
    return f"{x.day} {x.strftime('%b %Y')}"


def best7(series):
    # biggest rise over about a week. series is [(date, value)], oldest first
    dates, val, best = [s[0] for s in series], dict(series), None
    for d, v in series:
        bd = before(dates, add_days(d, -7))
        if bd and bd != d and bd >= add_days(d, -9):
            g = v - val[bd]
            if best is None or g > best[0]:
                best = (g, d)
    return best


def slide(id, theme, kicker, **kw):
    return {"id": id, "theme": theme, "kicker": kicker, **{k: v for k, v in kw.items() if v is not None}}


def build(folder, show_names):
    mem, club = read(folder, "club_members.csv"), read(folder, "club_daily.csv")
    if not mem or not club:
        sys.exit(f"Need club_members.csv and club_daily.csv in {folder}")
    zc, zp = read(folder, "za_clubs.csv"), read(folder, "za_players.csv")
    rs, rd = read(folder, "ranked_stats.csv"), read(folder, "ranked_daily.csv")
    mem.sort(key=lambda r: r["date"])
    club.sort(key=lambda r: r["date"])

    by_date, hist, names = defaultdict(list), defaultdict(list), {}
    for r in mem:
        by_date[r["date"]].append(r)
        names[r["tag"]] = r["name"]
        hist[r["tag"]].append({"d": r["date"], "t": num(r["trophies"]), "s": num(r["ranked_season_id"]),
                               "rr": num(r["ranked_rank"]), "elo": num(r["ranked_elo"]), "tier": r["ranked_rank_name"]})
    dates = sorted(by_date)
    first, last = dates[0], dates[-1]
    cur = by_date[last]
    cur_tags = {r["tag"] for r in cur}
    cur_t = {r["tag"]: num(r["trophies"]) for r in cur}
    who = lambda t: names.get(t, t) if show_names else anon(t)
    club_name = club[-1]["name"]
    slides = []

    # ---- trophies
    ct = [(r["date"], num(r["trophies"])) for r in club]
    gain = ct[-1][1] - ct[0][1]
    run = best_run = 0
    for a, b in zip(ct, ct[1:]):
        run = run + 1 if b[1] > a[1] else 0
        best_run = max(best_run, run)
    rows = []
    wk = best7(ct)
    if wk and wk[0] > 0:
        rows.append({"lead": "", "text": f"Best 7 days (ending {nice(wk[1])})", "value": f"+{wk[0]:,}"})
    if best_run >= 2:
        rows.append({"lead": "", "text": "Longest growth run", "value": f"{best_run} updates in a row"})
    slides.append(slide("club", "gold", "Club trophies", title="The big one",
                        big={"value": ct[-1][1]}, sub=(f"Up {gain:,} since {nice(first)}." if gain > 0 else f"Where we stand on {nice(last)}."),
                        spark=[v for _, v in ct] if len(ct) > 1 else None, list=rows or None))

    gains_all = sorted(((h[-1]["t"] - h[0]["t"], t) for t, h in hist.items() if t in cur_tags and len(h) >= 2), reverse=True)
    top = [g for g in gains_all if g[0] > 0][:3]
    if top:
        slides.append(slide("champion", "pink", "Most trophies earned", title="Trophy champion",
                            big={"value": top[0][0], "prefix": "+"}, sub=f"{who(top[0][1])} climbed the most since {nice(first)}.",
                            list=[{"lead": ["1st", "2nd", "3rd"][i], "text": who(t), "value": f"+{g:,}"} for i, (g, t) in enumerate(top)]))

    rocket = None
    for t, h in hist.items():
        if t in cur_tags and len(h) >= 2 and h[0]["t"] >= 1000:
            pct = (h[-1]["t"] - h[0]["t"]) / h[0]["t"] * 100
            if pct > 0 and (rocket is None or pct > rocket[0]):
                rocket = (pct, t, h[0]["t"], h[-1]["t"])
    if rocket:
        slides.append(slide("rocket", "teal", "Fastest growth", title="Rocket",
                            big={"value": round(rocket[0], 1), "prefix": "+", "suffix": "%", "dec": 1},
                            sub=f"{who(rocket[1])} went from {rocket[2]:,} to {rocket[3]:,} trophies."))

    wbest = None
    for t in cur_tags:
        b = best7([(x["d"], x["t"]) for x in hist[t]])
        if b and b[0] > 0 and (wbest is None or b[0] > wbest[0]):
            wbest = (b[0], t, b[1])
    if wbest:
        slides.append(slide("week", "orange", "Best single week", title="One big week",
                            big={"value": wbest[0], "prefix": "+"}, sub=f"{who(wbest[1])}, week ending {nice(wbest[2])}."))

    # ---- monthly races
    months = sorted({d[:7] for d in dates})

    def month_winner(m):
        in_m = [d for d in dates if d[:7] == m]
        base_d = before(dates, add_days(m + "-01", -1))
        best = None
        for r in by_date[in_m[-1]]:
            h = hist[r["tag"]]
            start = next((x for x in h if x["d"] == base_d), None) if base_d else None
            if start is None:
                start = next((x for x in h if x["d"][:7] == m), None)
            if start is None:
                continue
            g = num(r["trophies"]) - start["t"]
            if g > 0 and (best is None or g > best[1]):
                best = (r["tag"], g)
        return best

    winners = [(m, month_winner(m)) for m in months]
    wins_by = defaultdict(int)
    for m, w in winners[:-1]:
        if w:
            wins_by[w[0]] += 1
    reel = [{"lead": date.fromisoformat(m + "-01").strftime("%b"), "text": who(w[0]) + (" (so far)" if m == months[-1] else ""), "value": f"+{w[1]:,}"}
            for m, w in winners[-8:] if w]
    if reel:
        most = max(wins_by.items(), key=lambda x: x[1]) if wins_by else None
        slides.append(slide("months", "blue", "Monthly champions", title="Month by month", list=reel,
                            note=(f"Most monthly titles: {who(most[0])} ({most[1]})" if most else None)))

    ordered = sorted(cur_t.items(), key=lambda x: x[1], reverse=True)
    if len(ordered) >= 2:
        gap, pair = min((ordered[i][1] - ordered[i + 1][1], (ordered[i][0], ordered[i + 1][0])) for i in range(len(ordered) - 1))
        slides.append(slide("twins", "violet", "Closest pair", title="Trophy twins",
                            big={"value": gap, "suffix": " apart"}, sub=f"{who(pair[0])} and {who(pair[1])} are neck and neck."))

    # ---- ranked
    rk = [r for r in cur if None not in (num(r["ranked_season_id"]), num(r["ranked_elo"]), num(r["ranked_rank"]))]
    season = max((num(r["ranked_season_id"]) for r in rk), default=None)
    if rk:
        rk = sorted((r for r in rk if num(r["ranked_season_id"]) == season), key=lambda r: num(r["ranked_rank"]) * 1e5 + num(r["ranked_elo"]), reverse=True)
        ladder = {}
        for r in rk:
            ladder.setdefault(r["ranked_rank_name"], [num(r["ranked_rank"]), 0])[1] += 1
        slides.append(slide("ranked", "night", "Ranked royalty", title="Top of the ladder",
                            big={"text": rk[0]["ranked_rank_name"]}, sub=f"{who(rk[0]['tag'])} leads on {num(rk[0]['ranked_elo']):,} Elo.",
                            bars=[{"label": k, "value": v[1]} for k, v in sorted(ladder.items(), key=lambda x: -x[1][0])], note=f"Season {season}"))

    elo_gain, biggest = defaultdict(int), None
    for t in cur_tags:
        pts = [x for x in hist[t] if x["s"] is not None and x["elo"] is not None]
        for a, b in zip(pts, pts[1:]):
            if a["s"] == b["s"] and b["elo"] > a["elo"]:
                elo_gain[t] += b["elo"] - a["elo"]
                if biggest is None or b["elo"] - a["elo"] > biggest[0]:
                    biggest = (b["elo"] - a["elo"], t, b["d"])
    egs = sorted(((g, t) for t, g in elo_gain.items()), reverse=True)[:3]
    if egs:
        slides.append(slide("elo", "green", "Most Elo gained", title="Elo grinder",
                            big={"value": egs[0][0], "prefix": "+"}, sub=f"{who(egs[0][1])} racked up the most Elo.",
                            list=[{"lead": ["1st", "2nd", "3rd"][i], "text": who(t), "value": f"+{g:,}"} for i, (g, t) in enumerate(egs)],
                            note=f"Biggest single jump: +{biggest[0]:,} by {who(biggest[1])} on {nice(biggest[2])}"))

    ups = []
    for t in cur_tags:
        pts = [x for x in hist[t] if x["s"] == season and x["rr"] is not None]
        if len(pts) >= 2 and pts[-1]["rr"] > pts[0]["rr"]:
            ups.append((pts[-1]["rr"] - pts[0]["rr"], t, pts[0]["tier"], pts[-1]["tier"]))
    ups.sort(reverse=True)
    if ups:
        slides.append(slide("rankups", "pink", "Ranked progress", title="Moving on up",
                            big={"value": len(ups)}, sub="members moved up a tier this season.",
                            list=[{"lead": "", "text": who(t), "value": f"{a} to {b}"} for _, t, a, b in ups[:3]]))

    # ---- brawlers (club members' own picks, bans and results)
    bs = defaultdict(lambda: {"own": 0, "won": 0, "bans": 0, "opp": 0, "oppw": 0, "id": ""})
    total_games = 0
    for r in rs:
        if r["brawler"] == "*":
            total_games += num(r["games"]) or 0
            continue
        b = bs[r["brawler"]]
        b["own"] += num(r["own_games"]) or 0
        b["won"] += num(r["own_wins"]) or 0
        b["bans"] += num(r["bans"]) or 0
        b["opp"] += num(r["opp_games"]) or 0
        b["oppw"] += num(r["opp_wins"]) or 0
        b["id"] = r.get("brawler_id") or b["id"]
    played = sorted(((b["own"], n) for n, b in bs.items() if b["own"] > 0), reverse=True)
    if played:
        slides.append(slide("fav", "gold", "Most played brawler", title="Club favourite", icon=bs[played[0][1]]["id"] or None,
                            big={"text": pretty(played[0][1])}, sub=f"Picked {played[0][0]:,} times by our crew.",
                            list=[{"lead": str(i + 1), "icon": bs[n]["id"] or None, "text": pretty(n), "value": f"{c:,} picks"} for i, (c, n) in enumerate(played[:5])],
                            note=f"Our crew played {len(played)} different brawlers."))

    def pick_min(rows, key):
        for m in (5, 3):
            ok = [r for r in rows if key(r) >= m]
            if ok:
                return ok
        return []

    rate = pick_min([(b["won"] / b["own"], b["own"], n) for n, b in bs.items() if b["own"] > 0], lambda r: r[1])
    rate = sorted(rate, reverse=True)[:3]
    if rate:
        slides.append(slide("winrate", "teal", "Highest win rate", title="Winning machine", icon=bs[rate[0][2]]["id"] or None,
                            big={"value": round(rate[0][0] * 100), "suffix": "%"}, sub=f"{pretty(rate[0][2])}, over {rate[0][1]} games.",
                            list=[{"lead": str(i + 1), "icon": bs[n]["id"] or None, "text": pretty(n), "value": f"{round(r * 100)}% · {g} games"} for i, (r, g, n) in enumerate(rate)]))

    banned = sorted(((b["bans"], n) for n, b in bs.items() if b["bans"] > 0), reverse=True)[:3]
    if banned and total_games:
        slides.append(slide("banned", "violet", "Most banned brawler", title="Public enemy no. 1", icon=bs[banned[0][1]]["id"] or None,
                            big={"text": pretty(banned[0][1])}, sub=f"Took {banned[0][0] / (total_games * 6) * 100:.0f}% of all bans in our games.",
                            list=[{"lead": str(i + 1), "icon": bs[n]["id"] or None, "text": pretty(n), "value": f"{c:,} bans"} for i, (c, n) in enumerate(banned)]))

    nem = pick_min([(b["oppw"] / b["opp"], b["opp"], n) for n, b in bs.items() if b["opp"] > 0], lambda r: r[1])
    nem = sorted(nem, reverse=True)[:3]
    if nem and nem[0][0] > 0.5:
        slides.append(slide("nemesis", "orange", "Toughest opponent", title="Our nemesis", icon=bs[nem[0][2]]["id"] or None,
                            big={"value": round(nem[0][0] * 100), "suffix": "%"}, sub=f"{pretty(nem[0][2])} beat us in that share of {nem[0][1]} games.",
                            list=[{"lead": str(i + 1), "icon": bs[n]["id"] or None, "text": pretty(n), "value": f"{round(r * 100)}% · {g} games"} for i, (r, g, n) in enumerate(nem)]))

    # ---- maps (from the daily file)
    maps, modes = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in rd:
        if r["brawler"] == "*":
            g, w = num(r["games"]) or 0, num(r["club_wins"]) or 0
            for d, k in ((maps, (r["mode"], r["map"])), (modes, r["mode"])):
                d[k][0] += g
                d[k][1] += w
    mrate = sorted(((w / g, g, k) for k, (g, w) in maps.items() if g >= 5), reverse=True) or sorted(((w / g, g, k) for k, (g, w) in maps.items() if g >= 3), reverse=True)
    if mrate:
        bm = sorted(((w / g, g, k) for k, (g, w) in modes.items() if g >= 5), reverse=True)
        slides.append(slide("turf", "green", "Best map", title="Home turf",
                            big={"value": round(mrate[0][0] * 100), "suffix": "%"}, sub=f"{mrate[0][2][1]} ({mode_name(mrate[0][2][0])}), {mrate[0][1]} games.",
                            list=[{"lead": str(i + 1), "text": k[1], "value": f"{round(r * 100)}% · {g} games"} for i, (r, g, k) in enumerate(mrate[:3])],
                            note=(f"Best mode: {mode_name(bm[0][2])} ({round(bm[0][0] * 100)}% over {bm[0][1]} games)" if bm else None)))
    played_maps = sorted(((g, w, k) for k, (g, w) in maps.items() if g > 0), reverse=True)
    if played_maps:
        slides.append(slide("marathon", "blue", "Most played map", title="Map marathon",
                            big={"text": played_maps[0][2][1]}, sub=f"{played_maps[0][0]} games there, our busiest map.",
                            list=[{"lead": str(i + 1), "text": k[1], "value": f"{g} games · {round(w / g * 100)}% won"} for i, (g, w, k) in enumerate(played_maps[:5])],
                            note=(f"{total_games:,} ranked games analysed in total" if total_games else None)))

    # ---- South Africa
    zr = defaultdict(dict)
    for r in zc:
        zr[r["date"]][r["tag"]] = (num(r["rank"]), num(r["trophies"]), r["name"])
    zd, mine = sorted(zr), club[-1]["tag"]
    ours = [(d, zr[d][mine]) for d in zd if mine in zr[d]]
    end_rank = None
    if ours:
        (d0, a0), (d1, a1) = ours[0], ours[-1]
        end_rank = a1[0]
        passed = sum(1 for t, v in zr[d1].items() if t != mine and v[0] > a1[0] and t in zr[d0] and zr[d0][t][0] < a0[0])
        best = min(ours, key=lambda x: x[1][0])
        rows = [{"lead": "", "text": f"Best rank ({nice(best[0])})", "value": f"#{best[1][0]}"}]
        if a0[0] > a1[0]:
            rows.append({"lead": "", "text": "Places climbed", "value": f"+{a0[0] - a1[0]}"})
        if passed:
            rows.append({"lead": "", "text": "Clubs we left behind", "value": str(passed)})
        slides.append(slide("sa", "pink", "South Africa", title="Climbing the table",
                            big={"text": f"#{a1[0]}"}, sub=(f"We started at #{a0[0]}." if a0[0] != a1[0] else f"Holding steady since {nice(d0)}."),
                            spark=[-a[1][0] for a in ours] if len(ours) > 1 else None, list=rows))
        near = []
        for t in {t for d, _ in ours for t in zr[d] if t != mine}:
            diffs = [zr[d][t][1] - zr[d][mine][1] for d in zd if t in zr[d] and mine in zr[d]]
            if len(diffs) >= 3:
                near.append((sum(abs(x) for x in diffs) / len(diffs), sum(diffs) / len(diffs), t))
        if near:
            avg, signed, t = min(near)
            nm = next(zr[d][t][2] for d in zd[::-1] if t in zr[d])
            slides.append(slide("shadow", "teal", "Closest club", title="Your shadow",
                                big={"value": round(avg), "suffix": " trophies"}, sub=f"{nm} has stayed this close, on average, {'just ahead of us' if signed > 0 else 'just behind us'}."))

    best_sa = {}
    for r in zp:
        k, rank = r["tag"], num(r["rank"])
        if rank is not None and (k not in best_sa or rank < best_sa[k][0]):
            best_sa[k] = (rank, num(r["trophies"]), r["date"])
    if best_sa:
        order = sorted(best_sa.items(), key=lambda x: x[1][0])[:3]
        slides.append(slide("sap", "gold", "SA top 200 players", title="Made the big board",
                            big={"value": len(best_sa)}, sub="of our members reached the SA top 200.",
                            list=[{"lead": f"#{v[0]}", "text": who(t), "value": f"{v[1]:,} trophies"} for t, v in order]))

    # ---- the crew
    counts = [num(r["member_count"]) for r in club if num(r["member_count"]) is not None]
    joins = leaves = 0
    for a, b in zip(dates, dates[1:]):
        ta, tb = {r["tag"] for r in by_date[a]}, {r["tag"] for r in by_date[b]}
        joins += len(tb - ta)
        leaves += len(ta - tb)
    roles = defaultdict(int)
    for r in cur:
        roles[r["role"]] += 1
    role_names = [("president", "President"), ("vicePresident", "Vice presidents"), ("senior", "Seniors"), ("member", "Members")]
    slides.append(slide("crew", "orange", "The crew", title="Who's in the club", big={"value": len(cur)}, sub="members right now.",
                        list=[{"lead": "", "text": n, "value": str(roles[k])} for k, n in role_names if roles[k]],
                        note=(f"{joins} joined and {leaves} moved on since {nice(first)}." if len(dates) > 1 else None)))

    # ---- per-member lookup for the "your turn" slide
    gain_rank = {t: i + 1 for i, (_, t) in enumerate(gains_all)}
    trophy_rank = {t: i + 1 for i, (t, _) in enumerate(ordered)}
    members = {}
    for r in cur:
        t = r["tag"]
        b = best7([(x["d"], x["t"]) for x in hist[t]])
        g = next((x for x, tt in gains_all if tt == t), None)
        members[t] = {"label": who(t), "now": cur_t[t], "gain": g, "gainRank": gain_rank.get(t), "of": len(gains_all), "clubRank": trophy_rank[t],
                      "week": b[0] if b and b[0] > 0 else None,
                      "tier": r["ranked_rank_name"] or None if num(r["ranked_season_id"]) == season else None,
                      "elo": num(r["ranked_elo"]) if num(r["ranked_season_id"]) == season else None,
                      "eloGain": elo_gain.get(t) or None, "titles": wins_by.get(t) or None,
                      "sa": best_sa[t][0] if t in best_sa else None}

    recap = [("Club trophies", f"{ct[-1][1]:,}")]
    if top:
        recap.append(("Trophy champion", who(top[0][1])))
    if played:
        recap.append(("Club favourite", pretty(played[0][1])))
    if rate:
        recap.append(("Top win rate", pretty(rate[0][2])))
    if mrate:
        recap.append(("Home turf", mrate[0][2][1]))
    if end_rank:
        recap.append(("SA rank", f"#{end_rank}"))
    if rk:
        recap.append(("Ranked leader", who(rk[0]["tag"])))
    if total_games:
        recap.append(("Games analysed", f"{total_games:,}"))
    return {"club": club_name, "first": nice(first), "last": nice(last), "days": len(dates), "slides": slides,
            "members": members, "recap": [{"label": a, "value": b} for a, b in recap]}


TEMPLATE = r'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>__TITLE__</title>
<link href="https://fonts.googleapis.com/css2?family=Lilita+One&family=Rubik:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0;padding:0;-webkit-tap-highlight-color:transparent}
html,body{height:100%;background:#05060d;color:#fff;font-family:'Rubik',sans-serif;overflow:hidden}
#app{position:fixed;inset:0;display:flex;justify-content:center}
#frame{position:relative;width:100%;max-width:480px;height:100%;overflow:hidden;background:#0B0D17}
#bars{position:absolute;top:calc(env(safe-area-inset-top,0px) + 10px);left:12px;right:12px;display:flex;gap:3px;z-index:5}
.seg{flex:1;height:3px;background:rgba(255,255,255,.3);border-radius:3px;overflow:hidden}
.seg i{display:block;height:100%;width:0;background:#fff}
.seg.done i,.seg.on i{width:100%}
.tap{position:absolute;top:0;bottom:0;z-index:2}.tap.l{left:0;width:30%}.tap.r{right:0;width:70%}
#stage{position:absolute;inset:0;z-index:3;pointer-events:none}
.slide{position:absolute;inset:0;padding:64px 26px 44px;display:flex;flex-direction:column;justify-content:center;gap:12px;overflow:hidden;animation:in .5s ease both}
.slide>*{position:relative;z-index:1}
.slide::before,.slide::after{content:'';position:absolute;border-radius:50%;background:#fff;opacity:.16;filter:blur(36px);z-index:0;animation:float 9s ease-in-out infinite}
.slide::before{width:240px;height:240px;top:-70px;left:-80px}
.slide::after{width:300px;height:300px;bottom:-110px;right:-120px;animation-delay:-4s}
.slide input,.slide button{pointer-events:auto}
.t-gold{background:linear-gradient(160deg,#f7b733,#fc4a1a)}
.t-pink{background:linear-gradient(160deg,#ff5c82,#7b2ff7)}
.t-teal{background:linear-gradient(160deg,#00b8a5,#0f4c81)}
.t-violet{background:linear-gradient(160deg,#7b2ff7,#2a0845)}
.t-blue{background:linear-gradient(160deg,#2193b0,#1a2a6c)}
.t-orange{background:linear-gradient(160deg,#ff9966,#e0305a)}
.t-green{background:linear-gradient(160deg,#11998e,#0b3d2e)}
.t-night{background:linear-gradient(160deg,#243b55,#141e30)}
.kicker{font-size:13px;letter-spacing:2px;text-transform:uppercase;font-weight:600;opacity:.9}
h2{font-family:'Lilita One',sans-serif;font-weight:400;font-size:34px;line-height:1.05}
.big{font-family:'Lilita One',sans-serif;font-size:clamp(60px,21vw,104px);line-height:1;word-break:break-word}
.big.txt{font-size:clamp(40px,13vw,68px)}
.sub{font-size:18px;line-height:1.35;font-weight:500}
.note{font-size:13px;opacity:.9}
.hero{width:96px;height:96px;border-radius:22px;animation:pop .6s ease both}
ul{list-style:none;display:flex;flex-direction:column;gap:8px;margin-top:6px}
li{display:flex;align-items:center;gap:10px;background:rgba(0,0,0,.2);border-radius:14px;padding:10px 12px;font-size:15px;animation:in .5s ease both}
li .lead{min-width:30px;font-weight:700;opacity:.85}
li .txt{flex:1;font-weight:500}
li b{font-weight:700;text-align:right}
.ic{width:34px;height:34px;border-radius:8px}
.spark{width:100%;height:70px;margin-top:4px}
.spark path{fill:none;stroke:#fff;stroke-width:3;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:1;animation:draw 1.5s .2s ease forwards}
.bars{display:flex;flex-direction:column;gap:8px;margin-top:6px}
.bar{display:grid;grid-template-columns:96px 1fr 28px;align-items:center;gap:8px;font-size:14px}
.track{height:12px;background:rgba(0,0,0,.25);border-radius:99px;overflow:hidden}
.fill{height:100%;width:0;background:#fff;border-radius:99px;animation:grow .9s .3s ease forwards}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:6px}
.tile{background:rgba(0,0,0,.22);border-radius:14px;padding:10px 12px}
.tile b{display:block;font-family:'Lilita One',sans-serif;font-weight:400;font-size:21px;line-height:1.15}
.tile span{font-size:12px;opacity:.85}
.hint{position:absolute;bottom:18px;left:0;right:0;text-align:center;font-size:12px;letter-spacing:1px;opacity:.7;z-index:4;animation:pulse 2s infinite;pointer-events:none}
input{width:100%;padding:12px 14px;border-radius:12px;border:0;font:500 16px 'Rubik',sans-serif;color:#1a1030}
button.go{padding:12px 14px;border-radius:12px;border:0;background:#fff;color:#2a0845;font:700 16px 'Rubik',sans-serif;cursor:pointer}
@keyframes in{from{opacity:0;transform:translateY(22px)}to{opacity:1;transform:none}}
@keyframes pop{from{opacity:0;transform:scale(.5) rotate(-8deg)}to{opacity:1;transform:none}}
@keyframes float{0%,100%{transform:translate(0,0)}50%{transform:translate(30px,24px)}}
@keyframes draw{to{stroke-dashoffset:0}}
@keyframes grow{to{width:var(--w)}}
@keyframes pulse{50%{opacity:.25}}
</style>
</head>
<body>
<div id="app"><div id="frame">
  <div id="bars"></div><div id="stage"></div>
  <div class="tap l" id="left"></div><div class="tap r" id="right"></div>
  <div class="hint">TAP TO CONTINUE</div>
</div></div>
<script>
const W = __DATA__;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const fmt = n => Math.round(n).toLocaleString('en-ZA');
const icon = (id, cls) => `<img class="${cls}" src="https://cdn.brawlify.com/brawlers/borderless/${esc(id)}.png" alt="" onerror="this.remove()">`;
let saved = null;
try { saved = localStorage.getItem('lty_wrapped_tag'); } catch (e) {}

const slides = [
  {id: 'intro', theme: 'gold', kind: 'intro'},
  ...W.slides,
  {id: 'you', theme: 'violet', kind: 'you'},
  {id: 'recap', theme: 'pink', kind: 'recap'}
];

function sparkSvg(vals) {
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const d = vals.map((v, i) => `${i ? 'L' : 'M'}${(i / (vals.length - 1) * 300).toFixed(1)},${(72 - (v - lo) / span * 62).toFixed(1)}`).join('');
  return `<svg class="spark" viewBox="0 0 300 80"><path pathLength="1" d="${d}"/></svg>`;
}
const barsHtml = list => { const mx = Math.max(...list.map(b => b.value), 1);
  return '<div class="bars">' + list.map(b => `<div class="bar"><span>${esc(b.label)}</span><div class="track"><div class="fill" style="--w:${(b.value / mx * 100).toFixed(0)}%"></div></div><b>${b.value}</b></div>`).join('') + '</div>'; };
const rowsHtml = list => '<ul>' + list.map((x, i) => `<li style="animation-delay:${(0.25 + i * 0.12).toFixed(2)}s"><span class="lead">${esc(x.lead || '')}</span>${x.icon ? icon(x.icon, 'ic') : ''}<span class="txt">${esc(x.text)}</span><b>${esc(x.value || '')}</b></li>`).join('') + '</ul>';

function slideHtml(s) {
  let h = `<div class="slide t-${s.theme}">`;
  if (s.icon) h += icon(s.icon, 'hero');
  h += `<div class="kicker">${esc(s.kicker || '')}</div>`;
  if (s.title) h += `<h2>${esc(s.title)}</h2>`;
  if (s.big) h += s.big.text != null ? `<div class="big txt">${esc(s.big.text)}</div>`
    : `<div class="big" data-count="${s.big.value}" data-dec="${s.big.dec || 0}" data-prefix="${esc(s.big.prefix || '')}" data-suffix="${esc(s.big.suffix || '')}">0</div>`;
  if (s.sub) h += `<p class="sub">${esc(s.sub)}</p>`;
  if (s.spark) h += sparkSvg(s.spark);
  if (s.bars) h += barsHtml(s.bars);
  if (s.list) h += rowsHtml(s.list);
  if (s.note) h += `<p class="note">${esc(s.note)}</p>`;
  return h + '</div>';
}
const introHtml = () => `<div class="slide t-gold"><div class="kicker">Club wrapped</div><h2>${esc(W.club)}</h2>` +
  `<div class="big" data-count="${W.days}" data-dec="0" data-prefix="" data-suffix="">0</div><p class="sub">days of tracking, from ${esc(W.first)} to ${esc(W.last)}. Here's how we did.</p></div>`;
const recapHtml = () => `<div class="slide t-pink"><div class="kicker">That's a wrap</div><h2>${esc(W.club)}</h2><div class="grid">` +
  W.recap.map(r => `<div class="tile"><b>${esc(r.value)}</b><span>${esc(r.label)}</span></div>`).join('') + `</div><p class="note">Thanks for playing, see you on the leaderboard.</p></div>`;
const youHtml = () => `<div class="slide t-violet"><div class="kicker">Your turn</div><h2>Find your wrapped</h2><p class="sub">Type your player tag to see your own highlights.</p>` +
  `<input id="tag" placeholder="#ABC123" autocomplete="off" value="${esc(saved || '')}"><button class="go" id="go">Show me</button><div id="out"></div></div>`;

function youCard(m) {
  const t = (v, l) => v == null ? '' : `<div class="tile"><b>${esc(v)}</b><span>${esc(l)}</span></div>`;
  return `<h2 style="margin-top:6px">${esc(m.label)}</h2><div class="grid">` +
    t(m.gain != null ? (m.gain >= 0 ? '+' : '') + fmt(m.gain) : null, 'trophies gained') + t(m.gainRank ? `#${m.gainRank} of ${m.of}` : null, 'for trophies gained') +
    t(fmt(m.now), 'trophies now') + t(`#${m.clubRank}`, 'in the club') + t(m.week ? '+' + fmt(m.week) : null, 'best week') +
    t(m.tier ? `${m.tier} (${fmt(m.elo)})` : null, 'ranked now') + t(m.eloGain ? '+' + fmt(m.eloGain) : null, 'Elo gained') +
    t(m.titles, 'monthly titles') + t(m.sa ? '#' + m.sa : null, 'best SA player rank') + '</div>';
}
function bindYou() {
  const go = () => {
    const raw = $('tag').value.trim().toUpperCase().replace(/O/g, '0'), tag = raw.startsWith('#') ? raw : '#' + raw, m = W.members[tag];
    if (!m) { $('out').innerHTML = `<p class="note">That tag isn't in the club snapshot. Check it and try again.</p>`; return; }
    saved = tag; try { localStorage.setItem('lty_wrapped_tag', tag); } catch (e) {}
    $('out').innerHTML = youCard(m);
  };
  $('go').onclick = go;
  if (saved && W.members[saved]) go();
}

function countUp(el) {
  const to = Number(el.dataset.count), dec = Number(el.dataset.dec || 0), pre = el.dataset.prefix || '', suf = el.dataset.suffix || '', t0 = performance.now();
  const step = now => {
    const p = Math.min(1, (now - t0) / 1000), v = to * (1 - Math.pow(1 - p, 3));
    el.textContent = pre + (dec ? v.toFixed(dec) : fmt(v)) + suf;
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

let at = 0;
function show(k) {
  at = Math.max(0, Math.min(slides.length - 1, k));
  const s = slides[at];
  $('stage').innerHTML = s.kind === 'intro' ? introHtml() : s.kind === 'you' ? youHtml() : s.kind === 'recap' ? recapHtml() : slideHtml(s);
  $('bars').innerHTML = slides.map((_, j) => `<div class="seg ${j < at ? 'done' : j === at ? 'on' : ''}"><i></i></div>`).join('');
  $('stage').querySelectorAll('[data-count]').forEach(countUp);
  if (s.kind === 'you') bindYou();
}
$('right').onclick = () => show(at + 1);
$('left').onclick = () => show(at - 1);
document.addEventListener('keydown', e => {
  if (e.target && e.target.tagName === 'INPUT') return;
  if (['ArrowRight', ' ', 'Enter'].includes(e.key)) show(at + 1);
  if (e.key === 'ArrowLeft') show(at - 1);
});
let x0 = null;
document.addEventListener('touchstart', e => { x0 = e.touches[0].clientX; });
document.addEventListener('touchend', e => { if (x0 == null) return; const dx = e.changedTouches[0].clientX - x0; x0 = null; if (Math.abs(dx) > 60) show(at + (dx < 0 ? 1 : -1)); });
show(0);
</script>
</body>
</html>
'''


def main():
    ap = argparse.ArgumentParser(description="Build the one-off club wrapped page.")
    ap.add_argument("--names", action="store_true", help="show real member names (default: anonymised labels)")
    ap.add_argument("--data", default=".", help="folder with the tracker CSV files (default: here)")
    ap.add_argument("--out", default="wrapped.html", help="output file (default: wrapped.html)")
    args = ap.parse_args()
    data = build(Path(args.data), args.names)
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    html = TEMPLATE.replace("__DATA__", blob).replace("__TITLE__", f"{data['club']} Wrapped")
    Path(args.out).write_text(html, encoding="utf-8")
    print(f"wrote {args.out}: {len(data['slides']) + 3} slides, names {'shown' if args.names else 'hidden'}")


if __name__ == "__main__":
    main()
