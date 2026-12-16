"""持続化補助金の各回のPDF作成日（メタデータ）を見て、採択発表日の推定に使えるか確かめる。"""
import re, sys
from collections import defaultdict
import pypdf
sys.path.insert(0, "scripts")
from ingest_jizokuka import load_manifest, RAW
dates = defaultdict(list)
for d, r, g, u, f in load_manifest():
    info = pypdf.PdfReader(RAW / f).metadata or {}
    for k in ("/CreationDate", "/ModDate"):
        m = re.match(r"D:(\d{4})(\d{2})(\d{2})", str(info.get(k, "")))
        if m: dates[(r, k)].append("-".join(m.groups()))
for r in range(1, 20):
    c, mo = sorted(dates[(r, "/CreationDate")]), sorted(dates[(r, "/ModDate")])
    print(r, "created:", (c[0], c[-1]) if c else None, "modified:", (mo[0], mo[-1]) if mo else None)
