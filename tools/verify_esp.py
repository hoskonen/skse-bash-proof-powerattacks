"""Check both built plugins against BladeAndBlunt.esp. Exit code 1 on any problem.

- each: parses, ESL flag, masters = B&B's masters + BladeAndBlunt.esp, HEDR record count matches, only expected types
- Blade and Blunt.esp: only MAG_StaggerControllerPerk; identical to B&B except one inserted Target tab
  (PRKC 01 + CTDA IsPowerAttacking == 0) on each of the 4 quick-bash entries
- Bash Tuning.esp: only CSTY; each identical to B&B except CSME float #7 (Bash Power Attack Mult)
"""
import os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I drops the script dir
from paths import BNB_ESP as BNB, ESP_OUT as OUT
from perk_conditions import records, subrecords

PATCH = os.path.join(OUT, "BashProofPowerAttacks - Blade and Blunt.esp")
TUNING = os.path.join(OUT, "BashProofPowerAttacks - Blade and Blunt Bash Tuning.esp")
STAGGER_PERK = 0x05000827
bad = 0


def problem(msg):
    global bad
    print("  PROBLEM:", msg); bad += 1


def grab(path):
    buf = open(path, "rb").read(); hdr = None; recs = {}
    for t, fid, data in records(buf, 0, len(buf)):
        if t == "TES4":
            hdr = (struct.unpack_from("<I", buf, 8)[0], list(subrecords(data)))
        else:
            recs[(t, fid)] = list(subrecords(data))
    return hdr, recs


_, bnb = grab(BNB)
bnb_buf = open(BNB, "rb").read()
bnb_masters = next([d.rstrip(b"\0").decode() for s, d in subrecords(data) if s == "MAST"]
                   for t, f, data in records(bnb_buf, 0, len(bnb_buf)) if t == "TES4")


def check_header(name, path, allowed_type):
    (flags, h), recs = grab(path)
    masters = [d.rstrip(b"\0").decode() for s, d in h if s == "MAST"]
    count = struct.unpack_from("<I", dict(h)["HEDR"], 4)[0]
    print(f"{name}: {len(recs)} records, ESL={bool(flags & 0x200)}")
    if not flags & 0x200: problem("not ESL-flagged")
    if masters != bnb_masters + ["BladeAndBlunt.esp"]: problem(f"masters {masters}")
    if count != len(recs): problem(f"HEDR says {count} records, file has {len(recs)}")
    types = {t for t, _ in recs}
    if types != {allowed_type}: problem(f"record types {types}, expected only {allowed_type}")
    return recs


# ---------- Bash Tuning: CSTY ----------
# Only CSME floats 3 (Bash), 5 (Bash Attack), 6 (Bash Power Attack) may change; never above B&B except leaders.
LEADERS = {"csHumanBoss1H", "csHumanBoss2H", "csForswornBossMelee"}
tuning = check_header("Bash Tuning", TUNING, "CSTY")
raised = 0
for (t, fid), subs in tuning.items():
    ref = bnb[(t, fid)]
    edid = dict(ref)["EDID"].rstrip(b"\0").decode()
    if [s for s, _ in subs] != [s for s, _ in ref]:
        problem(f"subrecord layout differs {fid:08X}"); continue
    for (s, a), (_, b) in zip(subs, ref):
        if a == b: continue
        if s != "CSME":
            problem(f"unexpected change {fid:08X} {s}"); continue
        diff = [i for i in range(len(a) // 4) if a[i*4:i*4+4] != b[i*4:i*4+4]]
        if not set(diff) <= {3, 5, 6}:
            problem(f"{edid}: CSME floats changed outside the bash fields {diff}")
        for i in diff:
            mine_v, bnb_v = struct.unpack_from("<f", a, i * 4)[0], struct.unpack_from("<f", b, i * 4)[0]
            if mine_v > bnb_v + 1e-4:
                if edid in LEADERS: raised += 1
                else: problem(f"{edid}: field {i} {mine_v:.2f} is above B&B's {bnb_v:.2f}")
print(f"  leader values above B&B (allowed): {raised}")


# ---------- Blade and Blunt: PERK ----------
def is_ctda(d, func, value, p1=0, op=0x00):
    return (d[0] == op and struct.unpack_from("<H", d, 8)[0] == func
            and struct.unpack_from("<I", d, 12)[0] == p1 and struct.unpack_from("<f", d, 4)[0] == value)


patch = check_header("Blade and Blunt", PATCH, "PERK")
if set(patch) != {("PERK", STAGGER_PERK)}:
    problem(f"expected only MAG_StaggerControllerPerk, found {[hex(f) for _, f in patch]}")
else:
    mine_p, ref_p = patch[("PERK", STAGGER_PERK)], bnb[("PERK", STAGGER_PERK)]
    stripped, i, inserted, wrong_kind = [], 0, 0, 0
    entry_kind = None   # IsAttackType(0xF54) value of the current entry (0 quick bash, 1 power bash)
    while i < len(mine_p):
        s, d = mine_p[i]
        if s == "DATA" and len(d) == 3:
            entry_kind = None
        if s == "CTDA" and struct.unpack_from("<H", d, 8)[0] == 697 and struct.unpack_from("<I", d, 12)[0] == 0xF54:
            entry_kind = int(struct.unpack_from("<f", d, 4)[0])
        if s == "PRKC" and d == b"\x01" and i + 2 < len(mine_p) and mine_p[i + 1][0] == "CTDA" \
                and mine_p[i + 2][0] == "EPFT" and is_ctda(mine_p[i + 1][1], 673, 0.0):
            inserted += 1
            if entry_kind != 0:
                wrong_kind += 1
            i += 2; continue
        stripped.append((s, d)); i += 1
    print(f"  perk target tabs inserted: {inserted} (on non-quick-bash entries: {wrong_kind})")
    if inserted != 4 or wrong_kind: problem("expected 4 inserted target tabs, all on quick-bash entries")
    if stripped != ref_p: problem("PERK differs from B&B beyond the inserted conditions")

print("OK" if bad == 0 else f"{bad} problems")
sys.exit(1 if bad else 0)
