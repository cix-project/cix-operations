'use strict';
// CIX-262: independent application for an explicitly installed private package.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const LIMIT = 1 << 20, CAP = 7, MAX_CALLS = 200000;
const hash = data => crypto.createHash('sha256').update(data).digest('hex');

function encode(encoder, name, input, dir) {
  const chunks = [], progress = [];
  let total = 0, consumed = 0, needsOutput = 0;
  function record(op, offered, r) {
    assert(progress.length < MAX_CALLS, 'call limit');
    assert(Buffer.isBuffer(r.data));
    assert(Number.isSafeInteger(r.consumed) && r.consumed >= 0 && r.consumed <= offered);
    assert(Number.isSafeInteger(r.produced) && r.produced === r.data.length && r.produced <= CAP);
    assert([1, 2, 3].includes(r.state));
    total += r.produced; consumed += r.consumed;
    assert(total <= LIMIT, 'archive limit');
    if (r.state === 2) {
      needsOutput++;
      assert(r.consumed || r.produced, 'stalled backpressure');
    }
    chunks.push(r.data);
    progress.push({op, offered, consumed:r.consumed, produced:r.produced, state:r.state});
    return r.state;
  }
  const fragments = [1, 17, 3, 257, 2, 4093, 31];
  let pos = 0, fragment = 0;
  while (pos < input.length) {
    const end = Math.min(input.length, pos + fragments[fragment++ % fragments.length]);
    let state = 1;
    while (pos < end || state === 2) {
      const offered = end - pos;
      const r = encoder.process(input.subarray(pos, end), CAP);
      state = record('Process', offered, r);
      assert(state !== 3, 'premature finish');
      assert(!offered || r.consumed || r.produced, 'stalled input');
      pos += r.consumed;
    }
    do {
      state = record('Flush', 0, encoder.flush(CAP));
      assert(state !== 3, 'flush terminated archive');
    } while (state === 2);
    assert.equal(state, 1);
  }
  let state;
  do {
    const r = encoder.finish(CAP);
    state = record('Finish', 0, r);
    assert(state === 3 || (state === 2 && r.produced), 'finish stalled');
  } while (state !== 3);
  assert.equal(consumed, input.length);
  assert(needsOutput > 0, 'no actual backpressure');
  const archive = Buffer.concat(chunks, total);
  assert.equal(archive.subarray(0, 5).toString('ascii'), 'CIXG1');
  fs.writeFileSync(path.join(dir, name + '.cixg'), archive, {flag:'wx'});
  fs.writeFileSync(path.join(dir, name + '-progress.json'), JSON.stringify(progress) + '\n', {flag:'wx'});
  return {name, consumed, produced:total, needsOutput, calls:progress.length,
    inputSha256:hash(input), archiveSha256:hash(archive)};
}

function main(fixtureDir, outputDir) {
  assert(path.isAbsolute(fixtureDir) && path.isAbsolute(outputDir));
  // The qualification owner pins package/source/providers before this application.
  const {Encoder, Decoder} = require('cix-native-node');
  const options = {profile:1, workers:1, outputLimit:LIMIT, memoryLimit:64 << 20};
  const a = new Encoder(options), b = new Encoder(options);
  const results = [];
  const input = name => fs.readFileSync(path.join(fixtureDir, name + '.raw'));
  try {
    results.push(encode(a, 'fragmented-binary', input('fragmented-binary'), outputDir));
    a.reset();
    results.push(encode(a, 'empty', input('empty'), outputDir));
    a.reset();
    // Cancel fences the next call only; no in-flight interruption claim.
    a.process(Buffer.from([0, 255, 9]), CAP);
    a.cancel();
    assert.throws(() => a.process(Buffer.from([7]), CAP), /cancelled/);
    assert.throws(() => a.flush(CAP), /cancelled/);
    assert.throws(() => a.finish(CAP), /cancelled/);
    results.push(encode(b, 'unrelated', input('unrelated'), outputDir));
    a.reset();
    results.push(encode(a, 'reset', input('reset'), outputDir));
    const truncated = fs.readFileSync(path.join(outputDir, 'fragmented-binary.cixg')).subarray(0, 6);
    const decoder = new Decoder(options);
    try {
      assert.throws(() => {
        let pos = 0, calls = 0;
        while (pos < truncated.length) {
          assert(++calls < 100, 'decode call bound');
          const result = decoder.process(truncated.subarray(pos), CAP);
          assert(result.consumed || result.produced, 'truncated decode stalled');
          pos += result.consumed;
        }
        for (let count = 0; count < 100; ++count) {
          const result = decoder.finish(CAP);
          if (result.state === 3) return;
          assert(result.produced, 'truncated finish stalled');
        }
        assert.fail('truncated finish call bound');
      }, /invalid CIX stream result/);
    } finally { decoder.dispose(); decoder.dispose(); }
  } finally { a.dispose(); a.dispose(); b.dispose(); b.dispose(); }
  assert.throws(() => a.process(Buffer.from([1]), CAP), /disposed/);
  assert.throws(() => b.finish(CAP), /disposed/);
  fs.writeFileSync(path.join(outputDir, 'producer-result.json'), JSON.stringify({issue:'CIX-262', results,
    cancelNextCall:true, resetReuse:true, unrelatedHandle:true, disposal:true, truncatedDecodeRejected:true, packageResolution:require.resolve('cix-native-node'), cRestoration:'separate process required'}, null, 2) + '\n', {flag:'wx'});
}
if (require.main === module) {
  assert.equal(process.argv.length, 4, 'usage: main.cjs absolute-fixtures absolute-output');
  main(...process.argv.slice(2));
}
module.exports = {encode};
