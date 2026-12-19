"""List PERK records in a plugin with their perk-level conditions (read-only)."""
import struct, sys, zlib

FUNCS = {277: "GetBaseActorValue", 14: "GetActorValue", 448: "HasPerk",
         80: "GetLevel", 74: "GetGlobalValue", 576: "GetQuestCompleted", 47: "GetItemCount"}
OPS = ["==", "!=", ">", ">=", "<", "<="]
AV = {10: "OneHanded", 11: "TwoHanded", 12: "Marksman", 13: "Block", 14: "Smithing",
      15: "HeavyArmor", 16: "LightArmor", 17: "Pickpocket", 18: "Lockpicking", 19: "Sneak",
      20: "Alchemy", 21: "Speechcraft", 22: "Alteration", 23: "Conjuration",
      24: "Destruction", 25: "Illusion", 26: "Restoration", 27: "Enchanting"}


def subrecords(data):
    i, big = 0, None
    while i + 6 <= len(data):
        t = data[i:i + 4].decode("latin1"); size = struct.unpack_from("<H", data, i + 4)[0]; i += 6
        if t == "XXXX":
            big = struct.unpack_from("<I", data, i)[0]; i += size; continue
        if big is not None:
            size, big = big, None
        yield t, data[i:i + size]; i += size


def records(buf, start, end):
    i = start
    while i < end:
        t = buf[i:i + 4].decode("latin1")
        size = struct.unpack_from("<I", buf, i + 4)[0]
        if t == "GRUP":
            yield from records(buf, i + 24, i + size); i += size; continue
        flags, fid = struct.unpack_from("<II", buf, i + 8)
        data = buf[i + 24:i + 24 + size]
        if flags & 0x40000:
            data = zlib.decompress(data[4:])
        yield t, fid, data
        i += 24 + size


def main(path, name_filter=""):
    buf = open(path, "rb").read()
    masters = []
    for t, fid, data in records(buf, 0, len(buf)):
        if t == "TES4":
            masters = [d.rstrip(b"\0").decode("latin1") for s, d in subrecords(data) if s == "MAST"]
            print("Masters:", masters); continue
        if t != "PERK":
            continue
        edid = full = ""; conds = []; nnam = None; data_ = None; in_effects = False
        for s, d in subrecords(data):
            if s == "EDID": edid = d.rstrip(b"\0").decode("latin1")
            elif s == "FULL": full = d.rstrip(b"\0").decode("latin1", "replace") if len(d) != 4 else f"<lstring {struct.unpack('<I', d)[0]}>"
            elif s == "PRKE": in_effects = True
            elif s == "NNAM": nnam = struct.unpack("<I", d)[0]
            elif s == "DATA" and not in_effects: data_ = d.hex()
            elif s == "CTDA" and not in_effects:
                op = d[0]; func = struct.unpack_from("<H", d, 8)[0]
                p1, p2, runon, ref = struct.unpack_from("<IIII", d, 12)
                use_global = op & 0x04
                val = f"GLOBAL {struct.unpack_from('<I', d, 4)[0]:08X}" if use_global else struct.unpack_from("<f", d, 4)[0]
                fn = FUNCS.get(func, f"func#{func}")
                arg = AV.get(p1, p1) if func in (14, 277) else f"{p1:08X}"
                conds.append(f"{fn}({arg}) {OPS[(op >> 5) % 6]} {val}{' OR' if op & 1 else ''} runOn={runon}")
        if name_filter.lower() not in (edid + full).lower():
            continue
        print(f"{fid:08X} {edid} | {full} | NNAM={nnam and f'{nnam:08X}'} DATA={data_}")
        for c in conds or ["<no perk conditions>"]:
            print("    ", c)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "")
