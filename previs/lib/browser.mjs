// Opens the drawing page in a headless browser and serves it from this machine only.
import { createReadStream, existsSync, statSync } from 'node:fs';
import { createServer } from 'node:http';
import { createRequire } from 'node:module';
import { cpus } from 'node:os';
import { basename, dirname, extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

export const HOME = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const TYPES = { '.js': 'text/javascript', '.mjs': 'text/javascript', '.html': 'text/html', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg' };

// Software drawing gives the same picture on every machine, with or without a graphics card.
const FLAGS = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
  '--force-device-scale-factor=1', '--force-color-profile=srgb', '--disable-background-timer-throttling',
  '--disable-renderer-backgrounding', '--disable-dev-shm-usage'];

function playwright() {
  for (const from of [join(HOME, 'package.json'), join(process.cwd(), 'package.json')]) {
    try { return createRequire(from)('playwright'); } catch { /* try the next place */ }
  }
  throw new Error('drawing needs Playwright and its browser: npm install playwright && npx playwright install chromium');
}

// Serve the toolkit under / and the folder of a film from elsewhere under /film/. `sinks` maps a stream name to
// a function that takes each posted body and returns a promise, which slows the page to our pace.
async function serve(filmFolder, sinks) {
  const server = createServer(async (request, reply) => {
    const url = new URL(request.url, 'http://localhost');
    if (request.method === 'POST' && url.pathname === '/sink') {
      try {
        const parts = [];
        for await (const part of request) parts.push(part);
        if (reply.destroyed) return;
        await sinks.get(url.searchParams.get('stream'))(Buffer.concat(parts));
        if (!reply.destroyed) reply.writeHead(200).end();
      } catch (error) {
        // The browser can close with a partially uploaded frame still in flight.
        if (!reply.destroyed && !request.aborted) reply.writeHead(500).end(String(error));
      }
      return;
    }
    const inFilm = url.pathname.startsWith('/film/');
    const root = inFilm ? filmFolder : HOME;
    const path = normalize(join(root, decodeURIComponent(url.pathname.slice(inFilm ? 5 : 0))));
    if (!(path + sep).startsWith(root + sep) || !existsSync(path) || !statSync(path).isFile()) { reply.writeHead(404).end(); return; }
    reply.writeHead(200, { 'content-type': TYPES[extname(path)] ?? 'application/octet-stream', 'cache-control': 'no-store' });
    createReadStream(path).pipe(reply);
  });
  await new Promise((done, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      server.off('error', reject);
      done();
    });
  });
  return server;
}

// Open `pages` copies of a film. Each has `call(name, ...arguments)` for the functions in draw.js.
export async function openFilm(filmPath, { pages = 1 } = {}) {
  const { chromium } = playwright();
  const file = resolve(filmPath);
  const sinks = new Map();
  // A film of the toolkit keeps its own address, so that it can import from the film next door.
  const inside = file.startsWith(HOME + sep);
  const address = (inside ? file.slice(HOME.length) : `/film/${basename(file)}`).split(sep).map(encodeURIComponent).join('/');
  const server = await serve(dirname(file), sinks);
  let browser, closing;
  const close = () => closing ??= (async () => {
    try { await browser?.close(); }
    finally {
      await new Promise((done) => {
        server.close(done);
        server.closeAllConnections();
      });
    }
  })();
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    browser = await chromium.launch({ args: FLAGS });
    const opened = await Promise.all(Array.from({ length: Math.min(pages, cpus().length) }, async () => {
      const page = await browser.newPage();
      const trouble = [];
      page.on('pageerror', (error) => trouble.push(error.message));
      page.on('console', (message) => { if (message.type() === 'error') trouble.push(message.text()); });
      await page.goto(`${base}/kit/page.html`);
      await page.waitForFunction(() => document.title === 'ready', null, { timeout: 20000 }).catch(() => {
        throw new Error(`the drawing page did not start: ${trouble.join(' | ')}`);
      });
      const call = (name, ...rest) => page.evaluate(([n, a]) => window.previs[n](...a), [name, rest]);
      const info = await call('open', base + address);
      return { call, info, trouble };
    }));
    return { pages: opened, sinks, close };
  } catch (error) {
    // A secondary shutdown error must not obscure the launch or page error.
    await close().catch(() => {});
    throw error;
  }
}
