"""取り込み用DB（data/saitaku.db）の採択と落札実績から、公開用のD1向けSQL（data/d1.sql）を作る。

公開用では個人情報を落とす:
- 法人番号がない行（個人事業主など）は名前を消す。件数の集計にだけ使う。
- 支援機関名は組織名だけ残し、個人名は「個人の認定支援機関」にまとめる。

使い方: python3 -I scripts/build_d1.py
"""
import re
import sqlite3
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "saitaku.db"
OUT = ROOT / "data" / "d1.sql"

INDIVIDUAL_SUPPORT = "個人の認定支援機関"

# 支援機関名がこれを含めば組織とみなす。含まなければ個人名として扱う（安全側に倒す）
ORG_WORDS = re.compile(
    r"株式会社|有限会社|合同会社|合資会社|合名会社|法人|銀行|信用金庫|信用組合|商工会|会議所|連合会|中央会|"
    r"事務所|センター|機構|協会|公社|財団|組合|金庫|研究所|大学|事業団|支援|経営|コンサル|オフィス|グループ|"
    r"会計|税理士|社労士|行政書士|診断士|パートナーズ|ラボ|Lab|LLC|Inc|Co\.|Ltd|ホールディングス|サポート"
)

SUBSIDIES = {
    "monodukuri": "ものづくり・商業・サービス生産性向上促進補助金",
    "jizokuka": "小規模事業者持続化補助金＜一般型・通常枠＞",
    "saikouchiku": "事業再構築補助金",
    "shinshutsu": "中小企業新事業進出補助金",
}
TRACKS = {
    ("monodukuri", "ippan"): "一般型", ("monodukuri", "global"): "グローバル展開型",
    ("monodukuri", "biz"): "ビジネスモデル構築型", ("jizokuka", "ippan"): "一般型・通常枠",
    ("saikouchiku", "ippan"): "全枠", ("shinshutsu", "ippan"): "全枠",
}

SCHEMA = """
DROP TABLE IF EXISTS adoptions;
CREATE TABLE adoptions (
  id INTEGER PRIMARY KEY,
  subsidy TEXT NOT NULL,
  track TEXT NOT NULL,
  round INTEGER NOT NULL,
  announced_on TEXT,
  district TEXT,             -- 持続化補助金の地区（商工会議所地区 / 商工会地区）
  prefecture TEXT,
  city TEXT,                 -- 市区町村（事業再構築・新事業進出だけ）
  name TEXT,                 -- 法人だけ。個人事業主などは NULL
  corporate_number TEXT,
  is_corporation INTEGER NOT NULL,
  industry TEXT,             -- 主たる業種（大分類。事業再構築の第11回以降・新事業進出だけ）
  plan_title TEXT,
  support_org TEXT,          -- 組織名、または「個人の認定支援機関」
  source_url TEXT NOT NULL
);
CREATE INDEX idx_cn ON adoptions(corporate_number);
CREATE INDEX idx_pref_round ON adoptions(prefecture, subsidy, round);
CREATE INDEX idx_support ON adoptions(support_org);
DROP TABLE IF EXISTS sources;
CREATE TABLE sources (
  subsidy TEXT, subsidy_name TEXT, track TEXT, track_name TEXT, round INTEGER,
  announced_on TEXT, records INTEGER,
  source_urls TEXT,          -- 元の一覧のURL。1回分が地域・地区ごとに分かれていれば空白区切りで複数
  ingested_on TEXT
);
DROP TABLE IF EXISTS awards;
CREATE TABLE awards (
  procurement_no TEXT NOT NULL,
  title TEXT,
  awarded_on TEXT,
  amount INTEGER,
  name TEXT,
  corporate_number TEXT NOT NULL
);
CREATE INDEX idx_awards_cn ON awards(corporate_number, awarded_on);
"""


def q(v):
    if v is None:
        return "NULL"
    if isinstance(v, int):
        return str(v)
    return "'" + str(v).replace("'", "''") + "'"


def support_label(s):
    if not s or s == "0":  # 元のPDFで支援機関なしを「0」と書いている回がある
        return None
    return s if ORG_WORDS.search(s) else INDIVIDUAL_SUPPORT


def main():
    src = sqlite3.connect(SRC)
    rows = src.execute(
        "SELECT id, subsidy, track, round, announced_on, district, prefecture, city, name, corporate_number, is_corporation,"
        " industry, plan_title, support_org, source_url FROM adoptions ORDER BY id"
    ).fetchall()
    lines = [SCHEMA]
    n_ind_support = 0
    for (i, sub, tr, rnd, ann, dist, pref, city, name, cn, is_corp, ind, plan, sup, url) in rows:
        label = support_label(sup)
        n_ind_support += label == INDIVIDUAL_SUPPORT
        vals = [i, sub, tr, rnd, ann, dist, pref, city, name if is_corp else None, cn, is_corp, ind, plan or None, label, url]
        lines.append(f"INSERT INTO adoptions VALUES ({','.join(q(v) for v in vals)});")
    today = date.today().isoformat()
    for sub, tr, rnd, ann, n, urls in src.execute(
        "SELECT subsidy, track, round, announced_on, COUNT(*), GROUP_CONCAT(DISTINCT source_url) FROM adoptions"
        " GROUP BY 1,2,3 ORDER BY 1,2,3"
    ):
        vals = [sub, SUBSIDIES[sub], tr, TRACKS[(sub, tr)], rnd, ann, n, urls.replace(",", " "), today]
        lines.append(f"INSERT INTO sources VALUES ({','.join(q(v) for v in vals)});")
    # 落札実績（scripts/ingest_rakusatsu.py で採択DBの法人に絞ったもの。落札者はすべて法人番号のある法人）
    awards = src.execute(
        "SELECT procurement_no, title, awarded_on, amount, name, corporate_number FROM awards ORDER BY corporate_number, awarded_on"
    ).fetchall()
    for vals in awards:
        lines.append(f"INSERT INTO awards VALUES ({','.join(q(v) for v in vals)});")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{OUT}: {len(rows)} 件, 落札 {len(awards)} 件, 支援機関を個人として伏せた行 {n_ind_support}")


if __name__ == "__main__":
    main()
