// Put the demo on the explorer: a proof of control that pays, a failed attempt, an
// address outside the namespace, and a deal nobody proves.
//
//   pnpm demo:contract        (after pnpm deploy:contract)
//
// The seller "controls" the namespace
//   https://raw.githubusercontent.com/Elinajafari/beacon/main/demo/proofs/
// because it is a folder of this repository. The contract computes a challenge
// token for the deal; the demo reads it from the chain and publishes it as a file
// in that folder with the gh CLI, which has to be logged in with write access to
// the repository (set GH_CONFIG_DIR to use another login). A second file, without
// the token, is published too, so a failed attempt can be shown.
//
// StudioNet charges a fee on every write, so a wallet's balance cannot show what
// it was paid. What each wallet received is read from the chain's own index.

import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { RECORD_FILE, accountFrom, clientFor, fundAccount, loadEnv, network, readRetry, recorder, sleep, sourceSha256 } from "./lib.mjs";

loadEnv();
const net = network();
const record = JSON.parse(readFileSync(RECORD_FILE, "utf8"));
if (record.source_sha256 !== sourceSha256()) throw new Error("beacon.py changed since it was deployed; run pnpm deploy:contract first");
const address = record.contract;
const GEN = 10n ** 18n;
const REPO = "Elinajafari/beacon";
const NAMESPACE = `https://raw.githubusercontent.com/${REPO}/main/demo/proofs/`;
const OUTSIDE = `https://raw.githubusercontent.com/Elinajafari/pulse/main/demo/healthy.txt`;
const PRICE = GEN / 20n; // 0.05 GEN

const ROLES = ["buyer", "seller", "stranger"];
const who = Object.fromEntries(ROLES.map((k) => [k, accountFrom(`${k.toUpperCase()}_PRIVATE_KEY`, net)]));
const as = Object.fromEntries(ROLES.map((k) => [k, clientFor(net, who[k])]));
const ro = clientFor(net, null);
const read = (fn, args = []) => readRetry(() => ro.readContract({ address, functionName: fn, args }));
const plain = (v) => JSON.parse(JSON.stringify(v, (_, x) => (typeof x === "bigint" ? Number(x) : x instanceof Map ? Object.fromEntries(x) : x)));
const rec = recorder();

/** Publish a file in the repository with the gh CLI, then wait until the raw address serves it. */
async function publish(name, text) {
  const body = Buffer.from(text, "utf8").toString("base64");
  execFileSync("gh", ["api", "-X", "PUT", `repos/${REPO}/contents/demo/proofs/${name}`, "-f", `message=demo proof ${name}`, "-f", `content=${body}`],
    { stdio: ["ignore", "pipe", "pipe"] });
  const url = NAMESPACE + name;
  for (let i = 0; i < 60; i++) {
    const res = await fetch(url).catch(() => null);
    if (res && res.status === 200) return url;
    await sleep(5_000);
  }
  throw new Error(`${url} was not served after 5 minutes`);
}

async function waitUntilMs(target, label) {
  const left = target - Date.now();
  if (left > 0) { console.log(`  waiting ${Math.ceil(left / 1000)}s for ${label}`); await sleep(left); }
}

/** The finalized transfers the contract sent `to`, from the chain's own index. */
async function incoming(to) {
  const rows = await readRetry(() => ro.request({ method: "sim_getTransactionsForAddress", params: [to] }));
  return rows.filter((r) => String(r.from_address ?? "").toLowerCase() === address.toLowerCase()
    && String(r.to_address ?? "").toLowerCase() === to.toLowerCase() && String(r.status) === "FINALIZED")
    .sort((a, b) => String(a.created_at).localeCompare(String(b.created_at)));
}

console.log(`\ncontract ${address}`);
if (Number(await read("count")) !== 0) throw new Error("the demo expects a fresh contract");
if (net.name === "studionet") for (const k of ROLES) await fundAccount(net, ro, who[k].address, 2n * GEN);

const w = (k, fn, args, opts) => rec.write(as[k], who[k], address, fn, args, opts);
const seller = who.seller.address;

await w("buyer", "open", [seller, "Prove control of the proofs folder", NAMESPACE, 900n], { step: "deal 0 opened: the buyer pays 0.05 GEN for a proof of control", value: PRICE });
const { token } = plain(await read("challenge", [0n]));
console.log(`  challenge ${token}`);
const stamp = seller.slice(2, 10).toLowerCase();
const decoy = await publish(`deal-0-${stamp}-decoy.txt`, "A file in the folder that says nothing about the deal.\n");
const proof = await publish(`deal-0-${stamp}-proof.txt`, `This file proves control of this folder.\n${token}\n`);

await w("stranger", "prove", [0n, proof], { step: "someone other than the seller submits the proof: refused", expect: "refused" });
await w("seller", "prove", [0n, OUTSIDE], { step: "an address outside the namespace: refused for free", expect: "refused" });
await w("seller", "prove", [0n, decoy], { step: "deal 0: a file in the folder without the token: recorded, not paid" });
await waitUntilMs(Date.now() + 70_000, "the gap between attempts");
await w("seller", "prove", [0n, proof], { step: "deal 0: the file carries the contract's own token: the seller is paid" });
await w("seller", "prove", [0n, proof], { step: "a proof on a deal that is already proven: refused", expect: "refused" });

await w("buyer", "open", [seller, "A deal nobody proves", NAMESPACE, 240n], { step: "deal 1 opened: nobody will publish the token", value: PRICE });
await w("stranger", "settle", [1n], { step: "a settlement while deal 1 is still open: refused", expect: "refused" });
await waitUntilMs(Date.parse((await read("deal", [1n])).deadline) + 15_000, "deal 1's deadline");
await w("stranger", "settle", [1n], { step: "deal 1 settled: nothing was proven, the price returns to the buyer" });

const n = Number(await read("count"));
const deals = [], attempts = [];
for (let k = 0; k < n; k++) { deals.push(plain(await read("deal", [BigInt(k)]))); attempts.push(plain(await read("attempts_of", [BigInt(k)]))); }
const owed = { buyer: 0n, seller: 0n };
for (const d of deals) { if (d.paid_to === "seller") owed.seller += BigInt(d.price); else if (d.paid_to === "buyer") owed.buyer += BigInt(d.price); }

const payouts = {}, received = {};
for (const k of ["buyer", "seller"]) {
  let rows = [];
  for (let i = 0; i < 40; i++) {
    rows = await incoming(who[k].address);
    if (rows.reduce((s, r) => s + BigInt(r.value), 0n) >= owed[k]) break;
    await sleep(8_000);
  }
  payouts[k] = rows.map((r) => ({ tx: r.hash, value: String(BigInt(r.value)), created_at: String(r.created_at) }));
  received[k] = String(rows.reduce((s, r) => s + BigInt(r.value), 0n));
}

record.steps.push(...rec.steps);
record.demo = {
  namespace: NAMESPACE, files: { proof, decoy, outside: OUTSIDE },
  price_wei: String(PRICE), deals, attempts,
  owed: Object.fromEntries(Object.entries(owed).map(([k, v]) => [k, String(v)])),
  received, payouts,
  held_after: String(await read("held_total")),
  accounts: Object.fromEntries(ROLES.map((k) => [k, who[k].address])),
};
writeFileSync(RECORD_FILE, JSON.stringify(record, null, 2) + "\n");
console.log(`\nbuyer received ${received.buyer} (owed ${owed.buyer}); seller received ${received.seller} (owed ${owed.seller}); record written to ${RECORD_FILE}\n`);