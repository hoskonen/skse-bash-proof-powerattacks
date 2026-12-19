r"""Deploy BashProofPowerAttacks (both ESPs + the DLL/PDB) into its MO2 mod folder (mod_dir in local_paths.json).

xmake's own auto-install (XSE_TES5_MODS_PATH) always uses the target name (mods\BashProofPowerAttacks), so build
with XSE_TES5_MODS_PATH cleared and deploy with this script instead.

Steps: refuse if the game runs -> run verify_esp.py (abort on failure) -> back up installed copies, the new builds and
build_esp.py to backups\<timestamp>\ -> copy -> compare SHA-256. Writes only these files into the mod folder.

Usage: python -I tools/deploy.py
"""
import hashlib, os, shutil, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # -I drops the script dir
from paths import MOD_DIR, DLL_BUILD, ESP_OUT, BACKUPS
# (source, path inside the mod folder)
FILES = [(os.path.join(ESP_OUT, n), n) for n in
         ["BashProofPowerAttacks - Blade and Blunt.esp", "BashProofPowerAttacks - Blade and Blunt Bash Tuning.esp"]]
FILES += [(os.path.join(DLL_BUILD, n), os.path.join("SKSE", "Plugins", n)) for n in
          ["BashProofPowerAttacks.dll", "BashProofPowerAttacks.pdb"]]


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


if not os.path.isdir(MOD_DIR):
    sys.exit(f"mod folder missing: {MOD_DIR}")
r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SkyrimSE.exe"], capture_output=True, text=True)
if "SkyrimSE.exe" in r.stdout:
    sys.exit("Skyrim is running: close it first")

r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "verify_esp.py")], capture_output=True, text=True)
print(r.stdout.strip())
if r.returncode != 0:
    sys.exit("verify_esp.py failed: not deploying")

todo = [(src, rel) for src, rel in FILES
        if not os.path.exists(os.path.join(MOD_DIR, rel)) or sha(os.path.join(MOD_DIR, rel)) != sha(src)]
if not todo:
    print("installed files already match the builds; nothing to do")
    sys.exit(0)

backup = os.path.join(BACKUPS, time.strftime("%Y%m%d-%H%M%S"))
os.makedirs(backup)
shutil.copy2(os.path.join(HERE, "build_esp.py"), os.path.join(backup, "build_esp.py"))  # the rules that made them
for src, rel in todo:
    installed = os.path.join(MOD_DIR, rel); n = os.path.basename(rel)
    if os.path.exists(installed):
        shutil.copy2(installed, os.path.join(backup, "installed-before-" + n))
    shutil.copy2(src, os.path.join(backup, "deployed-" + n))
    os.makedirs(os.path.dirname(installed), exist_ok=True)
    shutil.copy2(src, installed)
    if sha(installed) != sha(src):
        sys.exit(f"copy check FAILED for {rel}")
    print(f"deployed {rel}")
print(f"-> {MOD_DIR}\nbackup: {backup}")
