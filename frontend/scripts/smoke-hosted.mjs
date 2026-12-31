// Explicit hosted integration verification. Run only inside an authorized environment.
// All records and model inputs are synthetic; no account credentials or prompts are logged.
import { randomUUID } from 'node:crypto';
import { createServer } from 'node:http';
import { once } from 'node:events';
import { neon } from '@neondatabase/serverless';
import { createAuthHandler } from '../server/auth.js';

const nonce = randomUUID();
const emails = [`smoke-${nonce}@example.invalid`, `smoke-other-${nonce}@example.invalid`];
const credentials = email => ({ email, password: randomUUID() });
const accounts = emails.map(credentials);
const connection = process.env.DATABASE_URL || process.env.POSTGRES_URL;
const assert = (condition, message) => { if (!condition) throw new Error(message); };
const pass = (name, detail='') => console.log(`[CAREERPILOT SMOKE] PASS ${name}${detail ? ' — ' + detail : ''}`);
let attemptedSignup = false;
let stage = 'configuration';
const server = createServer(createAuthHandler());
async function request(path, method='GET', body, token) {
  const response = await fetch(`http://127.0.0.1:${server.address().port}/api${path}`, {
    method,
    headers: { ...(body ? {'Content-Type':'application/json'} : {}), ...(token ? {Authorization:'Bearer '+token} : {}) },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(45000),
  });
  let data;
  try { data = await response.json(); } catch { throw new Error('Non-JSON response'); }
  return {status:response.status,data};
}
async function expectStatus(path, status, method, body, token) {
  const started=Date.now();
  const result=await request(path,method,body,token);
  if(result.status!==status){
    const detail=typeof result.data?.detail==='string'&&/^The (AI|model|cloud model) (returned|did not return|response exceeded|could not complete)/.test(result.data.detail)?' ('+result.data.detail+')':'';
    throw new Error(`${path}: expected HTTP ${status}, received ${result.status}${detail}`);
  }
  pass(path,`HTTP ${status}, ${Date.now()-started}ms`);
  return result.data;
}
try {
  assert(connection && process.env.SECRET_KEY && process.env.GROQ_API_KEY,'Missing required server environment');
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  stage='database and model readiness';
  const health=await expectStatus('/health',200);
  assert(health.capabilities?.auth===true && health.capabilities?.ai===true,'Configured model not ready');
  pass('Neon and Groq model-list readiness');
  stage='authorization and registration';
  await expectStatus('/dashboard',401);
  attemptedSignup=true;
  const first=await expectStatus('/auth/register',201,'POST',accounts[0]);
  const second=await expectStatus('/auth/register',201,'POST',accounts[1]);
  const login=await expectStatus('/auth/login',200,'POST',accounts[0]);
  assert(first.token && login.token && second.token,'Missing token');
  const token=login.token;
  stage='knowledge indexing';
  const knowledge=await expectStatus('/knowledge/add',200,'POST',{source:'smoke-notes.txt',text:'The fictional project uses Python, FastAPI, and PostgreSQL. The distinctive code word is cobalt falcon. Database indexes improve SQL query performance.'},token);
  assert(knowledge.chunks>0,'No indexed chunks');
  stage='actual Groq career chat and retrieval';
  const chat=await expectStatus('/chat',200,'POST',{query:'What is the distinctive code word in the fictional project knowledge?'},token);
  assert(typeof chat.answer==='string' && chat.answer.toLowerCase().includes('cobalt falcon'),'Model answer did not reflect retrieved text');
  assert(chat.sources?.some(s=>s.source==='upload:smoke-notes.txt'),'Uploaded text not retrieved');
  pass('Grounded AI response and source retrieval');
  stage='actual Groq resume analysis';
  const resume_text='Synthetic candidate has Python, FastAPI, SQL, and PostgreSQL project experience; implemented an API and unit tests.';
  const job_text='Seeking a Python developer who uses FastAPI, PostgreSQL, SQL, Docker and unit tests to build APIs.';
  const analysis=await expectStatus('/analysis',200,'POST',{resume_text,job_text},token);
  assert(analysis.plan_mode==='llm' && analysis.plan?.length===7 && Number.isInteger(analysis.analysis_id),'No valid LLM plan or persisted analysis');
  pass('Actual seven-day AI plan and ATS analysis');
  stage='actual Groq interview workflow';
  const interview=await expectStatus('/interview/start',200,'POST',{resume_text,job_text,difficulty:'medium'},token);
  assert(interview.question && Number.isInteger(interview.session_id),'No interview session');
  await expectStatus('/interview/answer',404,'POST',{session_id:interview.session_id,question:interview.question,answer:'Synthetic unauthorized answer'},second.token);
  const response=await expectStatus('/interview/answer',200,'POST',{session_id:interview.session_id,question:interview.question,answer:'I would inspect query plans, validate input and write tests for expected requests and edge cases.'},token);
  assert(Number.isFinite(response.evaluation?.score) && response.next_question,'No valid interview evaluation');
  pass('Actual interview evaluation and cross-account isolation');
  stage='dashboard persistence';
  const dashboard=await expectStatus('/dashboard',200,'GET',undefined,token);
  const isolated=await expectStatus('/dashboard',200,'GET',undefined,second.token);
  assert(dashboard.analyses===1 && dashboard.interviews===1 && isolated.analyses===0 && isolated.interviews===0,'Dashboard persistence or owner isolation failed');
  pass('Persisted analysis and interview; other account isolated');
} catch(error) {
  const safe=String(error.message||'Unknown error');
  // Only print controlled status/assertion messages, not provider/database errors.
  console.error(`[CAREERPILOT SMOKE] FAIL ${stage}: ${/^(?:\/|Missing |Configured |No |Model answer|Uploaded text|Dashboard persistence|Non-JSON)/.test(safe)?safe.split('\n')[0].slice(0,200):error.name||'Error'}`);
  process.exitCode=1;
} finally {
  if(attemptedSignup && connection) {
    try {
      const sql=neon(connection);
      await sql.transaction([
        sql`DELETE FROM events WHERE user_id IN (SELECT id FROM users WHERE email=${emails[0]} OR email=${emails[1]})`,
        sql`DELETE FROM career_knowledge WHERE user_id IN (SELECT id FROM users WHERE email=${emails[0]} OR email=${emails[1]})`,
        sql`DELETE FROM analyses WHERE user_id IN (SELECT id FROM users WHERE email=${emails[0]} OR email=${emails[1]})`,
        sql`DELETE FROM interview_sessions WHERE user_id IN (SELECT id FROM users WHERE email=${emails[0]} OR email=${emails[1]})`,
        sql`DELETE FROM users WHERE email=${emails[0]} OR email=${emails[1]}`,
      ]);
      pass('Synthetic database records cleaned up');
    } catch { console.error('[CAREERPILOT SMOKE] FAIL synthetic account cleanup'); process.exitCode=1; }
  }
  if(server.listening) { server.closeAllConnections(); await new Promise(resolve=>server.close(resolve)); }
}
