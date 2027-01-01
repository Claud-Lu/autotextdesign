const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const { gunzipSync } = require('node:zlib');
const { randomBytes } = require('node:crypto');
const { join } = require('node:path');

function uploader(overrides = {}) {
    const source = readFileSync(join(__dirname, '../app/static/upload-v1.js'), 'utf8');
    return runInNewContext(source + '\nimageUpload', {
        Response, CompressionStream, FormData, window: {}, performance,
        setTimeout, clearTimeout, ...overrides
    });
}

test('compression is byte-exact and optional', async () => {
    const input = new Blob([Buffer.alloc(128 * 1024, 147)], {type:'image/bmp'});
    const {blob, transport} = await uploader().pack(input);
    assert.equal(transport, 'gzip');
    assert.equal(blob.type, input.type);
    assert.deepEqual(gunzipSync(await blob.arrayBuffer()), Buffer.from(await input.arrayBuffer()));
    for (const file of [new Blob([randomBytes(100000)]), new Blob(['small'])]) {
        assert.equal((await uploader().pack(file)).blob, file);
    }
    assert.equal((await uploader({ CompressionStream: undefined }).pack(input)).blob, input);
    const broken = uploader({ CompressionStream: class { constructor() { throw Error(); } } });
    assert.equal((await broken.pack(input)).blob, input);
});

test('large images and slow connections transfer one at a time', () => {
    const {canStart} = uploader();
    const small = {file:{size:10240}};
    const large = {file:{size:1024*1024}};
    const active = new Set([small]);
    assert(canStart(active,small,{}));
    assert(!canStart(active,large,{}));
    assert(!canStart(new Set([large]),small,{}));
    assert(!canStart(active,small,{effectiveType:'3g'}));
    assert(!canStart(active,small,{saveData:true}));
    assert(!canStart(new Set([small,{...small}]),small,{}));
});

test('one retry for a timeout, no retries for bad artwork or rate limits', async () => {
    for (const [codes, expected] of [[[524,200],2],[[408,408],2],[[400],1],[[429],1]]) {
        let sent = 0;
        class Request {
            upload = {};
            open() {}
            getResponseHeader() { return null; }
            send(form) {
                assert.equal(form.get('strategy'), 'strong');
                this.status = codes[sent++];
                this.response = { image_base64:'ok' };
                this.onloadend();
            }
        }
        const client = uploader({ XMLHttpRequest:Request,
            setTimeout:(fn,ms) => ms === 1500 ? setTimeout(fn,0) : undefined });
        const result = client.send('/api/preprocess', {
            file:new Blob(['small']), strategy:'strong'
        }, () => {});
        if (codes.includes(200)) assert.equal((await result).image_base64,'ok');
        else await assert.rejects(result);
        assert.equal(sent,expected);
    }
});

test('missing ink has specific help and a gentler retry after strong denoising', () => {
    const {failureHelp} = uploader();
    const error = new Error('未检测到有效墨迹');
    const help = failureHelp(error, 'strong');
    assert.match(help.reason, /墨迹/);
    assert.match(help.tip, /裁|对比度/);
    assert.equal(help.strategy, 'original');
    assert.equal(failureHelp(error, 'original').strategy, undefined);
    assert.equal(failureHelp({status: 413}).retry, false);
    assert.equal(failureHelp({status: 415}).retry, false);
    assert.equal(failureHelp({retryable: true}).retry, true);
    assert.doesNotMatch(failureHelp(new Error('PRIVATE')).reason, /PRIVATE/);
});

test('ink receipt stays on the unsaved job and is not attached to telemetry errors',async()=>{
    class Request {
        upload = {};
        open() {}
        getResponseHeader(key) { return key === 'X-Ink-Receipt' ? 'local-receipt' : null; }
        send() {
            this.status = 400;
            this.response = {detail:'未检测到有效墨迹'};
            this.onloadend();
        }
    }
    const job = {file:new Blob(['tiny']), strategy:'auto'};
    const client = uploader({XMLHttpRequest:Request});
    await assert.rejects(client.send('/api/preprocess',job,()=>{}),error=>{
        assert(!JSON.stringify(error).includes('local-receipt'));
        return true;
    });
    assert.equal(job.inkReceipt,'local-receipt');
});
