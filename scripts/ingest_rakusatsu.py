"""調達ポータルの落札実績オープンデータを取得し、採択DBに載っている法人の落札だけを awards 表に入れる。

使い方: python3 -I scripts/ingest_rakusatsu.py [--download]
入力: raw/rakusatsu/successful_bid_record_info_all_<年度>.zip（--download で全年度を取り直す。月次の全件版）
出力: data/saitaku.db の awards 表（毎回すべて入れ替える）

CSV はヘッダなしの8列。列の定義書は公開されていないので、中身から次のように読んでいる。
  調達案件番号 / 件名 / 落札日 / 落札価格 / 分類コード / 方式などのコード / 落札者名 / 法人番号
5・6列目のコードは意味が確かめられないので取り込まない。
"""
import csv
import io
import sys
import time
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I で動かしても common を読めるように
from common import clean, connect, valid_corporate_number  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw" / "rakusatsu"
URL = "https://api.p-portal.go.jp/pps-web-biz/UAB03/OAB0301?fileversion=v001&filename=successful_bid_record_info_all_{}.zip"
FIRST_FY = 2013

SCHEMA = """
DROP TABLE IF EXISTS awards;
CREATE TABLE awards (
  procurement_no TEXT NOT NULL,     -- 調達案件番号
  title TEXT,                       -- 件名
  awarded_on TEXT,                  -- 落札日（ISO）
  amount INTEGER,                   -- 落札価格（円）
  name TEXT,                        -- 落札者名
  corporate_number TEXT NOT NULL,
  fiscal_year INTEGER NOT NULL      -- 取り込んだファイルの年度
);
"""


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    today = date.today()
    last_fy = today.year if today.month >= 4 else today.year - 1
    for fy in range(FIRST_FY, last_fy + 1):
        req = urllib.request.Request(URL.format(fy), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=120) as r:
            body = r.read()
        if body[:2] != b"PK":
            sys.exit(f"{fy}: zip ではない応答が返った")
        (RAW / f"successful_bid_record_info_all_{fy}.zip").write_bytes(body)
        time.sleep(1)


def rows():
    for path in sorted(RAW.glob("successful_bid_record_info_all_*.zip")):
        fy = int(path.stem.rsplit("_", 1)[1])
        with zipfile.ZipFile(path) as z:
            for member in z.namelist():
                text = z.read(member).decode("utf-8-sig")
                for rec in csv.reader(io.StringIO(text)):
                    yield fy, rec


def main():
    if "--download" in sys.argv:
        download()
    con = connect()
    targets = {r[0] for r in con.execute("SELECT DISTINCT corporate_number FROM adoptions WHERE corporate_number IS NOT NULL")}
    con.executescript(SCHEMA)
    total = kept = 0
    out = []
    for fy, rec in rows():
        total += 1
        if len(rec) != 8:
            sys.exit(f"列の数が8でない行がある（{fy}年度）: {rec}")
        no, title, on, amount, _, _, name, cn = rec
        if cn not in targets or not valid_corporate_number(cn):
            continue
        kept += 1
        out.append((no, clean(title), on or None, round(float(amount)) if amount else None, clean(name), cn, fy))
    con.executemany("INSERT INTO awards VALUES (?, ?, ?, ?, ?, ?, ?)", out)
    con.execute("CREATE INDEX idx_awards_cn ON awards(corporate_number)")
    con.commit()
    companies = con.execute("SELECT COUNT(DISTINCT corporate_number) FROM awards").fetchone()[0]
    print(f"落札 {total} 件のうち、採択DBの法人の落札 {kept} 件（{companies} 社）を取り込んだ")


if __name__ == "__main__":
    main()
