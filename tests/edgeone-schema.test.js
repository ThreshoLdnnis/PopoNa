// Optional integration test in a fresh in-memory PostgreSQL database.
// npm install --prefix ./build/pgtest --no-save --ignore-scripts @electric-sql/pglite@0.3.14
// PowerShell: $env:NODE_PATH = (Resolve-Path ./build/pgtest/node_modules).Path
// node --test tests/edgeone-schema.test.js
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {test} from 'node:test';
import {deflateSync} from 'node:zlib';

const require = createRequire(import.meta.url);
let pgPath;
try {
  pgPath = require.resolve('@electric-sql/pglite');
} catch (error) {
  if (error.code !== 'MODULE_NOT_FOUND') throw error;
}
const schema = readFileSync(new URL('../deploy/edgeone/schema.sql', import.meta.url), 'utf8');
const first = deflateSync('private test snapshot').toString('base64');
const second = deflateSync('updated test snapshot').toString('base64');

test('EdgeOne PostgreSQL RPCs', {
  skip: !pgPath && 'Install the optional @electric-sql/pglite test dependency to run the SQL integration suite'
}, async t => {
  const {PGlite} = require(pgPath);
  const db = new PGlite();
  t.after(() => db.close());
  const load = async () => (await db.query('SELECT public.popona_load() AS result')).rows[0].result;
  const save = async (version, snapshot) => (await db.query(
    'SELECT public.popona_save(expected_version => $1, new_snapshot => $2) AS result',
    [version, snapshot]
  )).rows[0].result;
  const denied = {code: '42501'};

  // Simulate permissive default GRANTs. The migration has to remove them.
  await db.exec(`
    CREATE ROLE anon NOLOGIN;
    CREATE ROLE authenticated NOLOGIN;
    CREATE ROLE service_role NOLOGIN BYPASSRLS;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO anon, authenticated;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO anon, authenticated;
  `);
  await db.exec(schema);

  await t.test('initialization and same-version writers', async () => {
    await db.exec('SET ROLE service_role');
    assert.deepEqual(await load(), {version: 0, snapshot: null});
    assert.deepEqual(await save(0, first), {saved: true, version: 1});
    assert.deepEqual(await save(0, second), {saved: false, version: 1});
    assert.deepEqual(await load(), {version: 1, snapshot: first});
    assert.deepEqual(await save(1, second), {saved: true, version: 2});
    assert.deepEqual(await save(1, first), {saved: false, version: 2});
    assert.deepEqual(await load(), {version: 2, snapshot: second});
    await db.exec('RESET ROLE');
  });

  await t.test('rerunning SQL preserves data and version', async () => {
    await db.exec(schema);
    await db.exec('SET ROLE service_role');
    assert.deepEqual(await load(), {version: 2, snapshot: second});
    await db.exec('RESET ROLE');
  });

  for (const role of ['anon', 'authenticated']) {
    await t.test(role + ' cannot read or modify private state through SQL or RPC', async () => {
      await db.exec('SET ROLE ' + role);
      await assert.rejects(load(), denied);
      await assert.rejects(save(2, first), denied);
      await assert.rejects(db.query('SELECT * FROM public.popona_state'), denied);
      await assert.rejects(db.query('UPDATE public.popona_state SET version = 3'), denied);
      await assert.rejects(db.query('DELETE FROM public.popona_state'), denied);
      await db.exec('RESET ROLE');
    });
  }

  await t.test('accidental future client grants still fail closed', async () => {
    await db.exec(`
      GRANT EXECUTE ON FUNCTION public.popona_load() TO PUBLIC;
      GRANT EXECUTE ON FUNCTION public.popona_save(bigint, text) TO PUBLIC;
      GRANT SELECT, UPDATE ON public.popona_state TO PUBLIC;
      SET ROLE anon;
    `);
    await assert.rejects(load(), denied);
    await assert.rejects(save(2, first), denied);
    assert.deepEqual((await db.query('SELECT * FROM public.popona_state')).rows, []);
    assert.deepEqual((await db.query('UPDATE public.popona_state SET version = 3 RETURNING *')).rows, []);
    await db.exec('RESET ROLE');
    await db.exec(schema);
  });

  await t.test('invalid or oversized writes leave the previous snapshot intact', async () => {
    await db.exec('SET ROLE service_role');
    for (const [version, snapshot] of [[null, first], [-1, first], [2, null], [2, ''], [2, '===='], [2, '!!!!!!==']]) {
      await assert.rejects(save(version, snapshot), error => error.code.startsWith('22'));
    }
    await assert.rejects(db.query("SELECT public.popona_save(2, repeat('AAAA', 2097153))"), {code: '22023'});
    assert.deepEqual(await load(), {version: 2, snapshot: second});
    await db.exec('RESET ROLE');
  });

  await t.test('a missing row cannot silently become an empty database', async () => {
    await db.exec('DELETE FROM public.popona_state; SET ROLE service_role;');
    await assert.rejects(load(), {code: 'P0002'});
    await assert.rejects(save(0, first), {code: 'P0002'});
  });
});
