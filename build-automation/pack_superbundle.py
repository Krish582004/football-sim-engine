"""
VectorPitch 2027 — Python Build & Superbundle Packer (.toc + .cas)
Packages core engine configs, IFAB 2026/27 rules, and client assets into a compressed
Frostbite-style superbundle (.toc table-of-contents + .cas binary container).
"""
import json, os, zlib

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DIST_DIR = os.path.join(os.path.dirname(__file__), "dist")
os.makedirs(DIST_DIR, exist_ok=True)

ASSETS = [
    "core-sim/ifab_rules_2026_27.py",
    "core-sim-cpp/include/vectorpitch_core.hpp",
    "client-visualizer/index.html",
]

toc = {"bundle": "vectorpitch_2027_core", "compression": "zlib-level-9", "entries": []}
cas_path = os.path.join(DIST_DIR, "vectorpitch_core.cas")
toc_path = os.path.join(DIST_DIR, "vectorpitch_core.toc")

offset = 0
with open(cas_path, "wb") as cas:
    for rel in ASSETS:
        full = os.path.join(BASE_DIR, rel)
        if not os.path.exists(full):
            continue
        raw = open(full, "rb").read()
        comp = zlib.compress(raw, level=9)
        cas.write(comp)
        toc["entries"].append({
            "path": rel,
            "offset": offset,
            "compressed_bytes": len(comp),
            "raw_bytes": len(raw),
            "ratio_pct": round((len(comp) / max(1, len(raw))) * 100, 1),
        })
        offset += len(comp)

with open(toc_path, "w", encoding="utf-8") as f:
    json.dump(toc, f, indent=2)

print(f"Packed Superbundle: {len(toc['entries'])} assets -> {cas_path} ({offset} bytes)")
