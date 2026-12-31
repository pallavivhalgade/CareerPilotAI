import { createHmac } from 'node:crypto';
import { compare, hash } from 'bcryptjs';
import { SignJWT, jwtVerify } from 'jose';
import { getDatabase } from './database.js';
import { createCloudAI, CloudError } from './cloud-ai.js';

const WINDOW_MS = 15 * 60 * 1000;
const AI_ROUTES = new Set(['/analysis', '/resume/extract', '/interview/start', '/interview/answer', '/chat', '/knowledge/add', '/requirements']);

class HttpError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function readBody(req) {
  if (!String(req.headers['content-type'] || '').toLowerCase().startsWith('application/json')) {
    throw new HttpError(415, 'Send the account details as JSON.');
  }
  let body = req.body;
  if (body === undefined) {
    let size = 0;
    const chunks = [];
    for await (const chunk of req) {
      size += Buffer.byteLength(chunk);
      if (size > 8192) throw new HttpError(413, 'The account details are too large.');
      chunks.push(Buffer.from(chunk));
    }
    body = Buffer.concat(chunks).toString('utf8');
  }
  if (Buffer.isBuffer(body)) body = body.toString('utf8');
  if (typeof body === 'string') {
    if (Buffer.byteLength(body) > 8192) throw new HttpError(413, 'The account details are too large.');
    try { body = JSON.parse(body); } catch { throw new HttpError(400, 'The account details could not be read.'); }
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) throw new HttpError(400, 'Enter an email address and password.');
  const email = typeof body.email === 'string' ? body.email.trim().toLowerCase() : '';
  const password = body.password;
  if (!email || email.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/u.test(email)) throw new HttpError(422, 'Enter a valid email address.');
  if (typeof password !== 'string' || password.length < 6) throw new HttpError(422, 'Use a password with at least 6 characters.');
  if (Buffer.byteLength(password, 'utf8') > 72) throw new HttpError(422, 'Use a shorter password (up to 72 UTF-8 bytes).');
  return { email, password };
}

async function readCloudBody(req) {
  if (!String(req.headers['content-type'] || '').toLowerCase().startsWith('application/json')) throw new HttpError(415,'Submit text as JSON.');
  let body=req.body;
  if(body===undefined){
    const parts=[];let size=0;
    for await(const chunk of req){size+=Buffer.byteLength(chunk);if(size>250000)throw new HttpError(413,'Input is too large.');parts.push(Buffer.from(chunk));}
    body=Buffer.concat(parts).toString('utf8');
  }
  if(Buffer.isBuffer(body))body=body.toString('utf8');
  if(typeof body==='string'){if(Buffer.byteLength(body)>250000)throw new HttpError(413,'Input is too large.');try{body=JSON.parse(body);}catch{throw new HttpError(400,'Invalid JSON.');}}
  if(!body||typeof body!=='object'||Array.isArray(body)||Buffer.byteLength(JSON.stringify(body))>250000)throw new HttpError(400,'Invalid or oversized request.');
  return body;
}

function routePath(req) {
  const url = new URL(req.url || '/', 'http://localhost');
  // Vercel rewrites /api/* to this function. Local tests use the original path.
  const rewritten = req.query?.path ?? url.searchParams.get('path');
  return rewritten != null ? '/' + String(rewritten).replace(/^\/+|\/+$/g, '') : url.pathname.replace(/^\/api/, '').replace(/\/$/, '') || '/';
}

function json(res, status, payload) {
  res.statusCode = status;
  res.setHeader('Content-Type', 'application/json; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.end(JSON.stringify(payload));
}

export function createAuthHandler({ getStore = getDatabase, getSecret = () => process.env.SECRET_KEY, now = () => Date.now(), attemptLimit = 20, cloud = createCloudAI() } = {}) {
  return async function handleRequest(req, res) {
    const path = routePath(req);
    const accountRoute = path === '/auth/register' || path === '/auth/login';
    if (!accountRoute && path !== '/health' && path !== '/dashboard' && !AI_ROUTES.has(path)) return json(res, 404, { detail: 'API endpoint not found.' });
    const expectedMethod = accountRoute || (AI_ROUTES.has(path) && path !== '/requirements') ? 'POST' : 'GET';
    if (req.method !== expectedMethod) {
      res.setHeader('Allow', expectedMethod);
      return json(res, 405, { detail: 'This request method is not supported.' });
    }
    try {
      const secret = getSecret();
      if (typeof secret !== 'string' || secret.length < 32) throw new Error('A secure SECRET_KEY is required');
      const key = new TextEncoder().encode(secret);
      const store = getStore();
      if (path === '/health') {
        await store.health();
        const ai = await cloud.ready();
        return json(res, 200, { status: 'ok', service: 'careerpilot-cloud', capabilities: { auth: true, ai, document_mode: 'browser', provider: 'groq', retrieval_mode: 'hosted_lexical_fusion' } });
      }
      if (accountRoute) {
        const address = req.headers['x-real-ip'] || req.socket?.remoteAddress || 'unknown';
        const attemptKey = createHmac('sha256', key).update(String(address)).digest('hex');
        const windowStart = Math.floor(now() / WINDOW_MS) * WINDOW_MS;
        if (await store.consumeAttempt(attemptKey, windowStart) > attemptLimit) {
          res.setHeader('Retry-After', String(Math.max(1, Math.ceil((windowStart + WINDOW_MS - now()) / 1000))));
          throw new HttpError(429, 'Too many sign-in attempts. Please wait a few minutes and try again.');
        }
        const { email, password } = await readBody(req);
        let user;
        if (path === '/auth/register') {
          // The unique constraint also handles two simultaneous signup requests.
          user = await store.createUser(email, await hash(password, 12));
          if (!user) throw new HttpError(409, 'An account with this email already exists. Please sign in.');
        } else {
          user = await store.findUserByEmail(email);
          const valid = user ? await compare(password, user.password_hash) : (await hash(password, 12), false);
          if (!valid) throw new HttpError(401, 'Invalid email or password.');
        }
        const issuedAt = Math.floor(now() / 1000);
        const token = await new SignJWT({}).setProtectedHeader({ alg: 'HS256', typ: 'JWT' })
          .setSubject(String(user.id)).setIssuedAt(issuedAt).setExpirationTime(issuedAt + 86400).sign(key);
        return json(res, path === '/auth/register' ? 201 : 200, { token });
      }
      const authorization = req.headers.authorization;
      if (typeof authorization !== 'string' || !authorization.startsWith('Bearer ')) throw new HttpError(401, 'Please sign in to continue.');
      let subject;
      try {
        const { payload } = await jwtVerify(authorization.slice(7), key, { algorithms: ['HS256'], currentDate: new Date(now()) });
        if (!/^\d+$/.test(payload.sub || '')) throw new Error('Invalid subject');
        subject = Number(payload.sub);
      } catch { throw new HttpError(401, 'Your session has expired. Please sign in again.'); }
      const user = await store.findUserById(subject);
      if (!user) throw new HttpError(401, 'Your account could not be found. Please sign in again.');
      if (path === '/dashboard') return json(res, 200, await store.dashboard(user.id));
      const modelRoute = ['/analysis','/chat','/interview/start','/interview/answer'].includes(path);
      if (modelRoute && !(await cloud.ready())) throw new HttpError(503, 'Cloud AI is not configured or the selected model is unavailable.');
      const windowStart = Math.floor(now() / WINDOW_MS) * WINDOW_MS;
      // Per-account and shared project throttling guard the free provider quota.
      const scope = modelRoute ? 'model' : 'documents';
      const attemptKey = createHmac('sha256',key).update('cloud:'+scope+':'+String(subject)).digest('hex');
      if (await store.consumeAttempt(attemptKey,windowStart) > (modelRoute?8:20)) throw new HttpError(429,'Request limit reached. Please wait a few minutes.');
      if (modelRoute) {
        const globalKey=createHmac('sha256',key).update('cloud:project:model').digest('hex');
        if(await store.consumeAttempt(globalKey,windowStart)>30)throw new HttpError(429,'The shared model limit has been reached. Please try again later.');
      }
      const body = req.method==='POST' ? await readCloudBody(req) : {};
      const query = Object.fromEntries(new URL(req.url||'/','http://localhost').searchParams);
      return json(res,200,await cloud.handle(path,{body,query,store,user}));
    } catch (error) {
      if (error instanceof HttpError || error instanceof CloudError) return json(res, error.status, { detail: error.message });
      // Never return database connection strings or credentials to the browser.
      console.error('Account request failed:', error.code || error.name || 'Error');
      return json(res, 503, { detail: 'The account service is temporarily unavailable. Please try again later.' });
    }
  };
}
