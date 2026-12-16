"""取り込みスクリプトの共通部分: 表の定義、文字の正規化、法人番号の検査。"""
import re
import sqlite3
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "saitaku.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS adoptions (
  id INTEGER PRIMARY KEY,
  subsidy TEXT NOT NULL,            -- 補助金のID（monodukuri / jizokuka / saikouchiku / shinshutsu）
  track TEXT NOT NULL,              -- 枠・型（ippan / global / biz）
  round INTEGER NOT NULL,           -- 締切回
  announced_on TEXT,                -- 採択発表日（ISO）
  district TEXT,                    -- 持続化補助金の地区（商工会議所地区 / 商工会地区）
  receipt_no TEXT,
  prefecture TEXT,
  city TEXT,                        -- 市区町村（載っている補助金だけ）
  name TEXT,
  corporate_number TEXT,            -- 空なら個人事業主などの法人番号なし
  is_corporation INTEGER NOT NULL,
  industry TEXT,                    -- 主たる業種（日本標準産業分類の大分類。載っている補助金だけ）
  plan_title TEXT,
  support_org TEXT,
  adoption_type TEXT,
  source_url TEXT NOT NULL,
  source_page INTEGER NOT NULL
);
"""

COLUMNS = ["subsidy", "track", "round", "announced_on", "district", "receipt_no", "prefecture", "city", "name",
           "corporate_number", "is_corporation", "industry", "plan_title", "support_org", "adoption_type",
           "source_url", "source_page"]

PREFECTURES = [
    "北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "茨城県", "栃木県", "群馬県",
    "埼玉県", "千葉県", "東京都", "神奈川県", "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県",
    "岐阜県", "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県",
    "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県", "香川県", "愛媛県", "高知県", "福岡県",
    "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県",
]


def clean(s):
    if s is None:
        return ""
    # NFKC: 「⾧」（部首用の文字）を「長」に、全角英数を半角にそろえる
    s = unicodedata.normalize("NFKC", s.replace("\n", ""))
    return re.sub(r"\s+", " ", s).strip()


def valid_corporate_number(n):
    """13桁で、先頭の検査用数字が合うときだけ法人番号とみなす。"""
    if not re.fullmatch(r"\d{13}", n or ""):
        return False
    digits = [int(x) for x in n[1:]]
    s = sum(v * (1 if i % 2 == 0 else 2) for i, v in enumerate(reversed(digits)))
    return int(n[0]) == 9 - s % 9


# 名前に法人の種類が入っていれば法人とみなす（法人番号の誤記・空欄があっても、名前を伏せる必要はない）。
# NFKC 正規化のあとなので「㈱」は「(株)」になっている
CORP_FORM = re.compile(
    r"株式会社|有限会社|合同会社|合資会社|合名会社|社団法人|財団法人|特定非営利活動法人|NPO法人|医療法人|"
    r"社会福祉法人|学校法人|宗教法人|協同組合|組合連合会|税理士法人|行政書士法人|弁護士法人|司法書士法人|"
    r"社会保険労務士法人|監査法人|土地家屋調査士法人|弁理士法人|\((株|有|同|資|名|医|社|財)\)"
)


def is_corporation(name, corporate_number):
    return bool(corporate_number) or bool(CORP_FORM.search(name or ""))


def connect():
    DB.parent.mkdir(exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    # 列を足す前に作ったDBにも、足した列を加える
    have = {r[1] for r in con.execute("PRAGMA table_info(adoptions)")}
    for col in ("city", "industry"):
        if col not in have:
            con.execute(f"ALTER TABLE adoptions ADD COLUMN {col} TEXT")
    return con


def replace_subsidy(con, subsidy, records):
    """その補助金の行だけを入れ替える（他の補助金の行は残す）。"""
    con.execute("DELETE FROM adoptions WHERE subsidy = ?", (subsidy,))
    con.executemany(
        f"INSERT INTO adoptions ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
        [tuple(r.get(c) for c in COLUMNS) for r in records],
    )
    con.commit()
