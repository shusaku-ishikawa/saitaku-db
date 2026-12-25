import {
  createMcpHandler,
  hostHeaderValidationResponse,
  localhostAllowedHostnames,
  McpServer,
} from "@modelcontextprotocol/server";
import * as z from "zod/v4";

interface Env {
  DB: D1Database;
  RATE_LIMITER: RateLimit;
  ALLOWED_HOSTS?: string; // 公開時のホスト名（カンマ区切り）
}

const ATTRIBUTION =
  "出典: 次の事業者が公表する採択者一覧（各行の source_url）を加工して作成。" +
  "ものづくり補助金 = 全国中小企業団体中央会（ものづくり補助金事務局）。" +
  "小規模事業者持続化補助金 = 商工会議所地区 小規模事業者持続化補助金＜一般型 通常枠＞事務局、商工会地区 小規模事業者持続化補助金事務局。" +
  "事業再構築補助金 = 事業再構築補助金事務局（株式会社パソナ）。" +
  "中小企業新事業進出補助金 = 新事業進出補助金事務局（独立行政法人中小企業基盤整備機構）。" +
  "元の一覧には載っているが、このデータベースでは個人情報への配慮から、法人番号がない採択者（個人事業主など）の名前と、" +
  "個人で登録している認定支援機関の氏名を伏せている（件数の集計には含む）。";

const AWARDS_ATTRIBUTION =
  "落札実績の出典: 調達ポータル（https://www.p-portal.go.jp/）の落札実績オープンデータ（デジタル庁）を加工して作成。" +
  "採択DBに載っている法人の落札だけを法人番号で抜き出している。国が作成したものではない。";

/** 1社あたりに返す落札の件数（新しい順）。件数と合計額はすべての落札で数える */
const AWARDS_PER_COMPANY = 10;

const ICON_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="96" fill="#1f5f8b"/><rect x="112" y="118" width="288" height="44" rx="10" fill="#fff"/><rect x="226" y="180" width="60" height="44" rx="8" fill="#fff"/><rect x="226" y="234" width="60" height="44" rx="8" fill="#fff" opacity=".75"/><rect x="226" y="288" width="60" height="44" rx="8" fill="#fff" opacity=".5"/><rect x="88" y="350" width="336" height="44" rx="10" fill="#fff"/></svg>';

const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };

const PREFECTURES = [
  "北海道", "青森県", "岩手県", "宮城県", "秋田県", "山形県", "福島県", "茨城県", "栃木県", "群馬県",
  "埼玉県", "千葉県", "東京都", "神奈川県", "新潟県", "富山県", "石川県", "福井県", "山梨県", "長野県",
  "岐阜県", "静岡県", "愛知県", "三重県", "滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県",
  "鳥取県", "島根県", "岡山県", "広島県", "山口県", "徳島県", "香川県", "愛媛県", "高知県", "福岡県",
  "佐賀県", "長崎県", "熊本県", "大分県", "宮崎県", "鹿児島県", "沖縄県",
] as const;

const subsidy = z.enum(["monodukuri", "jizokuka", "saikouchiku", "shinshutsu"]).optional().describe(
  "補助金の種類。monodukuri = ものづくり・商業・サービス生産性向上促進補助金（ものづくり補助金。設備投資が中心）、" +
    "jizokuka = 小規模事業者持続化補助金＜一般型・通常枠＞（小規模事業者の販路開拓。件数が最も多い）、" +
    "saikouchiku = 事業再構築補助金（新分野展開・業態転換。金額が大きい。2025年に公募終了）、" +
    "shinshutsu = 中小企業新事業進出補助金（新市場への進出。事業再構築補助金の後継）。省略するとすべて",
);
/** 「東京」「大阪」のように、都・道・府・県を省いた書き方も受け付ける */
const toPrefecture = (v: unknown) =>
  typeof v === "string" ? (PREFECTURES.find((p) => p === v.trim() || p.slice(0, -1) === v.trim()) ?? v) : v;
const prefecture = z.preprocess(toPrefecture, z.enum(PREFECTURES)).optional().describe("都道府県（例: 愛知県）");
const keywords = z.array(z.string().min(1).max(50)).min(1).max(8).describe(
  "事業計画名に含まれる語。どれか1つを含めば当たる。言い換えも並べると取りこぼしが減る" +
    "（例: [\"AI\",\"人工知能\",\"機械学習\",\"画像認識\"]、[\"ロボット\",\"自動化\"]）。" +
    "英字の語は単語として一致したときだけ当たる（AI は Mail や RemitAid には当たらない）",
);

/** 全角英数などをそろえる。DB側は取り込み時に NFKC 正規化済み。 */
const norm = (s: string) => s.normalize("NFKC").trim();

const escapeRe = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * 語のリストから、DBで候補を広く取る LIKE 条件と、厳密に判定する関数を作る。
 * SQLite の LIKE は英字の大文字小文字を区別しないうえ単語の区切りも見ないので、
 * 英字の語は、次のどちらかのときだけ一致とみなす。
 * - 前後が英字でない（「Ai対応」は当たり、「RemitAid」「airdoor」は外れ）
 * - 大文字で書かれ、前後が大文字でない（「WebtoonAI」「AIoT」は当たり、「SAMURAI」「AIR」は外れ）
 */
function keywordMatcher(words: string[], firstArgIndex: number) {
  const ws = words.map(norm).filter(Boolean);
  const res = ws.flatMap((w) => {
    if (!/^[A-Za-z0-9]+$/.test(w)) return [new RegExp(escapeRe(w))];
    const e = escapeRe(w);
    return [
      new RegExp(`(?<![A-Za-z])${e}(?![A-Za-z])`, "i"),
      new RegExp(`(?<![A-Z])${escapeRe(w.toUpperCase())}(?![A-Z])`),
    ];
  });
  return {
    sql: "(" + ws.map((_, i) => `plan_title LIKE ?${firstArgIndex + i}`).join(" OR ") + ")",
    args: ws.map((w) => `%${w}%`),
    test: (title: string | null) => !!title && res.some((re) => re.test(title)),
  };
}

interface SearchArgs {
  name?: string;
  corporate_number?: string;
  keywords?: string[];
  prefecture?: string;
  subsidy?: string;
  industry?: string;
  announced_from?: string;
  announced_to?: string;
  limit: number;
  offset: number;
}

/** 採択案件を絞り込んで新しい順に返す。MCP の search_adoptions とブラウザ版の検索ページで共用する。法人だけを返す。 */
async function searchAdoptions(db: D1Database, a: SearchArgs) {
  const cond = ["is_corporation = 1"];
  const args: unknown[] = [];
  const add = (sql: string, v: unknown) => { args.push(v); cond.push(sql.replace("?", `?${args.length}`)); };
  if (a.corporate_number) add("corporate_number = ?", a.corporate_number);
  if (a.name) add("name LIKE ?", `%${norm(a.name)}%`);
  if (a.prefecture) add("prefecture = ?", a.prefecture);
  if (a.subsidy) add("subsidy = ?", a.subsidy);
  if (a.industry) add("industry LIKE ?", `%${norm(a.industry)}%`);
  if (a.announced_from) add("announced_on >= ?", a.announced_from);
  if (a.announced_to) add("announced_on <= ?", a.announced_to);
  const cols = "corporate_number, name, prefecture, city, subsidy, track, round, announced_on, district, industry, plan_title, support_org, source_url";
  if (!a.keywords) {
    const where = cond.join(" AND ");
    const total = await db.prepare(`SELECT COUNT(*) AS n FROM adoptions WHERE ${where}`).bind(...args).first<number>("n");
    const { results } = await db.prepare(
      `SELECT ${cols} FROM adoptions WHERE ${where} ORDER BY announced_on DESC, id LIMIT ${a.limit} OFFSET ${a.offset}`,
    ).bind(...args).all();
    return { total, returned: results.length, offset: a.offset, results };
  }
  // 語の一致は LIKE で広く取ってから JS で厳密に判定するので、件数とページも JS で数える
  const m = keywordMatcher(a.keywords, args.length + 1);
  cond.push(m.sql); args.push(...m.args);
  const { results } = await db.prepare(
    `SELECT ${cols} FROM adoptions WHERE ${cond.join(" AND ")} ORDER BY announced_on DESC, id`,
  ).bind(...args).all<Record<string, string>>();
  const hits = results.filter((r) => m.test(r.plan_title));
  const page = hits.slice(a.offset, a.offset + a.limit);
  return { total: hits.length, returned: page.length, offset: a.offset, results: page };
}

const json = (data: unknown) => ({
  content: [{ type: "text" as const, text: JSON.stringify({ ...((data as object) ?? {}), attribution: ATTRIBUTION }, null, 2) }],
});

function buildServer(env: Env): McpServer {
  const server = new McpServer({ name: "saitaku-db", version: "0.2.0" });

  server.registerTool(
    "lookup_company",
    {
      title: "会社の補助金採択歴",
      description:
        "日本の法人が、中小企業庁の補助金（ものづくり補助金・小規模事業者持続化補助金・事業再構築補助金・新事業進出補助金）にいつ・どんな事業計画で・どの支援機関の支援で採択されたかを返す。" +
        "国（府省など）の調達を落札した実績（調達ポータル、2014年度〜）も、法人番号が一致する会社には一緒に返す。" +
        "取引先や営業先の下調べ、申請前の過去の受給歴の確認に使う。法人番号（13桁）か会社名で調べる。",
      inputSchema: z.object({
        corporate_number: z.string().regex(/^\d{13}$/).optional().describe("法人番号（13桁）"),
        name: z.string().min(2).max(100).optional().describe("会社名の一部（例: 昭和被服総業）。法人番号が分かるならそちらを使う"),
      }),
      annotations: { ...READ_ONLY, title: "会社の補助金採択歴" },
    },
    async ({ corporate_number, name }) => {
      if (!corporate_number && !name) throw new Error("corporate_number か name のどちらかを指定してください");
      const where = corporate_number ? "corporate_number = ?1" : "name LIKE ?1";
      const arg = corporate_number ?? `%${norm(name!)}%`;
      const { results } = await env.DB.prepare(
        `SELECT corporate_number, name, prefecture, city, subsidy, track, round, announced_on, district, industry, plan_title, support_org, source_url
         FROM adoptions WHERE is_corporation = 1 AND ${where} ORDER BY corporate_number, name, announced_on LIMIT 50`,
      ).bind(arg).all();
      const companies = new Map<string, {
        corporate_number: string; name: string; prefecture: string; city?: string; adoptions: unknown[];
        procurement_awards?: { count: number; total_amount: number; first_on: string; last_on: string; recent: unknown[] };
      }>();
      for (const r of results as Record<string, string>[]) {
        // 元の一覧で法人番号が空・誤記の法人は、名前で1社とみなす
        const key = r.corporate_number ?? `name:${r.name}`;
        const c = companies.get(key) ??
          { corporate_number: r.corporate_number, name: r.name, prefecture: r.prefecture, adoptions: [] };
        if (r.city && !c.city) c.city = r.city;
        c.adoptions.push({
          subsidy: r.subsidy, track: r.track, round: r.round, announced_on: r.announced_on, district: r.district,
          industry: r.industry, plan_title: r.plan_title, support_org: r.support_org, source_url: r.source_url,
        });
        companies.set(key, c);
      }
      const numbers = [...companies.values()].map((c) => c.corporate_number).filter(Boolean);
      if (numbers.length) {
        const ph = numbers.map((_, i) => `?${i + 1}`).join(",");
        const { results: awards } = await env.DB.prepare(
          `SELECT corporate_number, procurement_no, title, awarded_on, amount FROM awards
           WHERE corporate_number IN (${ph}) ORDER BY corporate_number, awarded_on DESC`,
        ).bind(...numbers).all<{ corporate_number: string; procurement_no: string; title: string; awarded_on: string; amount: number | null }>();
        for (const c of companies.values()) {
          const mine = awards.filter((a) => a.corporate_number === c.corporate_number);
          if (!mine.length) continue;
          c.procurement_awards = {
            count: mine.length,
            total_amount: mine.reduce((sum, a) => sum + (a.amount ?? 0), 0),
            first_on: mine[mine.length - 1].awarded_on,
            last_on: mine[0].awarded_on,
            recent: mine.slice(0, AWARDS_PER_COMPANY).map(({ corporate_number: _, ...a }) => a),
          };
        }
      }
      return json({
        matched_companies: companies.size,
        ...(results.length >= 50 && { truncated: "採択が50件を超えたので、最初の50件だけを返した。会社名をもっと詳しく書くか、法人番号で調べる" }),
        note: "corporate_number が null の会社は、元の一覧で法人番号が空か誤記（検査用数字が合わない）だったもの。同じ会社が別の行に正しい番号で載っていることがある。" +
          "procurement_awards は国の調達の落札実績（政府電子調達を通った案件だけで、自治体の入札は含まない）。recent は新しい順に最大" + AWARDS_PER_COMPANY + "件。" +
          "amount は落札価格（円）で、単価契約では1単位あたりの価格（数十〜数百円）が入るので、total_amount は契約総額の目安にとどまる。" +
          "procurement_awards がない会社は、国の落札実績が見つからなかったもの",
        awards_attribution: AWARDS_ATTRIBUTION,
        companies: [...companies.values()],
      });
    },
  );

  server.registerTool(
    "search_adoptions",
    {
      title: "採択案件の検索",
      description:
        "中小企業庁の補助金の採択案件を、都道府県・事業計画名の語・業種・時期で絞り込んで、採択された法人の一覧を新しい順に返す。" +
        "「愛知県で最近ロボット導入の計画で採択された会社」のような質問に使う。法人だけを返す。",
      inputSchema: z.object({
        keywords: keywords.optional(),
        prefecture,
        subsidy,
        industry: z.string().min(1).max(30).optional().describe(
          "主たる業種（日本標準産業分類の大分類）の一部（例: 製造業、建設業、宿泊業、医療）。" +
            "業種が載っているのは事業再構築補助金の第11回以降と新事業進出補助金だけなので、指定するとそれ以外は返らない",
        ),
        announced_from: z.string().regex(/^\d{4}-\d{2}-\d{2}$/).optional().describe("採択発表日の下限（YYYY-MM-DD）"),
        announced_to: z.string().regex(/^\d{4}-\d{2}-\d{2}$/).optional().describe("採択発表日の上限（YYYY-MM-DD）"),
        limit: z.number().int().min(1).max(100).default(30),
        offset: z.number().int().min(0).default(0),
      }),
      annotations: { ...READ_ONLY, title: "採択案件の検索" },
    },
    async (a) => json(await searchAdoptions(env.DB, a)),
  );

  server.registerTool(
    "adoption_trends",
    {
      title: "採択テーマの推移",
      description:
        "事業計画名に特定の語（AI、DX、脱炭素、省人化など）を含む採択が、回ごとに何件・何%あったかを返す。" +
        "補助金で通りやすいテーマの変化や、地域ごとの傾向を調べるのに使う。個人事業主の採択も件数には含む。",
      inputSchema: z.object({ keywords, prefecture, subsidy }),
      annotations: { ...READ_ONLY, title: "採択テーマの推移" },
    },
    async (a) => {
      const cond = ["track = 'ippan'"];
      const args: unknown[] = [];
      if (a.prefecture) { args.push(a.prefecture); cond.push(`prefecture = ?${args.length}`); }
      if (a.subsidy) { args.push(a.subsidy); cond.push(`subsidy = ?${args.length}`); }
      const where = cond.join(" AND ");
      const totals = await env.DB.prepare(
        `SELECT subsidy, round, MIN(announced_on) AS announced_on, COUNT(*) AS total
         FROM adoptions WHERE ${where} GROUP BY subsidy, round ORDER BY subsidy, round`,
      ).bind(...args).all<{ subsidy: string; round: number; announced_on: string; total: number }>();
      const m = keywordMatcher(a.keywords, args.length + 1);
      const cands = await env.DB.prepare(
        `SELECT subsidy, round, plan_title FROM adoptions WHERE ${where} AND ${m.sql}`,
      ).bind(...args, ...m.args).all<{ subsidy: string; round: number; plan_title: string }>();
      const matched = new Map<string, number>();
      for (const r of cands.results) {
        if (m.test(r.plan_title)) matched.set(`${r.subsidy}:${r.round}`, (matched.get(`${r.subsidy}:${r.round}`) ?? 0) + 1);
      }
      const rounds = totals.results.map((r) => {
        const n = matched.get(`${r.subsidy}:${r.round}`) ?? 0;
        return { ...r, matched: n, share_pct: r.total ? Math.round((1000 * n) / r.total) / 10 : 0 };
      });
      return json({ keywords: a.keywords, note: "一般型の採択だけを集計（グローバル展開型などは除く）", rounds });
    },
  );

  server.registerTool(
    "support_org_stats",
    {
      title: "支援機関ごとの採択支援件数",
      description:
        "補助金の採択を支援した認定支援機関（銀行・信用金庫・商工会・税理士法人など）を、支援件数の多い順に返す。" +
        "申請の相談先を選ぶときや、地域の支援機関の実績を比べるときに使う。個人で登録している支援機関の氏名はまとめて表示する。" +
        "支援機関が採択者一覧に載っているのは、ものづくり補助金・事業再構築補助金・新事業進出補助金（持続化補助金の一覧には支援機関の欄がない）。",
      inputSchema: z.object({
        prefecture,
        subsidy,
        keywords: keywords.optional(),
        limit: z.number().int().min(1).max(50).default(15),
      }),
      annotations: { ...READ_ONLY, title: "支援機関ごとの採択支援件数" },
    },
    async (a) => {
      const cond = ["support_org IS NOT NULL"];
      const args: unknown[] = [];
      if (a.prefecture) { args.push(a.prefecture); cond.push(`prefecture = ?${args.length}`); }
      if (a.subsidy) { args.push(a.subsidy); cond.push(`subsidy = ?${args.length}`); }
      const m = a.keywords ? keywordMatcher(a.keywords, args.length + 1) : null;
      if (m) { cond.push(m.sql); args.push(...m.args); }
      const { results } = await env.DB.prepare(
        `SELECT support_org, announced_on, plan_title FROM adoptions WHERE ${cond.join(" AND ")}`,
      ).bind(...args).all<{ support_org: string; announced_on: string | null; plan_title: string }>();
      const agg = new Map<string, { support_org: string; supported: number; first_on: string | null; last_on: string | null }>();
      for (const r of results) {
        if (m && !m.test(r.plan_title)) continue;
        const g = agg.get(r.support_org) ?? { support_org: r.support_org, supported: 0, first_on: null, last_on: null };
        g.supported += 1;
        if (r.announced_on && (!g.first_on || r.announced_on < g.first_on)) g.first_on = r.announced_on;
        if (r.announced_on && (!g.last_on || r.announced_on > g.last_on)) g.last_on = r.announced_on;
        agg.set(r.support_org, g);
      }
      const ranked = [...agg.values()].sort((x, y) => y.supported - x.supported).slice(0, a.limit);
      return json({ note: "支援機関名は元の一覧の表記のまま。同じ機関でも表記が違うと別に数える", results: ranked });
    },
  );

  server.registerTool(
    "list_sources",
    {
      title: "収録データの範囲",
      description: "このデータベースに収録している補助金と、回ごとの採択発表日・件数、一緒に返す国の落札実績の範囲を返す。データの範囲や鮮度を確かめるのに使う。" +
        "元の採択者一覧のURLが要るときは subsidy を指定する。",
      inputSchema: z.object({ subsidy }),
      annotations: { ...READ_ONLY, title: "収録データの範囲" },
    },
    async (a) => {
      const { results } = await env.DB.prepare(
        "SELECT subsidy, subsidy_name, track_name, round, announced_on, records, source_urls, ingested_on FROM sources" +
          (a.subsidy ? " WHERE subsidy = ?1" : "") + " ORDER BY subsidy, track, round",
      ).bind(...(a.subsidy ? [a.subsidy] : [])).all<Record<string, string | number>>();
      const subsidies = new Map<string, { subsidy: string; subsidy_name: string; records: number; ingested_on: string; rounds: unknown[] }>();
      for (const r of results) {
        const g = subsidies.get(r.subsidy as string) ??
          { subsidy: r.subsidy as string, subsidy_name: r.subsidy_name as string, records: 0, ingested_on: r.ingested_on as string, rounds: [] };
        g.records += r.records as number;
        g.rounds.push({
          track: r.track_name, round: r.round, announced_on: r.announced_on, records: r.records,
          ...(a.subsidy && { source_urls: (r.source_urls as string).split(" ") }),
        });
        subsidies.set(g.subsidy, g);
      }
      const awards = await env.DB.prepare(
        "SELECT COUNT(*) AS records, COUNT(DISTINCT corporate_number) AS companies, MIN(awarded_on) AS first_on, MAX(awarded_on) AS last_on FROM awards",
      ).first();
      return json({
        procurement_awards: {
          ...awards,
          note: "調達ポータルの落札実績オープンデータのうち、採択DBに載っている法人の落札だけ。lookup_company で会社ごとに返す",
          source_url: "https://www.p-portal.go.jp/pps-web-biz/UAB02/OAB0201",
          attribution: AWARDS_ATTRIBUTION,
        },
        note: "持続化補助金の採択発表日は、第8・17・18・19回が中小企業庁の発表日。それ以外の回は採択者一覧PDFの作成日から推定した日付で、実際の発表日より1〜2日早いことがある。" +
          "持続化補助金の件数は、第2回が公表値より8件、第17回が1件少ない（公開中の一覧PDFに載っている件数）。" +
          "事業再構築補助金は、公式サイトに残っている第8〜13回だけを収録。一覧は2026年11月13日時点で作り直されたもので、発表時の採択者数より2割ほど少ない（辞退などで外れたとみられる）。" +
          "新事業進出補助金の採択発表日は、採択者一覧PDFに書かれた時点の日付。",
        subsidies: [...subsidies.values()],
      });
    },
  );

  return server;
}

/**
 * 受け取った JSON-RPC から、数える項目（ツール名と、initialize で名乗ったクライアント名）だけを取り出す。
 * ツールの引数は見ない。
 */
async function usageKeys(request: Request): Promise<{ kind: string; name: string }[]> {
  if (request.method !== "POST") return [];
  let body: unknown;
  try {
    body = await request.clone().json();
  } catch {
    return [];
  }
  const keys: { kind: string; name: string }[] = [];
  for (const m of Array.isArray(body) ? body : [body]) {
    const msg = m as { method?: string; params?: { name?: unknown; clientInfo?: { name?: unknown } } };
    if (msg?.method === "tools/call" && typeof msg.params?.name === "string") {
      keys.push({ kind: "tool", name: msg.params.name.slice(0, 64) });
    } else if (msg?.method === "initialize") {
      const client = msg.params?.clientInfo?.name;
      keys.push({ kind: "client", name: typeof client === "string" ? client.slice(0, 64) : "(unknown)" });
    }
  }
  return keys;
}

async function recordUsage(db: D1Database, keys: { kind: string; name: string }[]) {
  const day = new Date().toISOString().slice(0, 10);
  const stmt = db.prepare(
    "INSERT INTO usage (day, kind, name, calls) VALUES (?1, ?2, ?3, 1) ON CONFLICT (day, kind, name) DO UPDATE SET calls = calls + 1",
  );
  await db.batch(keys.map((k) => stmt.bind(day, k.kind, k.name)));
}

/** ブラウザ版の検索ページ（datakoubou.dev/search）から呼ぶ入口の引数 */
const webSearchParams = z.object({
  q: z.string().trim().max(100).optional(), // 会社名の一部か、法人番号（13桁）
  kw: z.string().trim().max(200).optional(), // 事業計画名の語（空白区切りで、どれか1つを含めば当たる）
  prefecture,
  subsidy,
  industry: z.string().trim().max(30).optional(),
  offset: z.coerce.number().int().min(0).max(10000).default(0),
});

const WEB_ORIGIN = "https://datakoubou.dev";

async function webSearch(url: URL, db: D1Database): Promise<Response> {
  const headers = {
    "Content-Type": "application/json; charset=utf-8",
    "Access-Control-Allow-Origin": WEB_ORIGIN,
    "X-Robots-Tag": "noindex",
    "Cache-Control": "public, max-age=300",
  };
  // 空の欄は指定なしとみなす
  const raw = Object.fromEntries([...url.searchParams].filter(([, v]) => v.trim() !== ""));
  const p = webSearchParams.safeParse(raw);
  if (!p.success) return new Response(JSON.stringify({ error: "検索条件が正しくありません" }), { status: 400, headers });
  const { q, kw, offset, ...filters } = p.data;
  const keywords = kw?.split(/\s+/).filter((w) => w.length > 0).slice(0, 8);
  if (!q && !keywords?.length && !filters.industry) {
    return new Response(JSON.stringify({ error: "会社名・法人番号か、事業計画の語か、業種を入れてください" }), { status: 400, headers });
  }
  const isNumber = !!q && /^\d{13}$/.test(q);
  const body = await searchAdoptions(db, {
    ...filters,
    ...(q && (isNumber ? { corporate_number: q } : { name: q })),
    ...(keywords?.length && { keywords }),
    limit: 50,
    offset,
  });
  return new Response(JSON.stringify({ ...body, attribution: ATTRIBUTION }), { headers });
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const url = new URL(request.url);
    // ディレクトリや Claude は、サーバーの URL のファビコンをアイコンとして表示する
    if (url.pathname === "/favicon.svg") {
      return new Response(ICON_SVG, { headers: { "Content-Type": "image/svg+xml", "Cache-Control": "public, max-age=86400" } });
    }
    if (url.pathname === "/favicon.ico") return Response.redirect("https://datakoubou.dev/favicon.ico", 301);
    if (url.pathname === "/") {
      return new Response(
        '<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><title>補助金採択実績DB</title>' +
          '<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="icon" href="/favicon.ico"></head>' +
          '<body><p>補助金採択実績DB の MCP サーバーです。エンドポイント: /mcp</p>' +
          '<p><a href="https://datakoubou.dev/">データ工房</a></p></body></html>',
        { headers: { "Content-Type": "text/html; charset=utf-8" } },
      );
    }
    if (url.pathname !== "/mcp" && url.pathname !== "/api/search") return new Response("Not found\n", { status: 404 });
    const allowed = env.ALLOWED_HOSTS ? env.ALLOWED_HOSTS.split(",") : localhostAllowedHostnames();
    const rejected = hostHeaderValidationResponse(request, allowed);
    if (rejected) return rejected;
    const ip = request.headers.get("CF-Connecting-IP") ?? "local";
    const { success } = await env.RATE_LIMITER.limit({ key: ip });
    if (!success) {
      return new Response("Too many requests. Please retry in a minute.\n", { status: 429, headers: { "Retry-After": "60" } });
    }
    if (url.pathname === "/api/search") {
      if (request.method !== "GET") return new Response("Method not allowed\n", { status: 405 });
      ctx.waitUntil(recordUsage(env.DB, [{ kind: "web", name: "search" }]).catch((e) => console.error("usage record failed", e)));
      return webSearch(url, env.DB);
    }
    const keys = await usageKeys(request);
    // 記録の失敗で応答を止めない
    if (keys.length) ctx.waitUntil(recordUsage(env.DB, keys).catch((e) => console.error("usage record failed", e)));
    const handler = createMcpHandler(() => buildServer(env));
    return handler.fetch(request);
  },
} satisfies ExportedHandler<Env>;
