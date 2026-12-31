import { neon } from '@neondatabase/serverless';

const schema = [
  `CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY, email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS auth_attempts (
    key TEXT PRIMARY KEY, window_start BIGINT NOT NULL, attempts INTEGER NOT NULL
  )`,
  `CREATE TABLE IF NOT EXISTS analyses (
    id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    resume_text TEXT NOT NULL, job_text TEXT NOT NULL, result_json TEXT NOT NULL,
    ats_score INTEGER NOT NULL, created_at TIMESTAMP NOT NULL DEFAULT NOW()
  )`,
  `CREATE TABLE IF NOT EXISTS interview_sessions (
    id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    resume_text TEXT NOT NULL, job_text TEXT NOT NULL, difficulty VARCHAR(30) NOT NULL,
    history_json TEXT NOT NULL DEFAULT '[]', total_score DOUBLE PRECISION NOT NULL DEFAULT 0,
    turns INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMP NOT NULL DEFAULT NOW()
  )`,
  `CREATE TABLE IF NOT EXISTS career_knowledge (
    id BIGSERIAL PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
    source TEXT NOT NULL, fingerprint TEXT NOT NULL, chunk INTEGER NOT NULL, body TEXT NOT NULL,
    UNIQUE (user_id,fingerprint,chunk)
  )`,
  `CREATE INDEX IF NOT EXISTS career_knowledge_owner ON career_knowledge(user_id,id)`,
  `CREATE TABLE IF NOT EXISTS events (
    id SERIAL PRIMARY KEY, user_id INTEGER REFERENCES users(id), event_type VARCHAR(80) NOT NULL,
    latency_ms DOUBLE PRECISION NOT NULL DEFAULT 0, detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
  )`,
];

let database;

export function getDatabase() {
  if (database) return database;
  const connection = process.env.DATABASE_URL || process.env.POSTGRES_URL;
  if (!connection) throw new Error('DATABASE_URL is not configured');
  const sql = neon(connection);
  let initialized;
  async function ready() {
    if (!initialized) {
      initialized = sql.transaction(schema.map(statement => sql.query(statement))).catch(error => {
        initialized = undefined;
        throw error;
      });
    }
    await initialized;
  }
  database = {
    async health() {
      await sql`SELECT 1`;
    },
    async consumeAttempt(key, windowStart) {
      await ready();
      const rows = await sql`
        INSERT INTO auth_attempts (key, window_start, attempts) VALUES (${key}, ${windowStart}, 1)
        ON CONFLICT (key) DO UPDATE SET
          attempts = CASE WHEN auth_attempts.window_start < EXCLUDED.window_start THEN 1 ELSE auth_attempts.attempts + 1 END,
          window_start = EXCLUDED.window_start
        RETURNING attempts
      `;
      return Number(rows[0].attempts);
    },
    async findUserByEmail(email) {
      await ready();
      const rows = await sql`SELECT id, email, password_hash FROM users WHERE email = ${email} LIMIT 1`;
      return rows[0] || null;
    },
    async findUserById(id) {
      await ready();
      const rows = await sql`SELECT id, email FROM users WHERE id = ${id} LIMIT 1`;
      return rows[0] || null;
    },
    async createUser(email, passwordHash) {
      await ready();
      const rows = await sql`
        INSERT INTO users (email, password_hash) VALUES (${email}, ${passwordHash})
        ON CONFLICT (email) DO NOTHING RETURNING id, email
      `;
      return rows[0] || null;
    },
    async getKnowledge(userId) {
      await ready();
      return await sql`SELECT source,body AS text FROM career_knowledge WHERE user_id = ${userId} ORDER BY id DESC LIMIT 120`;
    },
    async saveKnowledge(userId,source,fingerprint,passages) {
      await ready();
      const rows=passages.map((text,index)=>({chunk:index+1,body:text}));
      await sql`INSERT INTO career_knowledge(user_id,source,fingerprint,chunk,body)
        SELECT ${userId}, ${source}, ${fingerprint}, r.chunk,r.body
        FROM jsonb_to_recordset(${JSON.stringify(rows)}::jsonb) AS r(chunk integer,body text)
        ON CONFLICT (user_id,fingerprint,chunk) DO NOTHING`;
      return rows.length;
    },
    async saveAnalysis(userId,resume,job,result,score,latency) {
      await ready();
      const rows=await sql`WITH inserted AS (
        INSERT INTO analyses(user_id,resume_text,job_text,result_json,ats_score)
        VALUES (${userId},${resume},${job},${JSON.stringify(result)},${score}) RETURNING id
      ), logged AS (
        INSERT INTO events(user_id,event_type,latency_ms,detail_json)
        SELECT ${userId},'analysis',${latency},json_build_object('analysis_id',id)::text FROM inserted
      ) SELECT id FROM inserted`;
      return Number(rows[0].id);
    },
    async saveInterview(userId,resume,job,difficulty,question) {
      await ready();
      const rows=await sql`INSERT INTO interview_sessions(user_id,resume_text,job_text,difficulty,history_json)
        VALUES(${userId},${resume},${job},${difficulty},${JSON.stringify([{role:'interviewer',question}])})
        RETURNING id`;
      return Number(rows[0].id);
    },
    async getInterview(userId,id) {
      await ready();
      const rows=await sql`SELECT * FROM interview_sessions WHERE user_id=${userId} AND id=${id}`;
      return rows[0]||null;
    },
    async updateInterview(userId,id,turns,history,score,latency) {
      await ready();
      const rows=await sql`WITH updated AS (
        UPDATE interview_sessions SET history_json=${JSON.stringify(history)},
          total_score=(total_score*turns+${score})/(turns+1),turns=turns+1
        WHERE id=${id} AND user_id=${userId} AND turns=${turns} RETURNING id,total_score
      ), logged AS (
        INSERT INTO events(user_id,event_type,latency_ms,detail_json)
        SELECT ${userId},'interview_evaluation',${latency},json_build_object('session_id',id,'score',${score}::int)::text FROM updated
      ) SELECT total_score FROM updated`;
      return rows.length ? Number(rows[0].total_score) : null;
    },
    async dashboard(userId) {
      await ready();
      const [analyses, interviews, events] = await Promise.all([
        sql`SELECT COUNT(*)::int AS count, COALESCE(AVG(ats_score), 0)::float AS average FROM analyses WHERE user_id = ${userId}`,
        sql`SELECT COUNT(*)::int AS count, COALESCE(AVG(total_score), 0)::float AS average FROM interview_sessions WHERE user_id = ${userId}`,
        sql`SELECT event_type AS type, latency_ms, created_at FROM events WHERE user_id = ${userId} ORDER BY id DESC LIMIT 50`,
      ]);
      return {
        analyses: analyses[0].count, avg_ats: Math.round(analyses[0].average * 10) / 10,
        interviews: interviews[0].count, avg_interview: Math.round(interviews[0].average * 10) / 10,
        recent_events: events,
      };
    },
  };
  return database;
}
