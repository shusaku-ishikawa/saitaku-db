-- 利用状況。日ごとの、ツールの呼び出し回数と、接続してきたクライアントの種類の数だけを数える。
-- ツールの入力（検索語や会社名）や IP アドレスは記録しない。
CREATE TABLE IF NOT EXISTS usage (
  day TEXT NOT NULL,        -- UTC の日付（YYYY-MM-DD）
  kind TEXT NOT NULL,       -- tool = ツールの呼び出し / client = initialize で名乗ったクライアント名
  name TEXT NOT NULL,       -- ツール名、またはクライアント名（例: claude-ai）
  calls INTEGER NOT NULL,
  PRIMARY KEY (day, kind, name)
);
