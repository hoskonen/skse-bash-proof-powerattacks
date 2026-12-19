"""Compare two Blade and Blunt installs (read-only): file hashes, ESP records, DLL strings, BSA file lists.
python -I tools/bnb_compare.py <old_bnb_dir> <new_bnb_dir>"""
import hashlib, os, re, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I drops the script dir
from perk_conditions import records, subrecords

old, new = sys.argv[1], sys.argv[2]


def files(root):
    out = {}
    for r, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(r, f); rel = os.path.relpath(p, root)
            if rel.lower() != "meta.ini":
                out[rel.lower()] = p
    return out


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()[:12]


fo, fn = files(old), files(new)
print("== files")
for rel in sorted(set(fo) | set(fn)):
    if rel not in fo: print("  NEW     ", rel)
    elif rel not in fn: print("  REMOVED ", rel)
    elif sha(fo[rel]) != sha(fn[rel]): print("  CHANGED ", rel, os.path.getsize(fo[rel]), "->", os.path.getsize(fn[rel]))


def esp_records(p):
    buf = open(p, "rb").read(); out = {}
    for t, fid, data in records(buf, 0, len(buf)):
        if t == "TES4": continue
        ed = next((d.rstrip(b"\0").decode("latin1") for s, d in subrecords(data) if s == "EDID"), "")
        out[(t, fid)] = (ed, data)
    return out


ro, rn = esp_records(fo["bladeandblunt.esp"]), esp_records(fn["bladeandblunt.esp"])
print("\n== BladeAndBlunt.esp records")
for k in sorted(set(ro) | set(rn)):
    t, fid = k
    if k not in ro: print(f"  NEW      {t} {fid:08X} {rn[k][0]}")
    elif k not in rn: print(f"  REMOVED  {t} {fid:08X} {ro[k][0]}")
    elif ro[k][1] != rn[k][1]:
        so, sn = list(subrecords(ro[k][1])), list(subrecords(rn[k][1]))
        if [s for s, _ in so] != [s for s, _ in sn]:
            what = f"layout {len(so)}->{len(sn)} subrecords"
        else:
            what = "changed " + ",".join(sorted({s for (s, a), (_, b) in zip(so, sn) if a != b}))
        print(f"  CHANGED  {t} {fid:08X} {rn[k][0]}: {what}")


def strings(p):
    return set(re.findall(rb"[\x20-\x7e]{8,}", open(p, "rb").read()))


dll = "skse\\plugins\\bladeandblunt.dll"
if dll in fo and dll in fn and sha(fo[dll]) != sha(fn[dll]):
    so, sn = strings(fo[dll]), strings(fn[dll])
    print("\n== DLL strings only in NEW")
    for s in sorted(sn - so)[:80]: print("  +", s.decode())
    print("== DLL strings only in OLD")
    for s in sorted(so - sn)[:80]: print("  -", s.decode())


def bsa_names(p):
    """File names from a BSA v104/105 (names block); good enough to see added/removed scripts."""
    b = open(p, "rb").read()
    if b[:4] != b"BSA\0": return set()
    ver, off, flags, nfold, nfile, foldlen, filelen = struct.unpack_from("<7I", b, 4)
    names = b[-filelen:] if False else None
    # file name block follows folder records + folder name/file records; scan for the null-separated name block
    blob = b[off:]
    cands = re.findall(rb"[a-z0-9_\\.\- ]{3,}\.(?:pex|psc|hkx|nif|dds|wav|xwm|fuz|seq|txt|xml|swf)\x00", blob[: 4 * 1024 * 1024], re.I)
    return {c[:-1].decode("latin1").lower() for c in cands}


bsa = "bladeandblunt.bsa"
if bsa in fo and bsa in fn and sha(fo[bsa]) != sha(fn[bsa]):
    bo, bn = bsa_names(fo[bsa]), bsa_names(fn[bsa])
    print(f"\n== BSA names: old {len(bo)}, new {len(bn)}")
    for s in sorted(bn - bo): print("  + ", s)
    for s in sorted(bo - bn): print("  - ", s)

for ini in [k for k in fn if k.endswith(".ini") and k in fo and sha(fo[k]) != sha(fn[k])]:
    print(f"\n== {ini} diff")
    a = open(fo[ini], encoding="utf-8", errors="replace").read().splitlines()
    b = open(fn[ini], encoding="utf-8", errors="replace").read().splitlines()
    for line in b:
        if line not in a: print("  +", line)
    for line in a:
        if line not in b: print("  -", line)
