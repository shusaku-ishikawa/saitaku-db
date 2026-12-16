"""持続化補助金＜一般型・通常枠＞の採択者一覧PDFの一覧（地区・回・地域・URL）を作り、ダウンロードする。

事務局が2つ（商工会議所地区 cci / 商工会地区 skk）あり、年度ごとにサイトが分かれている。
URLの決め方は各サイトの採択者一覧ページで確かめたもの（2026-12-16）。

使い方: python3 -I scripts/jizokuka_manifest.py [--download]
"""
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw" / "jizokuka"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"

# 商工会議所地区は9地域に分けて公表している。サイトの世代ごとに地域名のつづりが違う
REGIONS_OLD = ["hokkaido", "touhoku", "hokurikusinetsu", "kanto", "toukai", "kansai", "chuugoku", "sikoku", "kyuusyuuokinawa"]
REGIONS_R6 = ["hokkaido", "tohoku", "hokuriku", "kanto", "tokai", "kansai", "chugoku", "shikoku", "kyushu"]


def cci_urls(rnd):
    if rnd <= 7:
        regions = [r if not (rnd == 2 and r in ("kanto", "kansai")) else r + "v2" for r in REGIONS_OLD]
        return [(r, f"https://r1.jizokukahojokin.info/saitaku/doc/r1i_{rnd}_{r}.pdf") for r in regions]
    if rnd <= 11:
        return [(r, f"https://r3.jizokukahojokin.info/doc/saitaku{rnd:02d}/r3i_{rnd}_{r}.pdf") for r in REGIONS_OLD]
    if rnd <= 13:
        return [(r, f"https://r3.jizokukahojokin.info/doc/saitaku{rnd}/r4i_{rnd}_{r}.pdf") for r in REGIONS_OLD]
    if rnd <= 16:
        return [(r, f"https://s23.jizokukahojokin.info/doc/saitaku{rnd}/s23_{rnd}_{r}.pdf") for r in REGIONS_OLD]
    if rnd == 17:
        return [(r, f"https://r6.jizokukahojokin.info/doc/r6_saitaku{r}_ip17.pdf") for r in REGIONS_R6]
    return [(r, f"https://r6.jizokukahojokin.info/doc/saitaku{rnd}/r6_saitaku{r}_ip{rnd}.pdf") for r in REGIONS_R6]


def skk_urls(rnd):
    base = "https://www.jizokukanb.com/jizokuka_r1h/"
    if rnd == 1:
        return [("all", base + "1-7/doc/令和元年補正一般型採択者一覧.pdf")]  # 第1回だけ番号なし
    if rnd <= 7:
        return [("all", base + f"1-7/doc/令和元年補正一般型採択者一覧{rnd}.pdf")]
    if rnd <= 11:
        return [("all", base + f"doc/saitaku/{rnd}/令和元年補正一般型採択者一覧{rnd}.pdf")]
    if rnd == 12:
        return [("all", base + "doc/saitaku/12/【第12回】採択者リスト_一般型_商工会地区.pdf")]
    if rnd <= 16:
        return [("all", base + f"doc/saitaku/{rnd}/【第{rnd}回】_採択者リスト_商工会地区.pdf")]
    wp = "https://official.jizokukanb.com/wp-content/uploads/"
    return [("all", {17: wp + "2026/04/【商工会地区】第17回_採択者リスト.pdf",
                     18: wp + "2026/04/【商工会地区】第18回_採択者リスト.pdf",
                     19: wp + "2026/07/【商工会地区】第19回_-採択者リスト.pdf"}[rnd])]


def manifest():
    for rnd in range(1, 20):
        for region, url in cci_urls(rnd):
            yield "cci", rnd, region, url
        for region, url in skk_urls(rnd):
            yield "skk", rnd, region, url


def local_name(district, rnd, region):
    return f"{district}_{rnd:02d}_{region}.pdf"


def quote(url):
    i = url.index("/", 8)
    return url[:i] + urllib.parse.quote(url[i:])


def main():
    rows = list(manifest())
    (RAW / "manifest.tsv").write_text(
        "".join(f"{d}\t{r}\t{g}\t{u}\t{local_name(d, r, g)}\n" for d, r, g, u in rows), encoding="utf-8")
    print(f"{len(rows)} files in manifest")
    if "--download" not in sys.argv:
        return
    bad = []
    for d, r, g, u in rows:
        f = RAW / local_name(d, r, g)
        if f.exists() and f.read_bytes()[:5] == b"%PDF-":
            continue
        subprocess.run(["curl", "-sL", "-m", "120", "-A", UA, "-o", str(f), quote(u)])
        time.sleep(1)
        if not f.exists() or f.read_bytes()[:5] != b"%PDF-":
            bad.append(u)
    print(f"downloaded; not a PDF: {len(bad)}")
    for u in bad:
        print("  ", u)


if __name__ == "__main__":
    main()
