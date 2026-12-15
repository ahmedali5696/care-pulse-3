import { createCipheriv, createDecipheriv, createHash, createPrivateKey, createPublicKey, generateKeyPairSync, publicEncrypt, privateDecrypt, randomBytes, constants } from "node:crypto";
import { existsSync, lstatSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { deflateSync, crc32 as zlibCrc32 } from "node:zlib";

// shortcut: Node OAEP has no label option, so domain/context binding uses AES-GCM AAD instead; upgrade only if a reviewed need appears.
const DOMAIN = "carepulse-u04-native-evidence-v1";
const OUTER_FORMAT = "cp-u04-native-evidence-packet-v1";
const INNER_FORMAT = "cp-u04-native-evidence-members-v1";
const MAX_PNG = 4 * 1024 * 1024;
const MAX_MANIFEST = 256 * 1024;
const MAX_TOTAL = 64 * 1024 * 1024;
const MAX_PACKET = 96 * 1024 * 1024;
const MATRIX_DIR = /^native-([a-z][a-z0-9-]*)-(en|ar)$/;
const MEMBER_PATH = /^native-[a-z][a-z0-9-]*-(en|ar)\/(manifest\.json|[0-6]\.png)$/;
const U04_MATRICES = [
  "native-u04-intake-ready-en", "native-u04-intake-ready-ar",
  "native-u04-intake-en", "native-u04-intake-ar",
  "native-u04-change-panel-en", "native-u04-change-panel-ar",
  "native-u04-replacement-ready-en", "native-u04-replacement-ready-ar",
  "native-u04-change-unknown-ar",
  "native-u04-urgent-quoted-en", "native-u04-urgent-quoted-ar",
  "native-u04-followup-move-ready-en", "native-u04-followup-move-ready-ar",
  "native-u04-followup-refresh-en", "native-u04-followup-refresh-ar",
  "native-u04-followup-reconfirmed-en", "native-u04-followup-reconfirmed-ar",
  "native-u04-cross-day-confirmed-en", "native-u04-cross-day-confirmed-ar",
];
const VIEWPORTS = [[1440,900], [1024,768], [390,844], [1366,768], [1310,633], [320,844], [1280,720]];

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
  if (manifest.sha !== context.sha || manifest.run !== context.runId || manifest.attempt !== context.attempt) {
    fail("manifest provenance mismatch in " + pathLabel);
  }
}
function requireMatrixAllowlist(actual, allowed) {
  if (actual.length !== allowed.length || new Set(actual).size !== allowed.length || actual.some(name => !allowed.includes(name))) {
    fail("U04 matrix allowlist mismatch");
  }
}
function validGeometry(geometry) {
  return Array.isArray(geometry) && geometry.every(entry => entry &&
    Object.keys(entry).sort().join(",") === "clipped,fragments,lineCount,offsetCount,surface" &&
    ["slot", "calendar", "other"].includes(entry.surface) && typeof entry.clipped === "boolean" &&
    [entry.lineCount, entry.offsetCount].every(count => Number.isSafeInteger(count) && count >= 0) &&
    Array.isArray(entry.fragments) && entry.fragments.every(rect => rect &&
      Object.keys(rect).sort().join(",") === "height,width,x,y" && Object.values(rect).every(Number.isFinite)));
}
function requireManifestEntries(manifest, pngByName, locale, pathLabel) {
  const filenames = manifest.manifest.map(entry => entry?.filename);
  const expected = ["0.png", "1.png", "2.png", "3.png", "4.png", "5.png", "6.png"];
  if (new Set(filenames).size !== 7 || expected.some(name => !filenames.includes(name))) fail("manifest entry coverage invalid in " + pathLabel);
  for (const entry of manifest.manifest) {
    if (Object.keys(entry).sort().join(",") !== "direction,filename,focusVisible,height,locale,overflow,safe,sha256,timedGeometry,width" ||
        typeof entry.focusVisible !== "boolean" || !validGeometry(entry.timedGeometry)) fail("unexpected viewport manifest fields in " + pathLabel);
    const png = pngByName.get(entry.filename);
    if (!png || entry.sha256 !== sha256(png.bytes)) fail("manifest hash mismatch in " + pathLabel + " for " + entry.filename);
    if (entry.width !== png.dims.width || entry.height !== png.dims.height || entry.locale !== locale) fail("manifest entry mismatch in " + pathLabel + " for " + entry.filename);
    const [width, height] = VIEWPORTS[Number(entry.filename[0])];
    if (entry.width !== width || entry.height !== height || entry.safe !== true || entry.overflow !== false || entry.direction !== (locale === "ar" ? "rtl" : "ltr")) fail("unsafe or unexpected viewport in " + pathLabel);
  }
}
function collectMembers(root, allowedMatrices, context) {
  if (!existsSync(root) || !lstatSync(root).isDirectory() || lstatSync(root).isSymbolicLink()) fail("private root missing or unsafe");
  const dirs = readdirSync(root, { withFileTypes: true })
    .filter(entry => entry.name.toLowerCase().startsWith("native-u04-"))
    .map(entry => entry.name).sort();
  requireMatrixAllowlist(dirs, allowedMatrices);
  const members = []; let total = 0;
  const seenFolded = new Set();
  for (const dir of dirs) {
    const dirPath = join(root, dir);
    if (lstatSync(dirPath).isSymbolicLink() || !lstatSync(dirPath).isDirectory()) fail("unsafe matrix directory");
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
    if (manifest.state !== match[1]) fail("manifest state mismatch in " + dir);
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
function validateDecodedMembers(plaintext, outer, allowedMatrices) {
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
  requireMatrixAllowlist([...matrices], allowedMatrices);
  const pngs = decoded.filter(m => m.path.endsWith(".png")).length;
  const manifestCount = decoded.filter(m => m.path.endsWith("manifest.json")).length;
  if (pngs !== allowedMatrices.length * 7 || manifestCount !== allowedMatrices.length) fail("member counts inconsistent with expected matrices");
  const byPath = new Map(decoded.map(m => [m.path, m]));
  for (const matrix of matrices) {
    const manifestPath = matrix + "/manifest.json";
    const manifest = parseManifest(byPath.get(manifestPath).bytes, manifestPath);
    requireManifestProvenance(manifest, { sha: outer.sha, runId: outer.run_id, attempt: outer.attempt }, manifestPath);
    const match = matrix.match(MATRIX_DIR);
    if (manifest.state !== match[1]) fail("manifest state mismatch in " + matrix);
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
function validateAndWriteMembers(plaintext, outer, outDir, allowedMatrices) {
  const { decoded, matrices, pngs, total } = validateDecodedMembers(plaintext, outer, allowedMatrices);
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
function expectedContext(argv) {
  const contextIds = {
    sha: argValue(argv, "--sha"), runId: argValue(argv, "--run"), attempt: argValue(argv, "--attempt"),
  };
  if (!/^[0-9a-f]{40}$/.test(contextIds.sha) || !/^[1-9][0-9]*$/.test(contextIds.runId) || contextIds.attempt !== "1") fail("invalid U04 transfer context");
  return contextIds;
}
function requireArguments(argv, sourceFlag) {
  const flags = argv.filter((_, index) => index % 2 === 0).sort();
  const expected = [sourceFlag, "--key", "--out", "--sha", "--run", "--attempt", "--expect-fingerprint"].sort();
  if (argv.length !== expected.length * 2 || flags.join(",") !== expected.join(",")) fail("unexpected transfer arguments");
}
function doPack(argv, allowedMatrices = U04_MATRICES) {
  requireArguments(argv, "--root");
  const publicKeyPem = readFileSync(argValue(argv, "--key"), "utf8");
  const pubkeyFp = fingerprintOf(publicKeyPem);
  if (argValue(argv, "--expect-fingerprint") !== pubkeyFp) fail("public-key fingerprint mismatch");
  const contextIds = { packetId: randomBytes(16).toString("hex"), ...expectedContext(argv), pubkeyFp };
  const members = collectMembers(argValue(argv, "--root"), allowedMatrices, contextIds);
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
  writeFileSync(argValue(argv, "--out"), packetBytes, { mode: 0o600, flag: "wx" });
  console.log("U04_NATIVE_EVIDENCE_PACKET " + JSON.stringify({ packet_id: contextIds.packetId, sha: outer.sha, run_id: outer.run_id, attempt: outer.attempt, pubkey_fp: pubkeyFp, data_sha256: outer.data_sha256, members: members.length }));
}
function doUnpack(argv, allowedMatrices = U04_MATRICES) {
  requireArguments(argv, "--packet");
  const outer = parseOuter(readFileSync(argValue(argv, "--packet")));
  const expected = expectedContext(argv);
  if (outer.sha !== expected.sha || outer.run_id !== expected.runId || outer.attempt !== expected.attempt) fail("unexpected packet provenance");
  if (argValue(argv, "--expect-fingerprint") !== outer.pubkey_fp) fail("public-key fingerprint mismatch");
  const privateKeyPem = readFileSync(argValue(argv, "--key"), "utf8");
  const summary = validateAndWriteMembers(decryptMembers(outer, privateKeyPem), outer, argValue(argv, "--out"), allowedMatrices);
  console.log("U04_NATIVE_EVIDENCE_UNPACKED " + JSON.stringify({ packet_id: outer.packet_id, ...summary }));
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
  const dirName = "native-u04-test-" + locale; const dir = join(root, dirName);
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  const entries = [];
  for (let i = 0; i < 7; i++) {
    const [width, height] = VIEWPORTS[i];
    const png = tinyPng(width, height);
    writeFileSync(join(dir, i + ".png"), png);
    entries.push({ filename: i + ".png", sha256: sha256(png), width, height, locale, direction: locale === "ar" ? "rtl" : "ltr", safe: true, overflow: false, focusVisible: true, timedGeometry: [] });
  }
  writeFileSync(join(dir, "manifest.json"), JSON.stringify({ sha, run, attempt: "1", state: "u04-test", capture: "ci-viewport", manifest: entries }));
}
function expectThrow(label, run) {
  let threw = false;
  try { run(); } catch { threw = true; }
  if (!threw) fail("selftest negative case accepted: " + label);
}
function rejectWithoutOutput(base, label, args, run) {
  const destination = join(base, "rejected-" + randomBytes(8).toString("hex"));
  const isolatedArgs = args.map((argument, index) => args[index - 1] === "--out" ? destination : argument);
  expectThrow(label, () => run(isolatedArgs));
  if (existsSync(destination)) fail("rejected transfer wrote output: " + label);
}
function doSelftest() {
  const base = mkdtempSync(join(tmpdir(), "cp-native-transfer-"));
  try {
    const { publicKey, privateKey } = generateKeyPairSync("rsa", { modulusLength: 3072 });
    const pubPem = publicKey.export({ type: "spki", format: "pem" });
    const privPem = privateKey.export({ type: "pkcs8", format: "pem" });
    const fingerprint = fingerprintOf(pubPem);
    const sha = "a".repeat(40);
    const allowed = ["native-u04-test-en", "native-u04-test-ar"];
    const root = join(base, "private-root");
    writeMatrix(root, "en", sha, "123");
    writeMatrix(root, "ar", sha, "123");
    mkdirSync(join(root, "native-r-test-en"));
    writeFileSync(join(root, "native-r-test-en", "excluded.txt"), "unrelated synthetic evidence");
    writeFileSync(join(base, "pub.pem"), pubPem);
    writeFileSync(join(base, "priv.pem"), privPem, { mode: 0o600 });
    const packetPath = join(base, "packet.json");
    const contextArgs = ["--sha", sha, "--run", "123", "--attempt", "1", "--expect-fingerprint", fingerprint];
    const packArgs = ["--root", root, "--key", join(base, "pub.pem"), "--out", packetPath, ...contextArgs];
    doPack(packArgs, allowed);
    const unpackArgs = ["--packet", packetPath, "--key", join(base, "priv.pem"), "--out", join(base, "unpacked"), ...contextArgs];
    doUnpack(unpackArgs, allowed);
    if (readdirSync(join(base, "unpacked", "native-u04-test-en")).length !== 8 || readdirSync(join(base, "unpacked")).length !== 2) fail("selftest roundtrip incomplete or unrelated evidence included");
    const outer = parseOuter(readFileSync(packetPath));
    const tampered = { ...outer, data_b64: Buffer.from(outer.data_b64, "base64").map((b, i) => i === 0 ? b ^ 1 : b).toString("base64") };
    tampered.data_sha256 = sha256(Buffer.from(tampered.data_b64, "base64"));
    expectThrow("ciphertext tamper", () => validateAndWriteMembers(decryptMembers(tampered, privPem), tampered, join(base, "bad1"), allowed));
    expectThrow("AAD context swap", () => decryptMembers({ ...outer, run_id: "124" }, privPem));
    rejectWithoutOutput(base, "fingerprint pin", packArgs.map((v, i, a) => a[i - 1] === "--expect-fingerprint" ? "0".repeat(64) : v), args => doPack(args, allowed));
    const wrongAllowlist = [allowed[0], "native-u04-other-ar"];
    rejectWithoutOutput(base, "pack same-count substitution", packArgs, args => doPack(args, wrongAllowlist));
    rejectWithoutOutput(base, "unpack same-count substitution", unpackArgs, args => doUnpack(args, wrongAllowlist));
    for (const [flag, replacement] of [["--sha", "b".repeat(40)], ["--run", "124"], ["--attempt", "2"]]) {
      const badArgs = unpackArgs.map((v, i, a) => a[i - 1] === flag ? replacement : v);
      rejectWithoutOutput(base, "external provenance " + flag, badArgs, args => doUnpack(args, allowed));
    }
    mkdirSync(join(root, "native-u04-unexpected-en"));
    expectThrow("unexpected U04 matrix", () => collectMembers(root, allowed, { sha, runId: "123", attempt: "1" }));
    rmSync(join(root, "native-u04-unexpected-en"), { recursive: true });
    expectThrow("missing matrix", () => requireMatrixAllowlist([allowed[0]], allowed));
    expectThrow("case-colliding matrix", () => requireMatrixAllowlist([allowed[0], allowed[0].toUpperCase()], allowed));
    const testManifestPath = join(root, allowed[0], "manifest.json");
    const originalManifest = readFileSync(testManifestPath, "utf8");
    for (const [label, corrupt] of [
      ["unsafe capture", manifest => { manifest.manifest[0].safe = false; }],
      ["wrong state", manifest => { manifest.state = "u04-other"; }],
      ["wrong dimensions", manifest => { manifest.manifest[0].width = 1; }],
      ["unexpected manifest text", manifest => { manifest.manifest[0].text = "unapproved metadata"; }],
    ]) {
      const testManifest = JSON.parse(originalManifest);
      corrupt(testManifest);
      writeFileSync(testManifestPath, JSON.stringify(testManifest));
      expectThrow(label, () => collectMembers(root, allowed, { sha, runId: "123", attempt: "1" }));
    }
    const other = generateKeyPairSync("rsa", { modulusLength: 3072 });
    writeFileSync(join(base, "other-priv.pem"), other.privateKey.export({ type: "pkcs8", format: "pem" }), { mode: 0o600 });
    expectThrow("wrong key", () => doUnpack(["--packet", packetPath, "--key", join(base, "other-priv.pem"), "--out", join(base, "bad3"), ...contextArgs], allowed));
    const weak = generateKeyPairSync("rsa", { modulusLength: 2048 });
    writeFileSync(join(base, "weak-pub.pem"), weak.publicKey.export({ type: "spki", format: "pem" }));
    expectThrow("RSA-2048 key", () => fingerprintOf(readFileSync(join(base, "weak-pub.pem"), "utf8")));
    expectThrow("private PEM as public", () => fingerprintOf(privPem));
    const badRoot = join(base, "bad-root");
    writeMatrix(badRoot, "en", sha, "999");
    writeMatrix(badRoot, "ar", sha, "123");
    expectThrow("manifest provenance", () => collectMembers(badRoot, allowed, { sha, runId: "123", attempt: "1" }));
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
    expectThrow("traversal member", () => doUnpack(["--packet", evilPath, "--key", join(base, "priv.pem"), "--out", join(base, "bad4"), ...contextArgs], allowed));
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
