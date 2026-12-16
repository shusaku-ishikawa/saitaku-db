"""持続化補助金＜一般型・通常枠＞の採択者一覧PDFを取り込む。

使い方: uv run --with pdfplumber python scripts/ingest_jizokuka.py
入力: raw/jizokuka/manifest.tsv と、そこに載ったPDF（scripts/jizokuka_manifest.py --download で取得）
      raw/jizokuka/expected_counts.tsv（回ごとの採択件数。照合用）

一覧の列は年度・地区で違う（番号の有無、「会社名」「事業者名（屋号）」、空の列など）ので、
見出しの名前ではなく中身で列を決める: 都道府県名の列、その次が事業者名、
13桁の数字か「－」の列が法人番号、最後の空でない列が補助事業名。
"""
import re
import sys
from concurrent.futures import ProcessPoolExecutor

import pdfplumber

from common import PREFECTURES, ROOT, clean, connect, is_corporation, replace_subsidy, valid_corporate_number

RAW = ROOT / "raw" / "jizokuka"
DISTRICTS = {"cci": "商工会議所地区", "skk": "商工会地区"}
PREF_SET = set(PREFECTURES)
NO_NUMBER = re.compile(r"^[-－ー―‐−]?$")  # 法人番号の欄が空、または「－」


def parse_row(cells):
    """1行のセルから (都道府県, 事業者名, 法人番号, 補助事業名) を取り出す。データ行でなければ None。"""
    cells = [clean(c) for c in cells]
    pi = next((i for i, c in enumerate(cells) if c in PREF_SET), None)
    if pi is None or pi + 1 >= len(cells):
        return None
    rest = cells[pi + 1:]
    name = rest[0]
    # 法人番号の欄: 事業者名の後ろで、13桁の数字か「－」か空のもの。補助事業名は最後の空でない欄
    num_idx = next((i for i, c in enumerate(rest[1:], start=1) if re.fullmatch(r"\d{13}", c) or NO_NUMBER.match(c)), None)
    tail = rest[num_idx + 1:] if num_idx is not None else rest[1:]
    plan = next((c for c in reversed(tail) if c), "")
    number = rest[num_idx] if num_idx is not None else ""
    if not name and not plan:
        return None
    return cells[pi], name, number, plan


def extract(path):
    rows = []
    with pdfplumber.open(path) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            for table in page.extract_tables():
                for raw in table:
                    parsed = parse_row(raw)
                    if parsed:
                        rows.append((*parsed, pno))
    return rows


def load_manifest():
    out = []
    for line in (RAW / "manifest.tsv").read_text(encoding="utf-8").splitlines():
        district, rnd, region, url, fname = line.split("\t")
        out.append((district, int(rnd), region, url, fname))
    return out


def load_expected():
    exp = {}
    for line in (RAW / "expected_counts.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            rnd, n, _ = line.split("\t", 2)
            exp[int(rnd)] = int(n)
    return exp


def load_dates():
    out = {}
    for line in (RAW / "announced_dates.tsv").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            rnd, date, basis = line.split("\t")
            out[int(rnd)] = (date, basis)
    return out


def work(item):
    district, rnd, region, url, fname = item
    return item, extract(RAW / fname)


def main():
    items = load_manifest()
    records, per_round = [], {}
    dates = load_dates()
    with ProcessPoolExecutor() as ex:
        for (district, rnd, region, url, fname), rows in ex.map(work, items):
            per_round.setdefault(rnd, {"cci": 0, "skk": 0})[district] += len(rows)
            for pref, name, number, plan, pno in rows:
                cn = re.sub(r"\D", "", number)
                cn = cn if valid_corporate_number(cn) else ""
                records.append({
                    "subsidy": "jizokuka", "track": "ippan", "round": rnd, "announced_on": dates[rnd][0],
                    "district": DISTRICTS[district], "prefecture": pref, "name": name or None,
                    "corporate_number": cn or None, "is_corporation": int(is_corporation(name, cn)),
                    "plan_title": plan or None, "source_url": url, "source_page": pno,
                })
    con = connect()
    replace_subsidy(con, "jizokuka", records)

    expected = load_expected()
    print(f"{'round':>5} {'cci':>6} {'skk':>6} {'total':>6} {'expected':>8}  check")
    bad = 0
    for rnd in sorted(per_round):
        c = per_round[rnd]
        tot = c["cci"] + c["skk"]
        exp = expected.get(rnd)
        ok = "-" if exp is None else ("OK" if tot == exp else f"DIFF {tot - exp:+d}")
        bad += ok.startswith("DIFF")
        print(f"{rnd:5d} {c['cci']:6d} {c['skk']:6d} {tot:6d} {str(exp):>8}  {ok}")
    total, corp = con.execute("SELECT COUNT(*), SUM(is_corporation) FROM adoptions WHERE subsidy='jizokuka'").fetchone()
    print(f"\n合計 {total} 件（法人 {corp} / 法人番号なし {total - corp}）、件数が合わない回 {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
