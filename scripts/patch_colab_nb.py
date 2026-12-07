import json
import os

path = os.path.join("notebooks", "train_colab.ipynb")
with open(path, "r", encoding="utf-8") as f:
    nb = json.load(f)

for cell in nb["cells"]:
    if cell.get("id") == "cell-1-setup":
        src = cell["source"]
        new_src = []
        for line in src:
            if "DATA_ZIP    =" in line:
                new_src.append("# Auto-detect dataset zip in Drive (BrainTumor.zip, 1512427.zip, or any dataset zip)\n")
                new_src.append("data_zips = [f for f in os.listdir(DRIVE_DIR) if f.endswith('.zip') and f not in ('project.zip', 'results.zip')]\n")
                new_src.append("if not data_zips:\n")
                new_src.append("    raise FileNotFoundError(f'No dataset zip found in {DRIVE_DIR}. Please upload BrainTumor.zip or 1512427.zip!')\n")
                new_src.append("DATA_ZIP = os.path.join(DRIVE_DIR, data_zips[0])\n")
                new_src.append("print(f'✓ Found dataset zip: {DATA_ZIP}')\n")
            elif "z.extractall('/content/')" in line:
                new_src.append("    names = z.namelist()\n")
                new_src.append("    if any(n.startswith('brain-tumor-patient-split/') for n in names):\n")
                new_src.append("        z.extractall('/content/')\n")
                new_src.append("    else:\n")
                new_src.append("        os.makedirs(WORK_DIR, exist_ok=True)\n")
                new_src.append("        z.extractall(WORK_DIR)\n")
            elif "mat_count = len(glob.glob" in line:
                # Add nested zip handling before counting mat files
                new_src.append("# Extract any nested zips (e.g. from Figshare 1512427.zip)\n")
                new_src.append("for nested in glob.glob(f'{DATA_DIR}/**/*.zip', recursive=True):\n")
                new_src.append("    with zipfile.ZipFile(nested, 'r') as nz:\n")
                new_src.append("        nz.extractall(DATA_DIR)\n")
                new_src.append(line)
            else:
                new_src.append(line)
        cell["source"] = new_src

with open(path, "w", encoding="utf-8") as f:
    json.dump(nb, f, indent=1)

print("Updated train_colab.ipynb successfully")
