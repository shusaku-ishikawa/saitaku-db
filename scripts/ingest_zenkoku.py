"""事業再構築補助金と新事業進出補助金の「採択案件一覧【全国統合版】」PDFを取り込む。

どちらも同じ形の表（エリア、都道府県、市区町村、事業者名、法人番号、主たる業種、連携体、事業計画名、
認定支援機関名、リース会社）なので、ひとつのスクリプトで扱う。

使い方: uv run --with pdfplumber python scripts/ingest_zenkoku.py [--download]
       --download を付けると、先に一覧PDFを公式サイトから取得する
入力: raw/saikouchiku/tokubetsu_allNN.pdf、raw/shinshutsu/shinjigyou_saitakukekka_NN.pdf
出力: data/saitaku.db（この2つの補助金の行だけを入れ替える）
"""
import re
import sys
import urllib.request

import pdfplumber

from common import ROOT, clean, connect, is_corporation, replace_subsidy, valid_corporate_number

# 回ごとの発表日と、発表時の採択者数（公式サイトのお知らせ・採択結果ページより）
SOURCES = {
    "saikouchiku": {
        "dir": "saikouchiku",
        "url": "https://jigyou-saikouchiku.go.jp/pdf/result/tokubetsu_all{n:02d}.pdf",
        "file": "tokubetsu_all{n:02d}.pdf",
        "rounds": {8: ("2023-04-06", 6456), 9: ("2023-06-15", 4259), 10: ("2023-09-22", 5205),
                   11: ("2024-02-13", 2437), 12: ("2024-11-08", 2031), 13: ("2025-06-30", 1101)},
    },
    "shinshutsu": {
        "dir": "shinshutsu",
        "url": "https://shinjigyou-shinshutsu.smrj.go.jp/docs/shinjigyou_saitakukekka_{n:02d}.pdf",
        "file": "shinjigyou_saitakukekka_{n:02d}.pdf",
        # 発表日は一覧PDFに書かれた「時点」の日付
        "rounds": {1: ("2025-10-01", 1118), 2: ("2026-03-31", 832), 3: ("2026-07-01", 423), 4: ("2026-09-30", 508)},
    },
}

HEADER_MAP = {
    "都道府県": "prefecture", "市区町村": "city", "事業者名": "name", "法人番号": "corporate_number",
    "主たる業種(大分類)": "industry", "連携体": "consortium", "事業計画名": "plan_title",
    "認定支援機関名": "support_org",
}


def read(path):
    """表の行を、見出しの名前をキーにした辞書で返す。見出しは各ページの先頭にある。"""
    rows = []
    with pdfplumber.open(path) as pdf:
        for page_no, page in enumerate(pdf.pages, 1):
            for table in page.extract_tables():
                header = None
                for raw in table:
                    cells = [clean(c) for c in raw]
                    if cells and cells[0] == "エリア":
                        header = [HEADER_MAP.get(re.sub(r"\s", "", c)) for c in cells]
                        continue
                    if header is None or not any(cells):
                        continue
                    rows.append((page_no, {k: v for k, v in zip(header, cells) if k}))
    return rows


def download():
    for src in SOURCES.values():
        for n in src["rounds"]:
            path = ROOT / "raw" / src["dir"] / src["file"].format(n=n)
            path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(src["url"].format(n=n), timeout=120) as r:
                path.write_bytes(r.read())
            print("取得", path.name)


def main():
    if "--download" in sys.argv:
        download()
    con = connect()
    failed = False
    for subsidy, src in SOURCES.items():
        records = []
        print(f"== {subsidy}")
        for n, (announced_on, expected) in src["rounds"].items():
            path = ROOT / "raw" / src["dir"] / src["file"].format(n=n)
            rows = read(path)
            # 連携体での申請は、構成員ごとに行が分かれていても公式の件数では1者と数える
            groups = {r["consortium"] for _, r in rows if r.get("consortium")}
            adoptions = sum(1 for _, r in rows if not r.get("consortium")) + len(groups)
            for page_no, r in rows:
                cn = r.get("corporate_number", "")
                cn = cn if valid_corporate_number(cn) else None
                records.append({
                    "subsidy": subsidy, "track": "ippan", "round": n, "announced_on": announced_on,
                    "prefecture": r.get("prefecture") or None, "city": r.get("city") or None,
                    "name": r.get("name"), "corporate_number": cn,
                    "is_corporation": int(is_corporation(r.get("name"), cn)),
                    # 回によって「卸売業、小売業」と「卸売業,小売業」が混ざるので、読点にそろえる
                    "industry": (r.get("industry") or "").replace(",", "、") or None, "plan_title": r.get("plan_title") or None,
                    "support_org": r.get("support_org") or None,
                    "source_url": src["url"].format(n=n), "source_page": page_no,
                })
            mark = "OK" if adoptions == expected else f"差 {adoptions - expected:+d}"
            print(f"  第{n}回 行{len(rows):>5} 採択(連携体=1){adoptions:>5} 公式{expected:>5} {mark}")
            # 一覧は発表後に辞退などを反映して作り直されることがあるので、減るのは許す。増えるのは読み取りの誤り
            if adoptions > expected:
                failed = True
        replace_subsidy(con, subsidy, records)
        print(f"  計 {len(records)} 行（法人番号あり {sum(1 for r in records if r['corporate_number'])}）")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
