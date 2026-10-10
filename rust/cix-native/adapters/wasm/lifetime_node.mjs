import { readFile, stat } from 'node:fs/promises';
import { runLifetime } from './lifetime_contract.mjs';
const path = process.argv[2];
if (!path || (await stat(path)).size > 16 * 1024 * 1024) throw new Error('pass bounded actual WASM');
const result = await runLifetime(await readFile(path));
console.log(JSON.stringify(result));
