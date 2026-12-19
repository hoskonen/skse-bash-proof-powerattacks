"""Readable dump of PERK / SPEL / MGEF records and what they point to (read-only).
python -I perkdump.py <plugin.esp> <FormID hex as stored in the file, e.g. 05000827> [...]
Perk entries: entry point name, condition tabs with function names, spell/value. Follows spells and effects."""
import os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I drops the script dir
from paths import XEDIT_DEFS
from perk_conditions import records, subrecords

if not XEDIT_DEFS or not os.path.exists(XEDIT_DEFS):
    sys.exit("set xedit_wbDefinitionsTES5 in tools/local_paths.json (xEdit source, Core/wbDefinitionsTES5.pas)")
PAS = open(XEDIT_DEFS, encoding="latin1").read()
FN = {int(a): b for a, b in re.findall(r"\(Index:\s*(\d+); Name: '(\w+)'", PAS)}
EP = re.findall(r"'([^']+)'", PAS[PAS.index("wbEntryPointsEnum := wbEnum(["):][:6000])
OPS = ["==", "!=", ">", ">=", "<", "<="]

buf = open(sys.argv[1], "rb").read()
recs = {fid: (t, data) for t, fid, data in records(buf, 0, len(buf)) if t in ("PERK", "SPEL", "MGEF")}


def name(fid):
    r = recs.get(fid)
    if not r: return f"{fid:08X}"
    ed = next((d.rstrip(b"\0").decode("latin1") for s, d in subrecords(r[1]) if s == "EDID"), "")
    return f"{fid:08X}:{ed}"


def ctda(d):
    op = d[0]; val = struct.unpack_from("<f", d, 4)[0]; func = struct.unpack_from("<H", d, 8)[0]
    p1 = struct.unpack_from("<I", d, 12)[0]; runon = struct.unpack_from("<I", d, 20)[0]
    p1s = name(p1) if p1 > 0xFFFF else str(p1)
    return f"{FN.get(func, func)}({p1s}) {OPS[(op >> 5) % 6]} {val:g}{' OR' if op & 1 else ''}{'' if runon == 0 else f' runOn={runon}'}"


seen = set()


def dump(fid, ind=""):
    if fid in seen or fid not in recs: return
    seen.add(fid); t, data = recs[fid]; follow = []
    print(f"{ind}[{t}] {name(fid)}")
    entry_tabs = None
    for s, d in subrecords(data):
        if s == "PRKE": print(f"{ind}  -- entry prio {d[2]}")
        elif s == "DATA" and t == "PERK" and len(d) == 3: print(f"{ind}     {EP[d[0]]} (tabs {d[2]})")
        elif s == "PRKC": print(f"{ind}     tab {d[0]}:")
        elif s == "CTDA": print(f"{ind}       {ctda(d)}")
        elif s == "EPFD" and len(d) == 4:
            v = struct.unpack("<I", d)[0]
            if v in recs: print(f"{ind}     -> {name(v)}"); follow.append(v)
            else: print(f"{ind}     value {struct.unpack('<f', d)[0]:g}")
        elif s == "EFID": f = struct.unpack("<I", d)[0]; print(f"{ind}  effect {name(f)}"); follow.append(f)
        elif s == "EFIT": print(f"{ind}    mag={struct.unpack_from('<f', d, 0)[0]:g} dur={struct.unpack_from('<I', d, 8)[0]}")
        elif s == "VMAD": print(f"{ind}  scripts {[x.decode() for x in re.findall(rb'MAG_[A-Za-z0-9_]+', d)]}")
        elif s == "DATA" and t == "MGEF": print(f"{ind}  archetype {struct.unpack_from('<I', d, 0x40)[0]}")
    for f in follow: dump(f, ind + "    ")


for a in sys.argv[2:]: dump(int(a, 16))
