import { QueryTypes, Sequelize, Transaction } from 'sequelize';

const dsn = process.env.DISCOVERY_V3_DEV_DSN;
const database = 'radar_ml_dev';
if (process.argv.length !== 2 || !dsn) {
  console.error('Set DISCOVERY_V3_DEV_DSN to an existing radar_ml_dev connection.');
  process.exit(2);
}
try {
  const url = new URL(dsn);
  if (!['postgres:', 'postgresql:'].includes(url.protocol) || url.pathname !== '/radar_ml_dev') {
    throw new Error('Unsupported database');
  }
} catch {
  console.error('The snapshot accepts only a PostgreSQL DSN for radar_ml_dev.');
  process.exit(2);
}

const client = new Sequelize(dsn, {
  dialect: 'postgres',
  logging: false,
  pool: { max: 1, min: 0 },
  dialectOptions: { statement_timeout: 60000, connectionTimeoutMillis: 10000 },
});

try {
  const snapshot = await client.transaction({
    isolationLevel: Transaction.ISOLATION_LEVELS.REPEATABLE_READ,
  }, async (transaction) => {
    const select = (sql) => client.query(sql, { transaction, type: QueryTypes.SELECT });
    await client.query('SET TRANSACTION READ ONLY', { transaction });
    const [mode] = await select(`
      SELECT current_database() AS database, current_setting('transaction_read_only') AS read_only
    `);
    if (mode.database !== database || mode.read_only !== 'on') {
      throw new Error('Snapshot database or transaction mode mismatch');
    }

    const [tables] = await select(`
      SELECT to_regclass('public.current_news_inputs') IS NOT NULL AS current_news,
             to_regclass('public.ml_common_news') IS NOT NULL AS common_news,
             to_regclass('public.ml_common_pairs') IS NOT NULL AS common_pairs,
             to_regclass('night_event_corpus.source_refs') IS NOT NULL AS corpus
    `);
    const news = await select(`
      SELECT id, input_hash, payload
      FROM ${tables.current_news ? 'public.current_news_inputs' : 'public.news_input_versions'}
      ORDER BY id
    `);
    const commonNews = tables.common_news ? await select(`
      SELECT news_id, source_hash, status, artifact, artifact_hash, updated_at
      FROM public.ml_common_news WHERE version = 'background-common/1' ORDER BY news_id
    `) : [];
    const pairs = tables.common_pairs ? await select(`
      SELECT news_id, company_id, profile_hash, version, status, reasons, priority,
             artifact, artifact_hash, updated_at
      FROM public.ml_common_pairs ORDER BY news_id, company_id, profile_hash, version
    `) : [];
    const corpus = tables.corpus ? await select(`
      WITH completed AS (
        SELECT DISTINCT ON (news_version_id) id, news_version_id
        FROM night_event_corpus.jobs
        WHERE status = 'completed'
        ORDER BY news_version_id, finished_at DESC NULLS LAST, id DESC
      )
      SELECT s.news_version_id, s.event_id, s.event_version, s.input_hash, v.payload
      FROM completed c
      JOIN night_event_corpus.source_refs s ON s.job_id = c.id AND s.news_version_id = c.news_version_id
      JOIN night_event_corpus.event_versions v ON v.event_id = s.event_id AND v.version = s.event_version
      ORDER BY s.news_version_id, s.event_id, s.event_version
    `) : [];
    const jobCounts = tables.corpus ? await select(`
      SELECT status, count(*)::int AS n FROM night_event_corpus.jobs GROUP BY status ORDER BY status
    `) : [];
    const [counts] = tables.corpus ? await select(`
      SELECT count(*)::int AS events FROM night_event_corpus.events
    `) : [{ events: 0 }];

    return { database, tables, news, commonNews, pairs, corpus, jobCounts, counts };
  });
  process.stdout.write(JSON.stringify(snapshot) + '\n');
} catch (error) {
  // Connection errors can contain credentials. Only show a safe classification.
  const code = error.original?.code;
  const sqlstate = /^[A-Z0-9]{5}$/.test(code ?? '') ? ` (${code})` : '';
  console.error(`Read-only radar_ml_dev export failed${sqlstate}.`);
  process.exitCode = 1;
} finally {
  await client.close();
}
