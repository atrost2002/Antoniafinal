#!/usr/bin/env python3
"""Aktualisiert logbuch.md + terminal-verlauf.log aus dem Vibe-Session-Journal.

Aufruf:  python3 scripts/update_logs.py [CUTOFF_SEQ] [TERM_LAST_TS]
Ohne Argumente wird der letzte Stand aus den Dateien selbst ermittelt.
"""
import json, glob, datetime, re, bisect, sys, os

S = "/home/vscode/.vibe/logs/session/unified/cd94c1a3-d7e8-4dd6-5bc4-d15c7e2b7603"
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def ts(ms):
    try: return datetime.datetime.fromtimestamp(ms/1000).strftime("%Y-%m-%d %H:%M:%S")
    except Exception: return "?"

# Cutoffs aus den bestehenden Dateien ermitteln
logbuch_p = os.path.join(REPO, "logbuch.md")
term_p = os.path.join(REPO, "terminal-verlauf.log")
c = open(logbuch_p).read()
m = re.findall(r"Journal seq (\d+)", c)
CUTOFF_SEQ = int(sys.argv[1]) if len(sys.argv) > 1 else (int(max(m)) if m else 0)
c2 = open(term_p).read()
m2 = re.search(r"# Stand: ([0-9\- :]+) · Events: (\d+)", c2)
TERM_LAST = datetime.datetime.strptime(sys.argv[2], "%Y-%m-%d %H:%M:%S") if len(sys.argv) > 2 else (
    datetime.datetime.strptime(m2.group(1), "%Y-%m-%d %H:%M:%S") if m2 else datetime.datetime(2026,12,19))
TERM_LAST_TS = TERM_LAST.timestamp()*1000
BASE_EVENTS = int(m2.group(2)) if m2 else 0
m3 = re.search(r"Einträge: (\d+)", c)
BASE_EINTR = int(m3.group(1)) if m3 else 0

recs = []
for f in sorted(glob.glob(S + "/journal/*.jsonl")):
    for line in open(f):
        try: recs.append(json.loads(line))
        except Exception: pass
recs.sort(key=lambda r: r.get("sequence", 0))

anchors = []
for r in recs:
    seq = r.get("sequence", 0); p = r.get("payload", {})
    ms = (p.get("determinism") or {}).get("time_unix_ms")
    if not ms and r.get("type") == "projection_delta":
        for d in p.get("delta", []):
            e = d.get("entry", {})
            if e.get("createdAt"): ms = e["createdAt"]; break
    if ms: anchors.append((seq, ms))
anchors.sort()
a_seq = [a[0] for a in anchors]
def est_ms(seq):
    i = bisect.bisect_left(a_seq, seq)
    return anchors[i][1] if i < len(anchors) else (anchors[-1][1] if anchors else 0)

events, msgs = [], {}
for r in recs:
    seq = r.get("sequence", 0)
    if seq <= CUTOFF_SEQ: continue
    t = r.get("type"); p = r.get("payload", {})
    if t == "projection_delta":
        for d in p.get("delta", []):
            e = d.get("entry", {})
            if d.get("op") in ("append_entry", "update_entry") and e.get("type") == "message":
                eid = e.get("id")
                if eid not in msgs:
                    msgs[eid] = {"entry": e}; events.append((seq, "msg", eid))
                else:
                    msgs[eid]["entry"] = e
    elif t == "action_intent" and p.get("kind") == "tool":
        call = p.get("request", {}).get("call", {})
        if str(call.get("name", "")).startswith(("file_system.bash", "process.")):
            events.append((seq, "tool", {"name": call.get("name"), "args": call.get("arguments", {}), "seq": seq}))

lines, count_new = [], 0
for seq, kind, payload in sorted(events, key=lambda x: x[0]):
    if kind == "msg":
        e = msgs[payload]["entry"]
        text = "\n".join(b.get("text", "") for b in (e.get("content") or []) if b.get("type") == "text")
        if not text.strip(): continue
        count_new += 1
        if e.get("role") == "user":
            lines.append(f"\n## Nutzer — (Journal seq {seq})\n\n{text}\n")
        else:
            lines.append(f"\n## Assistent (Vibe) — {ts(e.get('createdAt'))}\n\n{text}\n")
    else:
        args = json.dumps(payload["args"], ensure_ascii=False)
        if len(args) > 400: args = args[:400] + " …[gekürzt]"
        lines.append(f"\n**Tool-Aufruf:** `{payload['name']}` — Journal seq {payload['seq']}\n```\n{args}\n```\n")

c = open(logbuch_p).read() + "".join(lines)
c = re.sub(r"Einträge: \d+", f"Einträge: {BASE_EINTR + count_new}", c, count=1)
open(logbuch_p, "w").write(c)
print("logbuch: +" + str(count_new))

tev = []
for r in recs:
    p = r.get("payload", {})
    if r.get("type") != "action_intent" or p.get("kind") not in ("tool", "process", "filesystem"): continue
    ms = est_ms(r.get("sequence", 0))
    if ms <= TERM_LAST_TS: continue
    call = p.get("request", {}).get("call", {})
    tev.append((ms, r.get("sequence", 0), call.get("name") or p.get("kind"), call.get("arguments", {})))
tev.sort(key=lambda x: (x[0], x[1]))
tlines = []
for ms, seq, name, args in tev:
    try: a = json.dumps(args, ensure_ascii=False)
    except Exception: a = str(args)
    if len(a) > 400: a = a[:400] + " …[gekürzt]"
    tlines.append(f"\n$ [{datetime.datetime.fromtimestamp(ms/1000).strftime('%H:%M:%S')}] {name}: {a}\n")
c2 = open(term_p).read()
stand = datetime.datetime.fromtimestamp(tev[-1][0]/1000).strftime("%Y-%m-%d %H:%M:%S") if tev else m2.group(1)
c2 = re.sub(r"# Stand: [0-9\- :]+ · Events: \d+", f"# Stand: {stand} · Events: {BASE_EVENTS + len(tlines)}", c2, count=1)
open(term_p, "w").write(c2 + "".join(tlines))
print("terminal: +" + str(len(tlines)) + ", Stand " + stand)
