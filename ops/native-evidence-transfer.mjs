import { createCipheriv, createDecipheriv, createHash, createPrivateKey, createPublicKey, generateKeyPairSync, publicEncrypt, privateDecrypt, randomBytes, constants } from "node:crypto";
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { deflateSync, crc32 as zlibCrc32 } from "node:zlib";

// shortcut: Node OAEP has no label option, so domain/context binding uses AES-GCM AAD instead; upgrade only if a reviewed need appears.
const DOMAIN = "carepulse-native-evidence-v1";
const OUTER_FORMAT = "cp-native-evidence-packet-v1";
const INNER_FORMAT = "cp-native-evidence-members-v1";
const MAX_PNG = 4 * 1024 * 1024;
const MAX_MANIFEST = 256 * 1024;
const MAX_TOTAL = 64 * 1024 * 1024;
const MAX_PACKET = 96 * 1024 * 1024;
const MATRIX_DIR = /^native-([a-z][a-z0-9-]*)-(en|ar)$/;
const MEMBER_PATH = /^native-[a-z][a-z0-9-]*-(en|ar)\/(manifest\.json|[0-6]\.png)$/;

function sha256(bytes) { return createHash("sha256").update(bytes).digest("hex"); }
function fail(message) { throw new Error("native-evidence-transfer: " + message); }
function fingerprintOf(keyInput) {
  if ((typeof keyInput === "string" || Buffer.isBuffer(keyInput)) && String(keyInput).includes("PRIVATE KEY")) fail("private key input rejected");
  const publicObject = typeof keyInput === "string" || Buffer.isBuffer(keyInput)
    ? createPublicKey(keyInput)
    : keyInput.type === "private" ? createPublicKey(keyInput) : keyInput;
  if (publicObject.type !== "public" || publicObject.asymmetricKeyType !== "rsa" || publicObject.asymmetricKeyDetails?.modulusLength !== 3072) {
    fail("native evidence key must be an RSA-3072 public key");
  }
  return sha256(publicObject.export({ type: "spki", format: "der" }));
}
function aadFor(packetId, sha, runId, attempt, pubkeyFp) {
  return Buffer.from([DOMAIN, packetId, sha, runId, attempt, pubkeyFp].join(":"));
}
function pngDimensions(bytes, pathLabel) {
  if (bytes.length < 24 || !bytes.subarray(0, 8).equals(Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]))) fail("invalid PNG signature in " + pathLabel);
  const width = bytes.readUInt32BE(16); const height = bytes.readUInt32BE(20);
  if (!width || !height) fail("invalid PNG dimensions in " + pathLabel);
  return { width, height };
}
function parseManifest(bytes, pathLabel) {
  if (bytes.length > MAX_MANIFEST) fail("manifest too large in " + pathLabel);
  let manifest;
  try { manifest = JSON.parse(bytes.toString("utf8")); } catch { fail("invalid manifest JSON in " + pathLabel); }
  if (!manifest || typeof manifest !== "object" || Array.isArray(manifest)) fail("invalid manifest in " + pathLabel);
  const keys = Object.keys(manifest).sort().join(",");
  if (keys !== "attempt,capture,manifest,run,sha,state") fail("unexpected manifest fields in " + pathLabel);
  if (manifest.capture !== "ci-viewport" || !/^[0-9a-f]{40}$/.test(manifest.sha) || !Array.isArray(manifest.manifest) || manifest.manifest.length !== 7) {
    fail("invalid manifest provenance in " + pathLabel);
  }
  return manifest;
}
function requireManifestProvenance(manifest, context, pathLabel) {
  if (manifest.sha !== context.sha || String(manifest.run) !== String(context.runId) || String(manifest.attempt) !== String(context.attempt)) {
    fail("manifest provenance mismatch in " + pathLabel);
  }
}
function requireManifestEntries(manifest, pngByName, locale, pathLabel) {
  const filenames = manifest.manifest.map(entry => entry?.filename);
  const expected = ["0.png", "1.png", "2.png", "3.png", "4.png", "5.png", "6.png"];
  if (new Set(filenames).size !== 7 || expected.some(name => !filenames.includes(name))) fail("manifest entry coverage invalid in " + pathLabel);
  for (const entry of manifest.manifest) {
    const png = pngByName.get(entry.filename);
    if (!png || entry.sha256 !== sha256(png.bytes)) fail("manifest hash mismatch in " + pathLabel + " for " + entry.filename);
    if (entry.width !== png.dims.width || entry.height !== png.dims.height || entry.locale !== locale) fail("manifest entry mismatch in " + pathLabel + " for " + entry.filename);
  }
}
function collectMembers(root, expectedMatrices, context) {
  if (!existsSync(root) || !lstatSync(root).isDirectory() || lstatSync(root).isSymbolicLink()) fail("private root missing or unsafe");
  const dirs = readdirSync(root, { withFileTypes: true })
    .filter(entry => entry.isDirectory() && !entry.isSymbolicLink() && MATRIX_DIR.test(entry.name))
    .map(entry => entry.name).sort();
  if (dirs.length !== expectedMatrices) fail("matrix count " + dirs.length + " != expected " + expectedMatrices);
  const members = []; let total = 0;
  const seenFolded = new Set();
  for (const dir of dirs) {
    const dirPath = join(root, dir);
    const files = readdirSync(dirPath).sort();
    const expectedFiles = ["0.png", "1.png", "2.png", "3.png", "4.png", "5.png", "6.png", "manifest.json"].sort();
    if (files.join(",") !== expectedFiles.join(",")) fail("unexpected files in matrix " + dir);
    const match = dir.match(MATRIX_DIR);
    const byName = new Map();
    for (const file of files) {
      const fullPath = join(dirPath, file);
      const stat = lstatSync(fullPath);
      if (stat.isSymbolicLink() || !stat.isFile() || stat.nlink !== 1) fail("unsafe member file " + dir + "/" + file);
      const bytes = readFileSync(fullPath);
      const memberPath = dir + "/" + file;
      const folded = memberPath.toLowerCase();
      if (seenFolded.has(folded)) fail("duplicate or case-colliding member " + memberPath);
      seenFolded.add(folded);
      if (file.endsWith(".png")) {
        if (bytes.length > MAX_PNG) fail("PNG too large in " + memberPath);
        byName.set(file, { bytes, dims: pngDimensions(bytes, memberPath) });
      } else {
        byName.set(file, { bytes });
      }
      total += bytes.length;
      if (total > MAX_TOTAL) fail("decoded total exceeds bound");
      members.push({ p: memberPath, s: sha256(bytes), b: bytes.length, c: bytes.toString("base64") });
    }
    const manifest = parseManifest(byName.get("manifest.json").bytes, dir + "/manifest.json");
    requireManifestProvenance(manifest, context, dir + "/manifest.json");
    if (!dir.startsWith("native-" + manifest.state + "-" + match[2])) fail("manifest state mismatch in " + dir);
    requireManifestEntries(manifest, byName, match[2], dir + "/manifest.json");
  }
  return members;
}
function encryptMembers(innerPlaintext, publicKeyPem, contextIds) {
  const aesKey = randomBytes(32); const iv = randomBytes(12);
  const cipher = createCipheriv("aes-256-gcm", aesKey, iv);
  cipher.setAAD(aadFor(contextIds.packetId, contextIds.sha, contextIds.runId, contextIds.attempt, contextIds.pubkeyFp));
  const data = Buffer.concat([cipher.update(innerPlaintext), cipher.final()]);
  const wrapped = publicEncrypt({ key: publicKeyPem, padding: constants.RSA_PKCS1_OAEP_PADDING, oaepHash: "sha256" }, aesKey);
  return { wrapped, iv, tag: cipher.getAuthTag(), data };
}
function decryptMembers(outer, privateKeyPem) {
  const derivedFp = fingerprintOf(createPublicKey(createPrivateKey(privateKeyPem)));
  if (derivedFp !== outer.pubkey_fp) fail("public-key fingerprint mismatch");
  const wrapped = Buffer.from(outer.wrapped_b64, "base64");
  const iv = Buffer.from(outer.iv_b64, "base64");
  const tag = Buffer.from(outer.tag_b64, "base64");
  const data = Buffer.from(outer.data_b64, "base64");
  if (wrapped.length !== 384 || iv.length !== 12 || tag.length !== 16 || !data.length) fail("invalid ciphertext component lengths");
  let aesKey;
  try {
    aesKey = privateDecrypt({ key: privateKeyPem, padding: constants.RSA_PKCS1_OAEP_PADDING, oaepHash: "sha256" }, wrapped);
  } catch { fail("key unwrapping failed"); }
  const decipher = createDecipheriv("aes-256-gcm", aesKey, iv);
  decipher.setAAD(aadFor(outer.packet_id, outer.sha, outer.run_id, outer.attempt, outer.pubkey_fp));
  decipher.setAuthTag(tag);
  try {
    return Buffer.concat([decipher.update(data), decipher.final()]);
  } catch { fail("authenticated decryption failed"); }
}
function parseOuter(bytes) {
  if (bytes.length > MAX_PACKET) fail("packet too large");
  let outer;
  try { outer = JSON.parse(bytes.toString("utf8")); } catch { fail("invalid packet JSON"); }
  if (!outer || typeof outer !== "object" || Array.isArray(outer)) fail("invalid packet");
  const keys = Object.keys(outer).sort().join(",");
  if (keys !== "attempt,data_b64,data_sha256,format,iv_b64,packet_id,pubkey_fp,run_id,sha,tag_b64,wrapped_b64") fail("unexpected packet fields");
  if (outer.format !== OUTER_FORMAT || !/^[0-9a-f]{32}$/.test(outer.packet_id) || !/^[0-9a-f]{40}$/.test(outer.sha) ||
      !/^[0-9]+$/.test(outer.run_id) || !/^[0-9]+$/.test(outer.attempt) || !/^[0-9a-f]{64}$/.test(outer.pubkey_fp) ||
      !/^[0-9a-f]{64}$/.test(outer.data_sha256)) fail("invalid packet header");
  if (sha256(Buffer.from(outer.data_b64, "base64")) !== outer.data_sha256) fail("ciphertext digest mismatch");
  return outer;
}
function validateDecodedMembers(plaintext, outer, expectedMatrices) {
  let inner;
  try { inner = JSON.parse(plaintext.toString("utf8")); } catch { fail("invalid inner JSON"); }
  if (!inner || typeof inner !== "object" || Array.isArray(inner)) fail("invalid inner payload");
  if (Object.keys(inner).sort().join(",") !== "format,members,packet_id" || inner.format !== INNER_FORMAT || inner.packet_id !== outer.packet_id) fail("invalid inner header");
  if (!Array.isArray(inner.members) || !inner.members.length) fail("empty member list");
  const seen = new Set(); const foldedSeen = new Set(); const decoded = []; let total = 0;
  for (const member of inner.members) {
    if (!member || typeof member !== "object" || Array.isArray(member) || Object.keys(member).sort().join(",") !== "b,c,p,s" || !MEMBER_PATH.test(member.p)) fail("invalid member path");
    if (seen.has(member.p) || foldedSeen.has(member.p.toLowerCase())) fail("duplicate member");
    seen.add(member.p); foldedSeen.add(member.p.toLowerCase());
    const bytes = Buffer.from(member.c, "base64");
    if (bytes.length !== member.b || sha256(bytes) !== member.s) fail("member hash mismatch for " + member.p);
    let dims = null;
    if (member.p.endsWith(".png")) {
      if (bytes.length > MAX_PNG) fail("PNG too large");
      dims = pngDimensions(bytes, member.p);
    }
    total += bytes.length;
    if (total > MAX_TOTAL) fail("decoded total exceeds bound");
    decoded.push({ path: member.p, bytes, dims });
  }
  const matrices = new Set(decoded.map(m => m.path.split("/")[0]));
  const pngs = decoded.filter(m => m.path.endsWith(".png")).length;
  const manifestCount = decoded.filter(m => m.path.endsWith("manifest.json")).length;
  if (matrices.size !== expectedMatrices || pngs !== expectedMatrices * 7 || manifestCount !== expectedMatrices) fail("member counts inconsistent with expected matrices");
  const byPath = new Map(decoded.map(m => [m.path, m]));
  for (const matrix of matrices) {
    const manifestPath = matrix + "/manifest.json";
    const manifest = parseManifest(byPath.get(manifestPath).bytes, manifestPath);
    requireManifestProvenance(manifest, { sha: outer.sha, runId: outer.run_id, attempt: outer.attempt }, manifestPath);
    const match = matrix.match(MATRIX_DIR);
    if (!matrix.startsWith("native-" + manifest.state + "-" + match[2])) fail("manifest state mismatch in " + matrix);
    const pngByName = new Map();
    for (let i = 0; i < 7; i++) {
      const member = byPath.get(matrix + "/" + i + ".png");
      if (!member) fail("missing PNG in " + matrix);
      pngByName.set(i + ".png", { bytes: member.bytes, dims: member.dims });
    }
    requireManifestEntries(manifest, pngByName, match[2], manifestPath);
  }
  return { decoded, matrices: matrices.size, pngs, total };
}
function validateAndWriteMembers(plaintext, outer, outDir, expectedMatrices) {
  const { decoded, matrices, pngs, total } = validateDecodedMembers(plaintext, outer, expectedMatrices);
  if (existsSync(outDir)) {
    const stat = lstatSync(outDir);
    if (stat.isSymbolicLink() || !stat.isDirectory() || readdirSync(outDir).length) fail("output directory must be absent, real and empty");
  }
  const staging = outDir + ".staging-" + randomBytes(6).toString("hex");
  try {
    mkdirSync(staging, { mode: 0o700 });
    for (const member of decoded) {
      mkdirSync(join(staging, member.path.split("/")[0]), { recursive: true, mode: 0o700 });
      writeFileSync(join(staging, member.path), member.bytes, { mode: 0o600, flag: "wx" });
    }
    if (existsSync(outDir)) rmSync(outDir, { recursive: true });
    renameSync(staging, outDir);
  } catch (error) {
    rmSync(staging, { recursive: true, force: true });
    throw error;
  }
  return { matrices, pngs, total };
}
function argValue(argv, flag) {
  const index = argv.indexOf(flag);
  if (index < 0 || !argv[index + 1]) fail("missing " + flag);
  return argv[index + 1];
}
function packContext(argv) {
  const contextIds = {
    packetId: randomBytes(16).toString("hex"),
    sha: argValue(argv, "--sha"), runId: argValue(argv, "--run"), attempt: argValue(argv, "--attempt"),
  };
  if (!/^[0-9a-f]{40}$/.test(contextIds.sha) || !/^[0-9]+$/.test(contextIds.runId) || !/^[0-9]+$/.test(contextIds.attempt)) fail("invalid pack context");
  return contextIds;
}
function doPack(argv) {
  const publicKeyPem = readFileSync(argValue(argv, "--key"), "utf8");
  const pubkeyFp = fingerprintOf(publicKeyPem);
  if (argValue(argv, "--expect-fingerprint") !== pubkeyFp) fail("public-key fingerprint mismatch");
  const contextIds = { ...packContext(argv), pubkeyFp };
  const members = collectMembers(argValue(argv, "--root"), Number(argValue(argv, "--expect-matrices")), contextIds);
  const innerPlaintext = Buffer.from(JSON.stringify({ format: INNER_FORMAT, packet_id: contextIds.packetId, members }));
  const { wrapped, iv, tag, data } = encryptMembers(innerPlaintext, publicKeyPem, contextIds);
  const outer = {
    format: OUTER_FORMAT, packet_id: contextIds.packetId, sha: contextIds.sha,
    run_id: contextIds.runId, attempt: contextIds.attempt, pubkey_fp: pubkeyFp,
    wrapped_b64: wrapped.toString("base64"), iv_b64: iv.toString("base64"),
    tag_b64: tag.toString("base64"), data_b64: data.toString("base64"), data_sha256: sha256(data),
  };
  const packetBytes = Buffer.from(JSON.stringify(outer));
  if (packetBytes.length > MAX_PACKET) fail("packet too large");
  writeFileSync(argValue(argv, "--out"), packetBytes, { mode: 0o600 });
  console.log("NATIVE_EVIDENCE_PACKET " + JSON.stringify({ packet_id: contextIds.packetId, data_sha256: outer.data_sha256, members: members.length }));
}
function doUnpack(argv) {
  const outer = parseOuter(readFileSync(argValue(argv, "--packet")));
  if (argValue(argv, "--expect-fingerprint") !== outer.pubkey_fp) fail("public-key fingerprint mismatch");
  const privateKeyPem = readFileSync(argValue(argv, "--key"), "utf8");
  const summary = validateAndWriteMembers(decryptMembers(outer, privateKeyPem), outer, argValue(argv, "--out"), Number(argValue(argv, "--expect-matrices")));
  console.log("NATIVE_EVIDENCE_UNPACKED " + JSON.stringify({ packet_id: outer.packet_id, ...summary }));
}
function tinyPng(width, height) {
  const raw = Buffer.alloc((width * 4 + 1) * height);
  const chunk = (type, data) => {
    const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
    const body = Buffer.concat([Buffer.from(type), data]);
    const crc = Buffer.alloc(4); crc.writeUInt32BE(zlibCrc32(body) >>> 0);
    return Buffer.concat([len, body, crc]);
  };
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0); ihdr.writeUInt32BE(height, 4); ihdr[8] = 8; ihdr[9] = 6;
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", ihdr), chunk("IDAT", deflateSync(raw)), chunk("IEND", Buffer.alloc(0)),
  ]);
}
function writeMatrix(root, locale, sha, run) {
  const dirName = "native-r-test-" + locale; const dir = join(root, dirName);
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  const entries = [];
  for (let i = 0; i < 7; i++) {
    const png = tinyPng(3, 2);
    writeFileSync(join(dir, i + ".png"), png);
    entries.push({ filename: i + ".png", sha256: sha256(png), width: 3, height: 2, locale });
  }
  writeFileSync(join(dir, "manifest.json"), JSON.stringify({ sha, run, attempt: "1", state: "r-test", capture: "ci-viewport", manifest: entries }));
}
function expectThrow(label, run) {
  let threw = false;
  try { run(); } catch { threw = true; }
  if (!threw) fail("selftest negative case accepted: " + label);
}
function doSelftest() {
  const base = mkdtempSync(join(tmpdir(), "cp-native-transfer-"));
  try {
    const { publicKey, privateKey } = generateKeyPairSync("rsa", { modulusLength: 3072 });
    const pubPem = publicKey.export({ type: "spki", format: "pem" });
    const privPem = privateKey.export({ type: "pkcs8", format: "pem" });
    const fingerprint = fingerprintOf(pubPem);
    const sha = "a".repeat(40);
    const root = join(base, "private-root");
    writeMatrix(root, "en", sha, "123");
    writeMatrix(root, "ar", sha, "123");
    writeFileSync(join(base, "pub.pem"), pubPem);
    writeFileSync(join(base, "priv.pem"), privPem, { mode: 0o600 });
    const packetPath = join(base, "packet.json");
    const packArgs = ["--root", root, "--key", join(base, "pub.pem"), "--out", packetPath, "--sha", sha, "--run", "123", "--attempt", "1", "--expect-matrices", "2", "--expect-fingerprint", fingerprint];
    doPack(packArgs);
    const unpackArgs = ["--packet", packetPath, "--key", join(base, "priv.pem"), "--out", join(base, "unpacked"), "--expect-matrices", "2", "--expect-fingerprint", fingerprint];
    doUnpack(unpackArgs);
    if (readdirSync(join(base, "unpacked", "native-r-test-en")).length !== 8) fail("selftest roundtrip incomplete");
    const outer = parseOuter(readFileSync(packetPath));
    const tampered = { ...outer, data_b64: Buffer.from(outer.data_b64, "base64").map((b, i) => i === 0 ? b ^ 1 : b).toString("base64") };
    tampered.data_sha256 = sha256(Buffer.from(tampered.data_b64, "base64"));
    expectThrow("ciphertext tamper", () => validateAndWriteMembers(decryptMembers(tampered, privPem), tampered, join(base, "bad1"), 2));
    expectThrow("AAD context swap", () => decryptMembers({ ...outer, run_id: "124" }, privPem));
    expectThrow("fingerprint pin", () => doPack([...packArgs].map((v, i, a) => a[i - 1] === "--expect-fingerprint" ? "0".repeat(64) : v)));
    expectThrow("unpack count", () => doUnpack(unpackArgs.map((v, i, a) => a[i - 1] === "--expect-matrices" ? "3" : i === a.indexOf("--out") + 1 ? join(base, "bad2") : v)));
    const other = generateKeyPairSync("rsa", { modulusLength: 3072 });
    writeFileSync(join(base, "other-priv.pem"), other.privateKey.export({ type: "pkcs8", format: "pem" }), { mode: 0o600 });
    expectThrow("wrong key", () => doUnpack(["--packet", packetPath, "--key", join(base, "other-priv.pem"), "--out", join(base, "bad3"), "--expect-matrices", "2", "--expect-fingerprint", fingerprint]));
    const weak = generateKeyPairSync("rsa", { modulusLength: 2048 });
    writeFileSync(join(base, "weak-pub.pem"), weak.publicKey.export({ type: "spki", format: "pem" }));
    expectThrow("RSA-2048 key", () => fingerprintOf(readFileSync(join(base, "weak-pub.pem"), "utf8")));
    expectThrow("private PEM as public", () => fingerprintOf(privPem));
    const badRoot = join(base, "bad-root");
    writeMatrix(badRoot, "en", sha, "999");
    writeMatrix(badRoot, "ar", sha, "123");
    expectThrow("manifest provenance", () => collectMembers(badRoot, 2, { sha, runId: "123", attempt: "1" }));
    const evilContext = { packetId: randomBytes(16).toString("hex"), sha, runId: "123", attempt: "1", pubkeyFp: fingerprint };
    const evilInner = Buffer.from(JSON.stringify({ format: INNER_FORMAT, packet_id: evilContext.packetId, members: [{ p: "../evil.png", s: "0".repeat(64), b: 1, c: "AA==" }] }));
    const evil = encryptMembers(evilInner, pubPem, evilContext);
    const evilOuter = {
      format: OUTER_FORMAT, packet_id: evilContext.packetId, sha, run_id: "123", attempt: "1", pubkey_fp: fingerprint,
      wrapped_b64: evil.wrapped.toString("base64"), iv_b64: evil.iv.toString("base64"), tag_b64: evil.tag.toString("base64"),
      data_b64: evil.data.toString("base64"), data_sha256: sha256(evil.data),
    };
    const evilPath = join(base, "evil.json");
    writeFileSync(evilPath, JSON.stringify(evilOuter));
    expectThrow("traversal member", () => doUnpack(["--packet", evilPath, "--key", join(base, "priv.pem"), "--out", join(base, "bad4"), "--expect-matrices", "1", "--expect-fingerprint", fingerprint]));
    console.log("TRANSFER_SELFTEST_OK");
  } finally {
    rmSync(base, { recursive: true, force: true });
  }
}
const [command, ...rest] = process.argv.slice(2);
if (command === "pack") doPack(rest);
else if (command === "unpack") doUnpack(rest);
else if (command === "selftest") doSelftest();
else fail("usage: pack|unpack|selftest");
