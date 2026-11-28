import bpy
import os
import shutil

REPO_ROOT = r"C:\Users\ASUS\football-sim-engine-2027\football-sim-engine"
MODELS_DIR = os.path.join(REPO_ROOT, "client-visualizer", "models")
BACKUP_DIR = os.path.join(MODELS_DIR, "originals_backup")
os.makedirs(BACKUP_DIR, exist_ok=True)

MAX_FAST_MB = 40.0  # Skip 77-164 MB mega-files in Blender; we'll optimize those separately

def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.textures, bpy.data.images):
        for item in list(block):
            if item.users == 0:
                block.remove(item)

def collect_glbs():
    files = []
    for root, dirs, filenames in os.walk(MODELS_DIR):
        if "originals_backup" in root:
            continue
        for fn in filenames:
            if fn.lower().endswith(".glb"):
                full = os.path.join(root, fn)
                files.append((os.path.getsize(full), full))
    # Process smallest files first so fast models finish immediately
    files.sort(key=lambda x: x[0])
    return files

def optimize_glb(filepath, size_bytes):
    name = os.path.basename(filepath)
    size_mb = size_bytes / (1024 * 1024)
    rel = os.path.relpath(filepath, MODELS_DIR)
    backup_path = os.path.join(BACKUP_DIR, rel)

    if size_mb > MAX_FAST_MB:
        print(f"[SKIP >{MAX_FAST_MB:.0f}MB] {name} ({size_mb:.1f} MB) — will handle with fast CLI tool")
        return

    if os.path.exists(backup_path) and size_mb < 8.0:
        print(f"[ALREADY DONE] {name} ({size_mb:.2f} MB)")
        return

    os.makedirs(os.path.dirname(backup_path), exist_ok=True)
    if not os.path.exists(backup_path):
        shutil.copy2(filepath, backup_path)

    print(f"\n>>> Optimizing {name} ({size_mb:.2f} MB)...", flush=True)
    clear_scene()
    bpy.ops.import_scene.gltf(filepath=filepath)

    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        print(f"[WARN] No meshes found in {name}")
        return

    target_polys = 8000 if "football" in name.lower() else 45000
    total_polys = sum(len(m.data.polygons) for m in meshes)
    print(f"    Meshes: {len(meshes)} | Polygons: {total_polys:,}", flush=True)

    if total_polys > target_polys:
        ratio = max(0.05, min(0.95, target_polys / float(total_polys)))
        for m in meshes:
            if len(m.data.polygons) > 250:
                mod = m.modifiers.new(name="VP27_Decimate", type="DECIMATE")
                mod.ratio = ratio
                bpy.context.view_layer.objects.active = m
                try:
                    bpy.ops.object.modifier_apply(modifier=mod.name)
                except Exception:
                    pass

    # Re-export clean, uncompressed glTF 2.0 (.glb) compatible with Three.js r128
    bpy.ops.export_scene.gltf(
        filepath=filepath,
        export_format="GLB",
        export_draco_mesh_compression_enable=False,
        export_apply=True,
    )
    new_mb = os.path.getsize(filepath) / (1024 * 1024)
    print(f"[OK] {name}: {size_mb:.2f} MB -> {new_mb:.2f} MB", flush=True)

def main():
    glbs = collect_glbs()
    print(f"Found {len(glbs)} .glb files. Running fast pass (<= {MAX_FAST_MB:.0f} MB)...", flush=True)
    for size_bytes, path in glbs:
        try:
            optimize_glb(path, size_bytes)
        except Exception as e:
            print(f"[ERROR] {os.path.basename(path)}: {e}", flush=True)
    print("\n=== FAST PASS COMPLETE ===", flush=True)

if __name__ == "__main__":
    main()