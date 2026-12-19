# Bash Proof Power Attacks

A quick bash can no longer cancel a power attack. Power attacks have to be blocked, dodged or answered with a
power bash. The rule is symmetric: it protects the player's power attacks from NPCs and NPC power attacks from the
player.

| Hit | Target is power attacking | Target is doing anything else |
|---|---|---|
| Quick bash | **no interrupt** (no stagger, no recoil) | interrupts as normal |
| Power bash | interrupts as normal | interrupts as normal |

Everything else is untouched: attacks still bounce off blocks, weapon hits still stagger through the game's (or
Blade and Blunt's) normal rules.

Author: hoskope

## Parts

| Part | What it changes | Needed |
|---|---|---|
| `BashProofPowerAttacks.dll` (SKSE) | **Vanilla engine.** When a quick bash hits a power attacker: sets the hit's vanilla stagger to 0, and drops the target's `recoilStart` / `recoilLargeStart` request for 0.3 s (the engine makes anyone bashed mid-attack recoil). | Always |
| `BashProofPowerAttacks - Blade and Blunt.esp` | **Blade and Blunt.** Overrides `MAG_StaggerControllerPerk` and adds "target is not power attacking" to its 4 quick-bash stagger entries. Power-bash entries unchanged. | With Blade and Blunt |
| `BashProofPowerAttacks - Blade and Blunt Bash Tuning.esp` | **Blade and Blunt values (optional).** Lowers how eagerly human melee NPCs bash (B&B sets these to the maximum); boss styles bash and power-bash more. Leave it out to keep B&B's own combat values. | Optional |

Both ESPs are ESL-flagged and master on `BladeAndBlunt.esp`. The DLL works for Skyrim SE and AE through Address
Library (no VR).

## Requirements

- SKSE, Address Library for SKSE Plugins
- Blade and Blunt 4.0.5 for the ESPs (built against it; see "After a Blade and Blunt update")

## Layout

```
src/main.cpp               the SKSE plugin
xmake.lua                  build (CommonLibSSE-NG, C++23)
tools/build_esp.py         builds both ESPs from your BladeAndBlunt.esp into build/esp/
tools/verify_esp.py        checks the built ESPs against BladeAndBlunt.esp (exit 1 on problems)
tools/deploy.py            verify -> back up -> copy ESPs + DLL/PDB into the MO2 mod folder
tools/bnb_compare.py       diff two Blade and Blunt installs (files, ESP records, DLL strings, BSA names, INIs)
tools/perkdump.py          readable dump of PERK / SPEL / MGEF records (needs xEdit's wbDefinitionsTES5.pas)
tools/perk_conditions.py   minimal ESP record reader the tools share
tools/paths.py             reads tools/local_paths.json
```

Built ESPs, `build/` and `backups/` are not tracked.

## Building

Setup: see the [template instructions](https://github.com/hoskonen/sse-skse-template#readme) for prerequisites.
Copy `tools/local_paths.example.json` to `tools/local_paths.json` and set your Skyrim Data folder,
`BladeAndBlunt.esp` and MO2 mod folder.

```powershell
# DLL (clear XSE_TES5_MODS_PATH so xmake doesn't auto-install into mods\BashProofPowerAttacks)
$env:XSE_TES5_MODS_PATH = ''
xmake build -y

# ESPs, check, install (refuses while Skyrim runs; backs up into backups\<timestamp>\)
python -I tools/build_esp.py
python -I tools/verify_esp.py
python -I tools/deploy.py
```

Run xmake from the repo root: the build folder follows the current directory.

## After a Blade and Blunt update

The B&B patch ESP carries a full copy of B&B's stagger perk, so it must be rebuilt from each new B&B version,
or it will undo B&B's own changes to that perk.

1. Keep a copy of the old B&B install, then compare: `python -I tools/bnb_compare.py <old_dir> <new_dir>`.
2. If `MAG_StaggerControllerPerk` (0x827) or the combat styles changed, check them with `perkdump.py`.
3. Rebuild, verify and deploy. `build_esp.py` stops if B&B's bash entries no longer look the way it expects.

## Logging

The current build is a test build: it logs every bash on the player or on a power attacker, the player's animation
events and magic effects for 1.5 s after a bash on the player, and each recoil request it sees on the player or
blocks. The recoil block (test 5, v0.0.5) is not confirmed in game yet. Log: `Documents\My Games\Skyrim Special Edition\SKSE\BashProofPowerAttacks.log`.

## Credits

- Hook site for the hit-stagger call from Poise / Poise NG (doodlum/skyrim-poise).
- Blade and Blunt by its authors; the ESPs patch it and need it installed.
