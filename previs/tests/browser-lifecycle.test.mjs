// A missing Chromium executable must let a headless worker report its failure and exit.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';

for (const mode of ['launch', 'page', 'close', 'normal']) {
  test('release the film server on ' + mode, (t) => {
    const cwd = mkdtempSync(join(tmpdir(), 'film-server-'));
    t.after(() => rmSync(cwd, { recursive: true, force: true }));
    mkdirSync(join(cwd, 'lib'));
    copyFileSync(new URL('../lib/browser.mjs', import.meta.url), join(cwd, 'lib/browser.mjs'));
    const stub = join(cwd, 'node_modules/playwright');
    mkdirSync(stub, { recursive: true });
    writeFileSync(join(stub, 'index.js'), `
      const mode = process.argv[1];
      exports.chromium = { async launch() {
        if (mode === 'launch') throw new Error('launch');
        return {
          async newPage() { throw new Error('page'); },
          async close() {
            console.log('closing');
            if (mode !== 'normal') throw new Error('close');
          }
        };
      } };
    `);
    // No forced exit. A listener left behind would keep this child alive.
    const result = spawnSync(process.execPath, ['--input-type=module', '-e', `
      import { openFilm } from './lib/browser.mjs';
      try {
        const film = await openFilm('sample.js', { pages: process.argv[1] === 'page' ? 1 : 0 });
        await Promise.all([film.close(), film.close()]);
        console.log('normal');
      } catch (error) { console.log(error.message); }
    `, mode], { cwd, timeout: 4500, encoding: 'utf8' });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stdout.trim(), mode === 'launch' ? mode : 'closing\n' + mode);
  });
}
