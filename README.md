# 補助金採択実績DB（saitaku-db）

中小企業庁の補助金に「どの会社が、いつ、どんな事業計画で採択されたか」を、Claude などの AI から直接調べられる MCP サーバーです。無料で使えます。

- ものづくり補助金（46,854件）、小規模事業者持続化補助金（142,326件）、事業再構築補助金（17,743件）、中小企業新事業進出補助金（2,881件）の採択実績、約21万件（2020年〜）
- 補助金と回をまたいで、法人番号で1社の採択歴をまとめて引ける
- 採択された会社が国の調達を落札した実績（調達ポータル、2014年度〜）も一緒に返す
- 「愛知県でAI関連の計画で採択された会社」「生成AIを使った計画は増えているか」のような質問に答えられる

運営: [データ工房](https://datakoubou.dev/)

## 使い方

エンドポイント: `https://saitaku.datakoubou.dev/mcp`（認証なし）

**Claude.ai・デスクトップ版**: [Claude のコネクタディレクトリ](https://claude.ai/directory/japan-subsidy-awards)から追加する。

**Claude Code**:
```bash
claude mcp add --transport http --scope user saitaku https://saitaku.datakoubou.dev/mcp
```

ほかの MCP クライアント（Cursor など）でも、Streamable HTTP の MCP サーバーとして同じ URL を登録すれば使えます。

### 質問の例
- 「〇〇株式会社は補助金に採択されたことがある？」
- 「大阪で飲食店が持続化補助金で採択された計画には、どんなものが多い？」
- 「ものづくり補助金で、AIを使った計画はどれくらい増えている？」
- 「新潟県で、ものづくり補助金の採択を多く支援している支援機関は？」

## ツール
| ツール | 用途 |
|---|---|
| `lookup_company` | 法人番号か会社名から、その会社の採択歴と国の落札実績 |
| `search_adoptions` | 都道府県・事業計画名の語・時期・補助金で、採択された法人を検索 |
| `adoption_trends` | 事業計画名に特定の語を含む採択が、回ごとに何件・何%あったか |
| `support_org_stats` | 支援機関ごとの採択支援件数（ものづくり・事業再構築・新事業進出） |
| `list_sources` | 収録している補助金・回・件数・元の一覧の URL |

## 収録データ
| 補助金 | 範囲 | 件数 | 照合 |
|---|---|---|---|
| ものづくり・商業・サービス生産性向上促進補助金 | 一般型 第1〜23回、グローバル展開型 第4〜13回、ビジネスモデル構築型 第1〜4回 | 46,854 | 一般型・グローバル展開型の全33回で公式の採択者数と一致 |
| 小規模事業者持続化補助金＜一般型・通常枠＞ | 第1〜19回（商工会議所地区・商工会地区） | 142,326 | 19回中17回で公表の採択件数と一致（第2回は8件、第17回は1件、公開中の一覧のほうが少ない） |
| 事業再構築補助金 | 第8〜13回（第1〜7回は公式サイトに一覧が残っていない） | 17,743 | 公開中の一覧は2026年11月13日時点で作り直されたもので、発表時の採択者数より約2割少ない（辞退などで外れたとみられる） |
| 中小企業新事業進出補助金 | 第1〜4回 | 2,881 | 全4回で公式の採択者数と一致 |

- 法人番号は、検査用数字が合うものだけを載せています。
- 市区町村は事業再構築・新事業進出、主たる業種は事業再構築の第11回以降と新事業進出だけに載っています。
- 持続化補助金の採択発表日は、第8・17・18・19回が中小企業庁の発表日、それ以外は一覧 PDF の作成日から推定した日付です。

### 国の落札実績
- 調達ポータルの落札実績オープンデータ（2014年度〜、全318,648件）のうち、採択DBの法人と法人番号が一致した 12,032件（1,278社）を載せています。
- 政府電子調達を通った国の案件だけで、自治体の入札は入っていません。
- 落札価格は、単価契約だと1単位あたりの価格です。

### 出典
次の事業者が公表する採択者一覧を加工して作成しています。各行の `source_url` が元の一覧です。
- ものづくり補助金: 全国中小企業団体中央会（ものづくり補助金事務局）
- 小規模事業者持続化補助金: 商工会議所地区 小規模事業者持続化補助金＜一般型 通常枠＞事務局、商工会地区 小規模事業者持続化補助金事務局
- 事業再構築補助金: 事業再構築補助金事務局（株式会社パソナ）
- 中小企業新事業進出補助金: 新事業進出補助金事務局（独立行政法人中小企業基盤整備機構）
- 国の落札実績: 調達ポータル（https://www.p-portal.go.jp/）の落札実績オープンデータ（デジタル庁）を加工して作成（政府標準利用規約 第2.0版）

### 個人情報の扱い
元の一覧には載っていますが、このデータベースでは次の情報を返しません（件数の集計には含めます）。
- 法人番号がない採択者（個人事業主など）の名前
- 個人で登録している認定支援機関の氏名

### 利用状況の記録と制限
- 日ごとの、ツールの呼び出し回数と、接続してきたクライアントの名前だけを数えています。検索した語や会社名、IP アドレスは記録しません。
- 同じ IP からのリクエストは1分あたり120回までです。

掲載内容の誤りや削除の依頼は、contact@datakoubou.dev か GitHub の Issue でお知らせください。プライバシーポリシー: https://datakoubou.dev/privacy

---

## 開発

### データを作る
元の PDF と HTML はリポジトリに入れていません（各事務局のサイトから取得します）。`data/` も取り込みで作り直せるので入れていません。

```bash
# 1. 採択者一覧を取得して取り込む（→ data/saitaku.db。補助金ごとに行を入れ替える）
python3 -I scripts/monodukuri_download.py                  # ものづくり補助金: PDF 37ファイル
uv run --with pdfplumber python -I scripts/ingest_monodukuri.py   # 5分ほど
python3 -I scripts/jizokuka_manifest.py --download         # 持続化補助金: PDF 190ファイル（5分ほど）
uv run --with pdfplumber python scripts/ingest_jizokuka.py        # 数分
uv run --with pdfplumber python scripts/ingest_zenkoku.py --download  # 事業再構築・新事業進出: PDF 10ファイル
python3 -I scripts/ingest_rakusatsu.py --download          # 国の落札実績: 年度ごとの zip（採択を取り込んだあとに動かす）
# 2. 品質を確かめる（法人番号の検査用数字、空欄、都道府県の表記）
python3 -I scripts/quality.py
# 3. 公開用 SQL を作る（個人事業主の名前と、個人の支援機関の氏名を落とす）
python3 -I scripts/build_d1.py
```

照合に使う回ごとの件数は `raw/jizokuka/expected_counts.tsv`、推定した採択発表日は `raw/jizokuka/announced_dates.tsv`（推定方法は `scripts/jizokuka_dates.py`）。

### 手元で動かす
Wrangler は Node.js 22.19 以上が要ります（`mcp/package.json` で Volta により固定）。

```bash
cd mcp
npm install
cp .dev.vars.example .dev.vars                     # 手元では localhost を受け付ける
npx wrangler d1 execute saitaku --local --file=../data/d1.sql --yes
npx wrangler d1 migrations apply saitaku --local   # 利用状況の表（usage）を作る
npx wrangler dev --port 8787 --ip 127.0.0.1        # http://127.0.0.1:8787/mcp
```

### 公開（Cloudflare Workers + D1）
- データを入れ替える: `npx wrangler d1 execute saitaku --remote --file=../data/d1.sql --yes`（30秒ほど。usage 表は残る）
- コードを出す: `npx wrangler deploy`
- 公開URLは `saitaku.datakoubou.dev`（`wrangler.jsonc` の routes）。最初に公開した `saitaku-db.jpdata-mcp.workers.dev` も動かし続けている。
- 受け付ける Host は `wrangler.jsonc` の `vars.ALLOWED_HOSTS`。
- 利用状況を見る: `npx wrangler d1 execute saitaku --remote --command "SELECT * FROM usage ORDER BY day DESC, calls DESC"`

## ライセンス
コードは MIT ライセンスです。データは上の出典の各事業者が公表したものを加工したもので、利用の際は出典を表示してください。
