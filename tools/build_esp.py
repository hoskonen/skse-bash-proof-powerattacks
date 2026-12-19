"""Build BashProofPowerAttacks' Blade and Blunt plugins (both ESL-flagged ESPs, overrides only, master BladeAndBlunt.esp).

1. "BashProofPowerAttacks - Blade and Blunt.esp"  (required with B&B)
   MAG_StaggerControllerPerk: B&B's bash stagger spells no longer apply from a quick bash to anyone who is power
   attacking (power bashes unchanged). The DLL handles the engine's own stagger; this handles B&B's spell.
2. "BashProofPowerAttacks - Blade and Blunt Bash Tuning.esp"  (optional, taste)
   B&B raises the combat-style field "Bash Power Attack Mult" (CSME float #7: how much an NPC wants to bash when its
   target starts a power attack) to 10.0 on most human melee styles. Copies each B&B CSTY override verbatim and only
   changes that one float, according to TARGET below. Leaving this plugin out = B&B's original combat values.

Usage: python -I tools/build_esp.py   (writes build/esp/)
"""
import os, struct, sys, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I drops the script dir
from paths import SKYRIM_DATA as DATA, BNB_ESP as BNB, ESP_OUT as OUT
from perk_conditions import records, subrecords

NAME_PATCH = "BashProofPowerAttacks - Blade and Blunt"
NAME_TUNING = "BashProofPowerAttacks - Blade and Blunt Bash Tuning"
# ---------- our bash settings (Bash Tuning plugin) ----------
# CSME float indices: 3 Bash Mult (bash in general), 4 Bash Recoil Mult, 5 Bash Attack Mult (bash a target that is
# attacking), 6 Bash Power Attack Mult (bash a target that starts a power attack). Bash Recoil is left as B&B has it.
BASH, BASH_RECOIL, BASH_ATTACK, BASH_POWER_ATTACK = 3, 4, 5, 6
FIELD_NAMES = {BASH: "Bash", BASH_ATTACK: "BashAttack", BASH_POWER_ATTACK: "BashPowerAttack"}

# Rule 1: where B&B RAISED a field above vanilla -> vanilla x MULT, never above B&B's value. Vanilla scales with
# enemy level (B&B flattened that), so veterans bash more than recruits. Where B&B lowered a field (Draugr, Falmer,
# bosses...) B&B's value stays.
MULT = {BASH: 2.5, BASH_ATTACK: 2.5, BASH_POWER_ATTACK: 4.0}

# Rule 2: leaders. B&B cut boss bashing to ~1.0; leaders should be the ones answering power attacks with (power)
# bashes. Fixed values, may exceed B&B. (The power-bash share of bashes comes from race attack data, ~40% for humans.)
LEADERS = {
    "csHumanBoss1H":       {BASH_ATTACK: 2.0, BASH_POWER_ATTACK: 6.0},
    "csHumanBoss2H":       {BASH_ATTACK: 2.0, BASH_POWER_ATTACK: 6.0},
    "csForswornBossMelee": {BASH_ATTACK: 2.0, BASH_POWER_ATTACK: 6.0},
}
TARGET = f"x{MULT[BASH]}/x{MULT[BASH_ATTACK]}/x{MULT[BASH_POWER_ATTACK]} of vanilla, leaders BPA 6"  # for the header


def load(path):
    buf = open(path, "rb").read()
    out, masters = {}, []
    for t, fid, data in records(buf, 0, len(buf)):
        if t == "TES4":
            masters = [d.rstrip(b"\0").decode("latin1") for s, d in subrecords(data) if s == "MAST"]
        elif t == "CSTY":
            out[fid] = data
    return masters, out


def flags_of(path, want):
    """Raw record header flags of the given CSTY form IDs (records() doesn't return them)."""
    buf = open(path, "rb").read(); res = {}
    def walk(i, end):
        while i < end:
            t = buf[i:i + 4]; size = struct.unpack_from("<I", buf, i + 4)[0]
            if t == b"GRUP":
                walk(i + 24, i + size); i += size; continue
            fl, fid = struct.unpack_from("<II", buf, i + 8)
            if fid in want: res[fid] = fl
            i += 24 + size
    walk(0, len(buf)); return res


def sub_bytes(subs):
    o = b""
    for s, d in subs:
        assert len(d) < 65536
        o += s.encode() + struct.pack("<H", len(d)) + d
    return o


def rec(t, flags, fid, subs):
    body = sub_bytes(subs)
    return t.encode() + struct.pack("<IIIIHH", len(body), flags & ~0x40000, fid, 0, 44, 0) + body


def grup(label, gtype, content):
    return b"GRUP" + struct.pack("<I", 24 + len(content)) + label + struct.pack("<iHHHH", gtype, 0, 0, 44, 0) + content


bnb_masters, bnb = load(BNB)
# vanilla value = last master that defines the record (load order of B&B's masters)
vanilla = {}
for i, m in enumerate(bnb_masters):
    p = os.path.join(DATA, m)
    if not os.path.exists(p):
        print("missing master", m); continue
    mm, recs = load(p)
    for fid, data in recs.items():
        idx = fid >> 24
        owner = mm[idx] if idx < len(mm) else m           # resolve to the defining file
        if owner in bnb_masters:
            gfid = (bnb_masters.index(owner) << 24) | (fid & 0xFFFFFF)  # into B&B's index space
            vanilla[gfid] = data

flags = flags_of(BNB, set(bnb))
out_recs, report = [], []
for fid in sorted(bnb):
    if fid >> 24 >= len(bnb_masters):
        continue  # B&B's own new styles: leave alone
    subs = list(subrecords(bnb[fid]))
    sd = dict(subs)
    edid = sd.get("EDID", b"").rstrip(b"\0").decode("latin1")
    if "CSME" not in sd or fid not in vanilla:
        continue
    van_csme = dict(subrecords(vanilla[fid])).get("CSME")
    if not van_csme or len(sd["CSME"]) < 28 or len(van_csme) < 28:
        continue
    csme = bytearray(sd["CSME"]); changes = {}
    for field, mult in MULT.items():
        cur = struct.unpack_from("<f", sd["CSME"], field * 4)[0]
        van = struct.unpack_from("<f", van_csme, field * 4)[0]
        new = cur
        if cur > van + 1e-4:                                   # rule 1: only where B&B raised it
            new = round(min(van * mult, cur), 2)
        if edid in LEADERS and field in LEADERS[edid]:          # rule 2: leaders
            new = LEADERS[edid][field]
        if abs(new - cur) > 1e-4:
            struct.pack_into("<f", csme, field * 4, new)
            changes[field] = (van, cur, new)
    if not changes:
        continue
    subs = [(s, bytes(csme) if s == "CSME" else d) for s, d in subs]
    out_recs.append(rec("CSTY", flags[fid], fid, subs))
    report.append((edid, changes))

# ---------- 2. B&B bash stagger spells vs. power attacks ----------
# MAG_StaggerControllerPerk's "Apply Bashing Spell" entries (DATA entry point 0x34) cast B&B's bash stagger and
# bash slow spells on whoever gets bashed. They only have perk-owner (basher) conditions; 4 are quick bashes
# (IsAttackType(0xF54) == 0) and 4 power bashes (== 1). We add a Target tab to the chosen entries.
#
# APPLY_TO:    "everyone" -> target IsPowerAttacking == 0
#              "player"   -> target GetIsID(Player) == 0 OR IsPowerAttacking == 0
# POWER_BASH_INTERRUPTS: True -> power bashes keep interrupting power attacks (only quick bashes are patched)
APPLY_TO = "everyone"
POWER_BASH_INTERRUPTS = True

STAGGER_PERK = 0x05000827          # in B&B's index space (index 5 = BladeAndBlunt.esp, same in our masters)
APPLY_BASHING_SPELL = 0x34
PLAYER_BASE = 0x00000007
FN_GETISID, FN_ISPOWERATTACKING, FN_ISATTACKTYPE = 72, 673, 697
POWER_BASH_TYPE = 0x00000F54       # IsAttackType parameter B&B uses for power bashes


def ctda(func, value, param1=0, or_next=False):
    """Condition: <func>(param1) == value, run on Subject, optional OR with the next one."""
    return struct.pack("<B3xfH2xIIIIi", 0x01 if or_next else 0x00, value, func, param1, 0, 0, 0, -1)


if APPLY_TO == "everyone":
    TARGET_TAB = [("PRKC", b"\x01"), ("CTDA", ctda(FN_ISPOWERATTACKING, 0.0))]
elif APPLY_TO == "player":
    TARGET_TAB = [("PRKC", b"\x01"),
                  ("CTDA", ctda(FN_GETISID, 0.0, PLAYER_BASE, or_next=True)),
                  ("CTDA", ctda(FN_ISPOWERATTACKING, 0.0))]
else:
    raise SystemExit(f"unknown APPLY_TO {APPLY_TO!r}")


def power_bash_flag(entry):
    """1 for a power-bash entry, 0 for a quick-bash entry, from B&B's IsAttackType(0xF54) owner condition."""
    for s, d in entry:
        if s == "CTDA" and struct.unpack_from("<H", d, 8)[0] == FN_ISATTACKTYPE \
                and struct.unpack_from("<I", d, 12)[0] == POWER_BASH_TYPE:
            return int(struct.unpack_from("<f", d, 4)[0])
    raise SystemExit("bash entry without B&B's IsAttackType power-bash condition; review the patch rules")


buf_bnb = open(BNB, "rb").read()
perk_data = next(d for t, f, d in records(buf_bnb, 0, len(buf_bnb)) if t == "PERK" and f == STAGGER_PERK)
perk_flags = flags_of(BNB, {STAGGER_PERK})[STAGGER_PERK]
subs = list(subrecords(perk_data)); new_subs = []; patched = {0: 0, 1: 0}; seen = {0: 0, 1: 0}
entry = None  # subrecords of the current bash entry, collected until its EPFT
for s, d in subs:
    if s == "DATA" and len(d) == 3 and d[0] == APPLY_BASHING_SPELL:
        assert d[2] == 2, "Apply Bashing Spell entry should have 2 condition tabs"
        entry = [(s, d)]; continue
    if entry is not None:
        if s == "PRKC" and d[0] == 1:
            raise SystemExit("B&B now has its own Target conditions on a bash entry; review the patch rules")
        if s == "EPFT":
            kind = power_bash_flag(entry); seen[kind] += 1
            new_subs += entry
            if kind == 0 or not POWER_BASH_INTERRUPTS:
                new_subs += TARGET_TAB; patched[kind] += 1
            entry = None
        else:
            entry.append((s, d)); continue
    new_subs.append((s, d))
assert seen == {0: 4, 1: 4}, f"expected 4 quick-bash and 4 power-bash entries, found {seen}"
out_perks = [rec("PERK", perk_flags, STAGGER_PERK, new_subs)]

MASTERS = bnb_masters + ["BladeAndBlunt.esp"]   # same index space as B&B, so form IDs copy over unchanged


def plugin_bytes(description, groups):
    nrec = sum(n for _, n, _ in groups)
    hdr = [("HEDR", struct.pack("<fII", 1.71, nrec, 0x800)), ("CNAM", b"hoskope\0"),
           ("SNAM", description.encode("utf-8") + b"\0")]
    for m in MASTERS:
        hdr += [("MAST", m.encode() + b"\0"), ("DATA", b"\0" * 8)]
    return rec("TES4", 0x200, 0, hdr) + b"".join(grup(label, 0, content) for label, _, content in groups)


outputs = {
    NAME_PATCH: plugin_bytes(
        "BashProofPowerAttacks: Blade and Blunt support. A quick bash no longer casts B&B's bash stagger on anyone "
        "who is power attacking; a power bash still does. Requires the BashProofPowerAttacks DLL.",
        [(b"PERK", len(out_perks), b"".join(out_perks))]),
    NAME_TUNING: plugin_bytes(
        f"BashProofPowerAttacks: optional Blade and Blunt bash tuning ({TARGET}; never above B&B except "
        "leaders). Leave out for B&B's original combat values.",
        [(b"CSTY", len(out_recs), b"".join(out_recs))]),
}
os.makedirs(OUT, exist_ok=True)
for name, data in outputs.items():
    open(os.path.join(OUT, name + ".esp"), "wb").write(data)
with zipfile.ZipFile(os.path.join(OUT, "BashProofPowerAttacks - Blade and Blunt plugins.zip"), "w",
                     zipfile.ZIP_DEFLATED) as z:
    for name in outputs:
        z.write(os.path.join(OUT, name + ".esp"), name + ".esp")
print("wrote:", ", ".join(n + ".esp" for n in outputs))

print(f"MAG_StaggerControllerPerk: target condition ({APPLY_TO}) added to {patched[0]} quick-bash and "
      f"{patched[1]} power-bash entries")
print(f"{len(out_recs)} combat styles patched ({TARGET})   [vanilla / B&B -> ours]")
for edid, changes in sorted(report):
    print(f"  {edid:28s} " + "  ".join(f"{FIELD_NAMES[f]} {v:.2f}/{c:.2f}->{n:.2f}" for f, (v, c, n) in sorted(changes.items())))
