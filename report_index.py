"""Append-only sidecar index of generated reports: reports/index.jsonl.

One line per report file. Written by the report generators; read by the
dashboard. Reports that predate the index are picked up by filename.
"""
import json, os, re, time
from paths import REPORTS

INDEX = os.path.join(REPORTS, "index.jsonl")
_FN = re.compile(r"^(?P<stamp>\d{8}_\d{4})_(?P<val>val_)?(?P<map>.+?)(?P<coach>_rounds)?\.html$")


def append(path, **meta):
    rec = {"file": os.path.basename(path), "t": time.time()}
    rec.update({k: v for k, v in meta.items() if v is not None})
    try:
        with open(INDEX, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception:
        pass
    return rec


def _from_filename(fn):
    m = _FN.match(fn)
    if not m:
        return None
    return {"file": fn, "stamp": m["stamp"], "map": m["map"],
            "game": "valorant" if m["val"] else "cs2",
            "kind": "coach" if m["coach"] else "input",
            "t": os.path.getmtime(os.path.join(REPORTS, fn))}


def scan():
    """Merge index + filename fallback → list of report records (newest first)."""
    recs = {}
    try:
        for line in open(INDEX, encoding="utf-8"):
            try:
                r = json.loads(line)
                if os.path.exists(os.path.join(REPORTS, r["file"])):
                    recs[r["file"]] = r
            except Exception:
                continue
    except FileNotFoundError:
        pass
    for fn in os.listdir(REPORTS):
        if fn.endswith(".html") and fn not in recs:
            r = _from_filename(fn)
            if r:
                recs[fn] = r
    return sorted(recs.values(), key=lambda r: r.get("t", 0), reverse=True)


def matches():
    """Group reports by match (stamp+game+map) → dashboard rows."""
    by = {}
    for r in scan():
        key = (r.get("stamp"), r.get("game"), r.get("map"))
        m = by.setdefault(key, {"id": f"{r.get('stamp')}_{r.get('game')}_{r.get('map')}",
                                "stamp": r.get("stamp"), "game": r.get("game"),
                                "map": r.get("map"), "t": r.get("t", 0),
                                "report_url": None, "coach_url": None})
        m["t"] = max(m["t"], r.get("t", 0))
        url = "/reports/" + r["file"]
        if r.get("kind") == "coach":
            m["coach_url"] = url
        else:
            m["report_url"] = m["report_url"] or url
        for k in ("mode", "score", "kda", "first_bloods", "first_deaths"):
            if k in r:
                m[k] = r[k]
        if m["stamp"]:
            try:
                m["date"] = time.strftime("%Y-%m-%d %H:%M",
                                          time.strptime(m["stamp"], "%Y%m%d_%H%M"))
            except ValueError:
                m["date"] = m["stamp"]
    return sorted(by.values(), key=lambda m: m["t"], reverse=True)
