"""ものづくり補助金の採択者一覧PDFを取り込み、SQLiteに正規化して入れる。

使い方: uv run --with pdfplumber python -I scripts/ingest_monodukuri.py
入力: raw/monodukuri/*.pdf と raw/monodukuri/saitaku.html（公式の回ごとの採択者数）
出力: data/saitaku.db
"""
import re
import unicodedata

import pdfplumber

from common import ROOT, clean, connect, is_corporation, replace_subsidy, valid_corporate_number

RAW = ROOT / "raw" / "monodukuri"
BASE_URL = "https://portal.monodukuri-hojo.jp/common/bunsho/"

# 見出しの表記ゆれを正規の列名にそろえる
HEADER_MAP = {
    "No": "no",
    "受付番号": "receipt_no",
    "ブロック": "block",
    "都道府県": "prefecture",
    "都道府県名": "prefecture",
    "商号又は名称": "name",
    "法人番号": "corporate_number",
    "事業計画名": "plan_title",
    "採択種類": "adoption_type",
    "認定経営革新等支援機関名": "support_org",
    "認定支援機関名": "support_org",
}

def norm_header(s):
    return HEADER_MAP.get(re.sub(r"\s+", "", s or ""))


def parse_file_name(fname):
    """ippan__16th__saitaku16ji.pdf → (track, round)"""
    kind, rnd = fname.split("__")[:2]
    n = int(re.match(r"\d+", rnd).group())
    if kind == "biz":
        return "biz", n
    return ("global" if fname.endswith("_g.pdf") else "ippan"), n


def kanji_round(s):
    s = unicodedata.normalize("NFKC", s)
    return int(re.match(r"\d+", s).group())


def wareki_to_iso(s):
    m = re.match(r"令和(\d+)年(\d+)月(\d+)日", s)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    return f"{2018 + y:04d}-{mo:02d}-{d:02d}"


def official_counts():
    """公式ページの表から、(track, round) → (発表日, 採択者数) を取る。"""
    html = (RAW / "saitaku.html").read_text(encoding="utf-8")
    out = {}
    current = None
    for tr in re.findall(r"<tr.*?</tr>", html, re.S):
        cells = [clean(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<t[dh].*?</t[dh]>", tr, re.S)]
        if not cells or not re.search(r"\d", cells[0] + (cells[1] if len(cells) > 1 else "")):
            continue
        if re.match(r"^[０-９0-9]+次$", cells[0]):
            current = {"round": kanji_round(cells[0])}
            rest = cells[1:]
            track = "global" if rest and rest[0] == "〔グローバル展開型〕" else "ippan"
            if rest and rest[0].startswith("〔"):
                rest = rest[1:]
            if len(rest) >= 3 and rest[0].startswith("令和"):
                current["date"] = wareki_to_iso(rest[0])
                out[("ippan", current["round"])] = (current["date"], int(rest[2].replace(",", "")))
        elif cells[0] == "〔グローバル展開型〕" and current:
            out[("global", current["round"])] = (current.get("date"), int(cells[2].replace(",", "")))
    return out


def recover_row(page, table, row_idx, ncols):
    """下の罫線が切れて表として読めなかった行を、同じ高さの文字を列の位置で振り分けて復元する。"""
    cells = table.rows[row_idx].cells
    ref = next((c for c in cells if c), None)
    if ref is None:
        return None
    top, bottom = ref[1], ref[3]
    col_x = [c[0] for c in table.rows[0].cells] + [page.width]
    out = [""] * ncols
    for w in page.extract_words():
        if top - 2 <= w["top"] <= bottom + 2:
            for i in range(ncols):
                if col_x[i] - 1 <= w["x0"] < col_x[i + 1] - 1:
                    out[i] = (out[i] + " " + w["text"]).strip()
    return out


def extract(pdf_path):
    rows = []
    cols = None  # 2ページ目以降に見出し行が無いファイルもあるので、ページをまたいで引き継ぐ
    with pdfplumber.open(pdf_path) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            for table_obj in page.find_tables():
                table = table_obj.extract()
                for idx, raw in enumerate(table):
                    mapped = [norm_header(c) for c in raw]
                    if "name" in mapped and "plan_title" in mapped:
                        cols = mapped  # 見出し行（ページごとに繰り返す）
                        continue
                    if cols is not None and not clean(raw[0]) and clean(raw[1]) and not any(raw[2:]):
                        raw = recover_row(page, table_obj, idx, len(raw)) or raw
                    if cols is None or not clean(raw[0]).isdigit():
                        continue
                    rec = {k: clean(v) for k, v in zip(cols, raw) if k}
                    rec["source_page"] = pno
                    rows.append(rec)
    return rows


def main():
    con = connect()
    official = official_counts()
    report, records = [], []
    for pdf_path in sorted(RAW.glob("*.pdf")):
        track, rnd = parse_file_name(pdf_path.name)
        rows = extract(pdf_path)
        date = official.get((track, rnd), (None, None))[0]
        url = BASE_URL + pdf_path.name.replace("__", "/")
        for r in rows:
            cn = re.sub(r"\D", "", r.get("corporate_number", ""))
            cn = cn if valid_corporate_number(cn) else ""  # 第12回以降、個人事業主の行に法人番号ではない番号がある
            records.append({
                "subsidy": "monodukuri", "track": track, "round": rnd, "announced_on": date,
                "receipt_no": r.get("receipt_no"), "prefecture": r.get("prefecture"), "name": r.get("name"),
                "corporate_number": cn or None, "is_corporation": int(is_corporation(r.get("name"), cn)), "plan_title": r.get("plan_title"),
                "support_org": r.get("support_org") or None, "adoption_type": r.get("adoption_type") or None,
                "source_url": url, "source_page": r["source_page"],
            })
        expected = official.get((track, rnd), (None, None))[1]
        report.append((track, rnd, len(rows), expected))
    replace_subsidy(con, "monodukuri", records)

    print(f"{'track':7} {'round':>5} {'parsed':>7} {'official':>8}  check")
    bad = 0
    for track, rnd, got, exp in sorted(report):
        ok = "-" if exp is None else ("OK" if got == exp else f"DIFF {got - exp:+d}")
        bad += ok.startswith("DIFF")
        print(f"{track:7} {rnd:5d} {got:7d} {str(exp):>8}  {ok}")
    total, corp = con.execute("SELECT COUNT(*), SUM(is_corporation) FROM adoptions WHERE subsidy = 'monodukuri'").fetchone()
    print(f"\n合計 {total} 件（法人 {corp} / 法人番号なし {total - corp}）、件数が合わない回 {bad}")


if __name__ == "__main__":
    main()
