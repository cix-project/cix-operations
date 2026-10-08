'use strict';
// Independent installed-addon consumer, CIX-254 / RC36.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');

const [addonPath, outputDir] = process.argv.slice(2);
assert.ok(addonPath && path.isAbsolute(addonPath) && addonPath.endsWith('.node'));
assert.ok(outputDir && path.isAbsolute(outputDir));
const exactAddon = fs.realpathSync(addonPath);
const { Context } = require(exactAddon);
fs.mkdirSync(outputDir, { recursive: false });
const binary = Buffer.alloc(32768);
for (let i = 0; i < binary.length; ++i) binary[i] = (i * 73 + (i >>> 8) * 19) & 255;
assert.equal(new Set(binary).size, 256);
const inputs = [['binary', binary], ['empty', Buffer.alloc(0)]];
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const records = [];
for (let cycle = 0; cycle < 2; ++cycle) {
  const ctx = new Context({ profile: 1, workers: 1, outputLimit: 1048576, memoryLimit: 67108864 });
  try {
    for (let repeat = 0; repeat < 3; ++repeat) {
      for (const [name, input] of inputs) {
        const expected = Buffer.from(input);
        const archive = ctx.encode(input);
        assert.ok(Buffer.isBuffer(archive) && archive.length > 0 && archive.length <= 1048576);
        assert.deepEqual(input, expected);
        const stem = `${cycle}-${repeat}-${name}`;
        fs.writeFileSync(path.join(outputDir, `${stem}.input`), expected, { flag: 'wx' });
        fs.writeFileSync(path.join(outputDir, `${stem}.cix`), archive, { flag: 'wx' });
        records.push({ stem, inputBytes: expected.length, inputSha256: hash(expected), archiveBytes: archive.length, archiveSha256: hash(archive) });
      }
    }
    ctx.dispose();
    ctx.dispose();
    for (const [, input] of inputs) assert.throws(() => ctx.encode(input), /context is disposed/);
  } finally {
    ctx.dispose();
  }
}
const maps = fs.readFileSync('/proc/self/maps', 'utf8').split('\n').filter(line => line.includes('.node') || line.includes('libcix_native.so'));
assert.ok(maps.some(line => line.endsWith(exactAddon)));
assert.ok(maps.some(line => line.includes('libcix_native.so')));
fs.writeFileSync(path.join(outputDir, 'node-result.json'), JSON.stringify({ status: 'PASS', addon: exactAddon, addonSha256: hash(fs.readFileSync(exactAddon)), node: process.version, napi: process.versions.napi, contexts: 2, archives: records, disposal: 'twice per Context; binary and empty encode rejected afterward', loaderMaps: maps }, null, 2) + '\n', { flag: 'wx' });
console.log('PASS independent Node consumer: 12 archives, repeated Context calls, double disposal, post-disposal rejection');
