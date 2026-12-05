import { PGlite } from '@electric-sql/pglite';
import { vector } from '@electric-sql/pglite-pgvector';
import { pg_trgm } from '@electric-sql/pglite/contrib/pg_trgm';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';
import fs from 'node:fs';
import path from 'node:path';

const port = Number(process.env.PG_PORT || 5432);
const host = process.env.PG_HOST || '127.0.0.1';
const dataDir = process.env.PGLITE_DATA_DIR || path.resolve('.pglite-data');

if (dataDir !== 'memory://') {
  fs.mkdirSync(dataDir, { recursive: true });
}

const db = await PGlite.create({
  dataDir: dataDir === 'memory://' ? undefined : dataDir,
  extensions: { vector, pg_trgm },
});

await db.exec('CREATE EXTENSION IF NOT EXISTS vector;');
await db.exec('CREATE EXTENSION IF NOT EXISTS pg_trgm;');

const server = new PGLiteSocketServer({
  db,
  port,
  host,
  maxConnections: 20,
});

await server.start();
console.log(`PGlite socket server listening on postgresql://postgres:postgres@${host}:${port}/postgres (dataDir=${dataDir})`);

const shutdown = async () => {
  await server.stop();
  await db.close();
  process.exit(0);
};

process.on('SIGINT', shutdown);
process.on('SIGTERM', shutdown);
