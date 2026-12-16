import sqlite3
c = sqlite3.connect("data/saitaku.db")
q = lambda s, *a: c.execute(s, a).fetchall()

print("【1】会社を調べる: 昭和被服総業株式会社")
for r in q("SELECT round, announced_on, plan_title, support_org FROM adoptions WHERE name=? ORDER BY round", "昭和被服総業株式会社"):
    print("  ", r)

print("\n【2】傾向: 計画名に「AI」を含む採択の推移（一般型）")
for r in q("""SELECT round, SUM(plan_title LIKE '%AI%') ai, COUNT(*) n, ROUND(100.0*SUM(plan_title LIKE '%AI%')/COUNT(*),1)
              FROM adoptions WHERE track='ippan' GROUP BY round ORDER BY round"""):
    print(f"   第{r[0]:2d}回  {r[1]:4d}/{r[2]:5d}件  {r[3]}%")

print("\n【3】支援機関: 新潟県で採択の支援件数が多い支援機関（上位8）")
for r in q("""SELECT support_org, COUNT(*) n FROM adoptions WHERE prefecture='新潟県' AND support_org IS NOT NULL
              GROUP BY support_org ORDER BY n DESC LIMIT 8"""):
    print("  ", r)

print("\n【4】一覧: 愛知県・第20回以降・計画名に「ロボット」を含む法人（先頭5件）")
for r in q("""SELECT round, name, corporate_number, plan_title FROM adoptions
              WHERE prefecture='愛知県' AND round>=20 AND track='ippan' AND is_corporation=1 AND plan_title LIKE '%ロボット%' LIMIT 5"""):
    print("  ", r)
print("   該当件数:", q("""SELECT COUNT(*) FROM adoptions WHERE prefecture='愛知県' AND round>=20 AND track='ippan'
                        AND is_corporation=1 AND plan_title LIKE '%ロボット%'""")[0][0])

print("\n【参考】支援機関名の表記ゆれ（「北洋銀行」を含む名前）")
for r in q("SELECT support_org, COUNT(*) FROM adoptions WHERE support_org LIKE '%北洋銀行%' GROUP BY 1"):
    print("  ", r)
