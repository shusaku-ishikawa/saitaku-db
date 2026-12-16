import sqlite3
c = sqlite3.connect("data/saitaku.db")
q = lambda s: c.execute(s).fetchall()

def valid_cn(n):  # 法人番号の検査用数字（先頭1桁）を確かめる
    d = [int(x) for x in n[1:]]
    s = sum(v * (1 if i % 2 == 0 else 2) for i, v in enumerate(reversed(d)))
    return int(n[0]) == 9 - s % 9

cns = [r[0] for r in q("SELECT corporate_number FROM adoptions WHERE corporate_number IS NOT NULL")]
bad = [n for n in cns if len(n) != 13 or not valid_cn(n)]
print("法人番号:", len(cns), "件 / 検査用数字が合わない:", len(bad), bad[:5])
print("空欄  名前:", q("SELECT COUNT(*) FROM adoptions WHERE name IS NULL OR name=''")[0][0],
      " 計画名:", q("SELECT COUNT(*) FROM adoptions WHERE plan_title IS NULL OR plan_title=''")[0][0],
      " 都道府県:", q("SELECT COUNT(*) FROM adoptions WHERE prefecture IS NULL OR prefecture=''")[0][0])
print("支援機関名あり:", q("SELECT COUNT(*) FROM adoptions WHERE support_org IS NOT NULL")[0][0])
print("同じ法人が複数回採択:", q("SELECT COUNT(*) FROM (SELECT corporate_number FROM adoptions WHERE corporate_number IS NOT NULL GROUP BY 1 HAVING COUNT(*)>1)")[0][0], "社")
print("最多採択の法人:", q("SELECT name, COUNT(*) n FROM adoptions WHERE corporate_number IS NOT NULL GROUP BY corporate_number ORDER BY n DESC LIMIT 3"))
print("都道府県の表記:", len(q("SELECT DISTINCT prefecture FROM adoptions")), "種類")
