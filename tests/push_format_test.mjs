// Verify the Worker's Web Push encryption against RFC 8291, as a receiver would.
// Decrypts a real payload from worker/ishtryemta-live.js the way a browser does
// (RFC 8291 + RFC 8188). Run: node tests/push_format_test.mjs
// Exits non-zero if the Worker's encryptor stops producing something a browser
// can read — the 2026-12-19 failure, where FCM answered 201 and the phone
// discarded every push in silence.
import fs from 'node:fs';
import { webcrypto } from 'node:crypto';
const crypto = globalThis.crypto || webcrypto;

const src = fs.readFileSync(new URL('../worker/ishtryemta-live.js', import.meta.url), 'utf8');
const begin = src.indexOf('// --- WEB PUSH BEGIN ---');
const end = src.indexOf('// --- WEB PUSH END ---');
if (begin < 0 || end < 0) throw new Error('push block not found');
const block = src.slice(begin, end);

// Evaluate the worker's own functions so we test the real code, not a copy.
const factory = new Function(block + '\nreturn {encryptPush, sendWebPush, b64urlEncode, b64urlDecode, concatBytes, hmacSha256};');
const W = factory();

function b64u(buf) {
  return Buffer.from(buf).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
function unb64u(s) {
  return new Uint8Array(Buffer.from(s.replace(/-/g, '+').replace(/_/g, '/'), 'base64'));
}

async function hmac(key, data) {
  const k = await crypto.subtle.importKey('raw', key, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', k, data));
}

// RFC 8291 receiver side.
async function decryptRfc8291(sub, enc, body) {
  // Parse the RFC 8188 header out of the body, exactly as a browser does.
  const idlen = body[20];
  const saltIn = body.slice(0, 16);
  const keyid = body.slice(21, 21 + idlen);
  const ciphertext = body.slice(21 + idlen);
  const clientPriv = sub._priv;
  const clientPub = unb64u(sub.keys.p256dh);
  const auth = unb64u(sub.keys.auth);
  const salt = saltIn;
  const serverPub = keyid;
  const serverKey = await crypto.subtle.importKey('raw', serverPub, { name: 'ECDH', namedCurve: 'P-256' }, false, []);
  const shared = new Uint8Array(await crypto.subtle.deriveBits({ name: 'ECDH', public: serverKey }, clientPriv, 256));
  const info = Buffer.concat([
    Buffer.from('WebPush: info\0', 'utf8'), Buffer.from(clientPub), Buffer.from(serverPub),
  ]);
  const ikm = (await hmac(auth, shared)).slice(0, 0); // placeholder
  // HKDF-Expand(salt=auth, ikm=shared, info, 32)
  const prk1 = await hmac(auth, shared);
  const t1 = await hmac(prk1, Buffer.concat([info, Buffer.from([1])]));
  const ikmFinal = t1.slice(0, 32);
  const prk = await hmac(salt, ikmFinal);
  const cek = (await hmac(prk, Buffer.concat([Buffer.from('Content-Encoding: aes128gcm\0', 'utf8'), Buffer.from([1])]))).slice(0, 16);
  const nonce = (await hmac(prk, Buffer.concat([Buffer.from('Content-Encoding: nonce\0', 'utf8'), Buffer.from([1])]))).slice(0, 12);
  const key = await crypto.subtle.importKey('raw', cek, { name: 'AES-GCM' }, false, ['decrypt']);
  const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: nonce }, key, ciphertext);
  return Buffer.from(plain).toString('utf8');
}

(async () => {
  const keys = await crypto.subtle.generateKey({ name: 'ECDH', namedCurve: 'P-256' }, true, ['deriveBits']);
  const pubRaw = new Uint8Array(await crypto.subtle.exportKey('raw', keys.publicKey));
  const auth = crypto.getRandomValues(new Uint8Array(16));
  const sub = {
    endpoint: 'https://fcm.googleapis.com/fcm/send/TEST',
    keys: { p256dh: b64u(pubRaw), auth: b64u(auth) },
    _priv: keys.privateKey,
  };
  const payload = { title: 'نزل سعر ريدمي نوت 15 (4G)', body: 'من 18,444 لـ 17,999 جنيه', url: 'https://ishtryemta.com/products/redmi-note-15.html' };

  const enc = await W.encryptPush(sub, payload);
  console.log('body bytes:', enc.body.length, '| header framing ok:', enc.body[20] === 65 && enc.body[86] !== undefined);

  try {
    const out = await decryptRfc8291(sub, enc, enc.body);
    const clean = out.replace(/\u0002+$/,'').replace(/\u0000+$/,'');
    if (clean !== JSON.stringify(payload)) { console.error('FAIL: decrypted payload does not match'); process.exit(1); }
    if (enc.body[20] !== 65) { console.error('FAIL: body header missing the 65-byte key id'); process.exit(1); }
    console.log('PASS: RFC 8291 payload decrypts, header framing correct');
  } catch (e) {
    console.error('FAIL: a browser could not decrypt this payload ->', String(e.message).slice(0, 80));
    process.exit(1);
  }
})();
