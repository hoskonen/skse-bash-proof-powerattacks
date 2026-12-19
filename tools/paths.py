"""Paths shared by the tools.

Machine-specific paths live in tools/local_paths.json (not tracked). Copy local_paths.example.json to
local_paths.json and edit it. Everything the tools write goes inside the repo (build/esp, backups/), both ignored.
"""
import json, os, sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(TOOLS)

ESP_OUT = os.path.join(REPO, "build", "esp")
DLL_BUILD = os.path.join(REPO, "build", "windows", "x64", "releasedbg")
BACKUPS = os.path.join(REPO, "backups")

_cfg_path = os.path.join(TOOLS, "local_paths.json")
if not os.path.exists(_cfg_path):
    sys.exit(f"missing {_cfg_path}: copy local_paths.example.json to local_paths.json and edit it")
with open(_cfg_path, encoding="utf-8") as f:
    _cfg = json.load(f)

SKYRIM_DATA = _cfg["skyrim_data"]   # game Data folder (vanilla masters)
BNB_ESP = _cfg["bnb_esp"]           # BladeAndBlunt.esp the plugins are built from
MOD_DIR = _cfg["mod_dir"]           # MO2 mod folder deploy.py installs into
XEDIT_DEFS = _cfg.get("xedit_wbDefinitionsTES5")  # optional, only perkdump.py needs it
