import zipfile
import os

base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
out_zip = os.path.join(os.path.dirname(base_dir), "project.zip")

exclude_dirs = {"data", "results", "results_old", "__pycache__", ".git", ".ipynb_checkpoints", "venv"}
exclude_exts = {".pyc"}

with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk(base_dir):
        dirs[:] = [d for d in dirs if d not in exclude_dirs]
        for f in files:
            if any(f.endswith(ext) for ext in exclude_exts):
                continue
            full_path = os.path.join(root, f)
            rel_path = os.path.relpath(full_path, os.path.dirname(base_dir))
            zf.write(full_path, rel_path)

print(f"Created {out_zip} size: {os.path.getsize(out_zip) / 1024:.1f} KB")
