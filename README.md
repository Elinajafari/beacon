# Beacon - a payment released only when the payee has published the contract's own challenge on the page it claims to control

A GenLayer Intelligent Contract for payments that depend on **who controls a
place on the web**. A buyer opens a deal naming the seller, a web *namespace* the
seller says is theirs (an address prefix such as
`https://raw.githubusercontent.com/alice/`) and a deadline, and pays the price in.
The contract **computes a challenge token itself**, from the deal number, the
seller's address and the namespace, and anyone can read it. The seller publishes
the token in a file anywhere under the namespace and calls `prove()` with that
file's address. The contract **fetches the file itself** and looks for its own
token in it. Found: the seller is paid at once. Not found: the attempt is
recorded and the seller may try again, a few times. After the deadline an unproven
deal returns to the buyer.

- **Contract:** [`packages/contracts/beacon.py`](packages/contracts/beacon.py)
- **Tests:** `pnpm test` (or `python -m pytest packages/contracts/tests -q`): nothing to install but `pytest`
- **Mutation pass:** `python packages/contracts/scripts/mutate.py`
- **Deployed:** see [It is live](#it-is-live-and-every-path-is-on-chain) below, and [`packages/contracts/deployments/studionet.json`](packages/contracts/deployments/studionet.json)
- **Verify a deployment:** `pnpm verify:contract` - reads the source back off chain, diffs it with this file and lints those bytes
- **License:** MIT

---

## It is live, and every path is on chain

<!-- measured:deployment:start -->
Run `pnpm deploy:contract`, `pnpm demo:contract`, then `python packages/contracts/scripts/measure.py --write`.
<!-- measured:deployment:end -->

## The problem

"I own that account" is the cheapest claim on the internet. A buyer paying a
stranger for something that depends on who controls a handle, a repository or a
domain has only the stranger's word, or a screenshot.

A challenge the seller can only answer by **writing to the place** is a proof:
only someone who can publish under that namespace can put a file there, and the
token is bound to this deal and this seller, so a proof made for one deal pays for
nothing else and cannot be replayed by someone else.

## How consensus is used

### Before any address is fetched

The contract refuses for free what no answer could change: a proof from anyone but
the seller, a proof after the deadline, a proof on a deal that was already settled,
an attempt sooner than 60 seconds after the last, a seller who has used all 5
attempts, and an address that is **not under the namespace** the deal named (no
`..`, no `.`, no query or fragment, no escaped slash that could be read as one).

### One search, no model

The block fetches the file with `gl.nondet.web.get`, independently on the leader
and on each validator, requires an HTTP 200, and looks for the token in the text.
**No model is asked: finding a string in a file is not a judgment.** An address
that is not 200, or cannot be fetched, is raised as `[FETCH_ERROR]`, which no
validator agrees with, so a broken fetch can never pay the seller and never uses
up an attempt.

### The validator, in two layers

1. **Structural, and free.** The answer is `yes` or `no`.
2. **Exact agreement**, after the validator has fetched the file and searched it itself.

## What the contract decides, not the validators

The token is computed by the contract and never supplied by anyone
(`beacon-` plus 32 hex characters of a SHA-256 over the deal number, the seller and
the namespace). The validators only report whether it is in the file. Who is paid,
how many attempts a seller has, and the refund are the contract's own arithmetic.

## The state machine and its clock

```
open --(the token is found)--> proven     (the price to the seller)
open --(deadline passes, settle())--> refunded   (the price back to the buyer)
```

## Who may write

| Method | Who | Why |
|---|---|---|
| `open(seller, title, namespace, window)` payable | anyone | the caller is the buyer; the price is theirs |
| `prove(id, url)` | only the named seller | the one who is paid |
| `settle(id)` | anyone | the refund goes to the recorded buyer whoever asks, only after the deadline; it fetches nothing |

## The API

```
open(seller: str, title: str, prefix: str, window: u256)   payable
prove(deal_id: u256, url: str)
settle(deal_id: u256)

count() -> u256
held_total() -> u256
status(deal_id) -> "open" | "proven" | "refunded"
challenge(deal_id) -> {token, namespace, seller}     what to publish, and where
deal(deal_id) -> {title, buyer, seller, namespace, token, price, status, attempts, proof_url, deadline, ...}
attempts_of(deal_id) -> every attempt, with whether the token was in the file
```

## Running the tests

```bash
pip install -r packages/contracts/requirements-dev.txt
python -m pytest packages/contracts/tests -q
python packages/contracts/scripts/mutate.py
```

<!-- measured:tests:start -->
Run `python packages/contracts/scripts/measure.py --write`.
<!-- measured:tests:end -->

### The tests have teeth

<!-- measured:mutations:start -->
Run `python packages/contracts/scripts/measure.py --write`.
<!-- measured:mutations:end -->

## Design rules applied

- **The challenge is the contract's, not the caller's.** No method takes a token.
- **The namespace check is the contract's own and is tested at every escape:** dot-segments, escaped dots and slashes, queries, fragments, a different case, a different scheme, a longer host.
- **The coarsest answer that carries the judgment.** One word crosses consensus.
- **Every write is bound to an address**, and a test fails when a write is added without being classified.
- **The deployed bytes are the repository's bytes:** `pnpm verify:contract`.

## Known limits

- It proves the seller can write under the namespace at the time of the proof, not that they always will. A file can be deleted afterwards.
- A namespace is only as exclusive as the host makes it: on a host where anyone can publish under any path, a proof proves little. The buyer chooses the namespace, and should choose one the seller alone controls.
- The demo's namespace is a folder of this repository, and the demo publishes the proof into it with the `gh` CLI.
