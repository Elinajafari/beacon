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
Deployed on studionet at [`0x189BB50Ce9BF22c8482007B207604d033EC18611`](https://explorer-studio.genlayer.com/address/0x189BB50Ce9BF22c8482007B207604d033EC18611) (deploy [`0x6ba670fc...`](https://explorer-studio.genlayer.com/tx/0x6ba670fcd228a8376d4601ceca4f302cb1ab64af27529a09767d27d28de07e7b)). Every value below was read back from the chain by `pnpm demo:contract` and written to [`deployments/studionet.json`](packages/contracts/deployments/studionet.json); none of it is typed by hand. The namespace is a folder of this repository, `https://raw.githubusercontent.com/Elinajafari/beacon/main/demo/proofs/`; the proof file and the decoy were published into it by the demo.

| Deal | Namespace | Challenge token the contract computed | Attempts | Status | Paid to |
|---|---|---|---|---|---|
| 0: Prove control of the proofs folder | `demo/proofs/` | `beacon-74f2e5bf8e43de58d6debc32b1774e78` | 2 | proven | seller |
| 1: A deal nobody proves | `demo/proofs/` | `beacon-2870034362a6cdc01095562b72be73bf` | 0 | refunded | buyer |

Every attempt, and whether the contract's own token was in the file it fetched:

| Deal | File | Token found |
|---|---|---|
| 0 | [`demo/proofs/deal-0-265fcf38-decoy.txt`](https://raw.githubusercontent.com/Elinajafari/beacon/main/demo/proofs/deal-0-265fcf38-decoy.txt) | **no** |
| 0 | [`demo/proofs/deal-0-265fcf38-proof.txt`](https://raw.githubusercontent.com/Elinajafari/beacon/main/demo/proofs/deal-0-265fcf38-proof.txt) | **yes** |

StudioNet charges a fee on every write, so a wallet's balance alone cannot show what it was paid. What each wallet received is read from the chain's own index: the transfers the contract sent it, against what the contract says it sent:

| Wallet | Received from the contract | The contract sent | Transfer |
|---|---|---|---|
| buyer | 0.05 GEN | 0.05 GEN | [`0x32a0c126...`](https://explorer-studio.genlayer.com/tx/0x32a0c126a9d2736115d7fd527101d5666a70225fd54d00ae46d08bc36f4a3edd) |
| seller | 0.05 GEN | 0.05 GEN | [`0x760c0712...`](https://explorer-studio.genlayer.com/tx/0x760c0712a099e4e6325c89951352ed27e99329ee98f32c6be7aad892bbfd1242) |

Held by the contract afterwards: 0 wei.

Every transaction, in order, refusals included, with the wallet that sent it:

| Step | From | Outcome | Transaction |
|---|---|---|---|
| deal 0 opened: the buyer pays 0.05 GEN for a proof of control | buyer | ok | [`0x8ff71357...`](https://explorer-studio.genlayer.com/tx/0x8ff713572a25788444ae6401db21f39739141ec9bf15171e72e8aba55a6e6660) |
| someone other than the seller submits the proof: refused | stranger | refused: only the named seller may prove | [`0xbe552271...`](https://explorer-studio.genlayer.com/tx/0xbe5522711c66c17b3ad452e678666f337d3edfdb910fa56dafd86084854c9bad) |
| an address outside the namespace: refused for free | seller | refused: the proof has to live under https://raw.githubusercontent.com/Elinajafari/beacon/main/demo/proofs/ | [`0x65d406aa...`](https://explorer-studio.genlayer.com/tx/0x65d406aa4589ff9b39e7135f209cd4d199d566cc368772b50fd3eaaf9f40b246) |
| deal 0: a file in the folder without the token: recorded, not paid | seller | ok | [`0x6541a9a1...`](https://explorer-studio.genlayer.com/tx/0x6541a9a105b3b7f780b4e1e826fb0bddb6c4ddc25264ea029fe300ff5a0ca83d) |
| deal 0: the file carries the contract's own token: the seller is paid | seller | ok | [`0x4efd642c...`](https://explorer-studio.genlayer.com/tx/0x4efd642ccd09826509929285924a28db7d8dae4611cb66f599916d70840c784e) |
| a proof on a deal that is already proven: refused | seller | refused: this deal is proven; only an open one takes a proof | [`0x5a661f4a...`](https://explorer-studio.genlayer.com/tx/0x5a661f4a7dd773f383c1a6ea898105c69461fe49a41fa81f7199dcf58050cd64) |
| deal 1 opened: nobody will publish the token | buyer | ok | [`0xbef92f99...`](https://explorer-studio.genlayer.com/tx/0xbef92f99496cbe96eb67b32192104c4dbfa538044a4b4e6a7ab56a7fe44790cc) |
| a settlement while deal 1 is still open: refused | stranger | refused: the deal is open until 2026-12-01T11:44:27Z | [`0x5e8e427f...`](https://explorer-studio.genlayer.com/tx/0x5e8e427f0ceccc8b48dbc96237028fe00b7280f4dd0b3027b75d02a01f4e1711) |
| deal 1 settled: nothing was proven, the price returns to the buyer | stranger | ok | [`0x866e9ba2...`](https://explorer-studio.genlayer.com/tx/0x866e9ba224e498a82416a1f5c8f5f7fd311bfcc9165e146a4d9ce39604b2908f) |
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
Measured: **104 passed**.
<!-- measured:tests:end -->

### The tests have teeth

<!-- measured:mutations:start -->
Measured: **73 mutations, 73 caught, 0 escaped.**

| Mutation | Caught by |
|---|---|
| a namespace may be a bare host | `test_anything_else_is_not` |
| a namespace need not end in a slash | `test_anything_else_is_not` |
| a namespace may carry a query or a fragment | `test_anything_else_is_not` |
| a namespace may hold a dot-segment | `test_anything_else_is_not` |
| an address need not start with the namespace | `test_anything_that_could_leave_the_namespace_is_not` |
| the namespace itself is a proof | `test_anything_that_could_leave_the_namespace_is_not` |
| a query or fragment may follow the namespace | `test_anything_that_could_leave_the_namespace_is_not` |
| an escaped dot may follow the namespace | `test_anything_that_could_leave_the_namespace_is_not` |
| an escaped slash may follow the namespace | `test_anything_that_could_leave_the_namespace_is_not` |
| a backslash may follow the namespace | `test_anything_that_could_leave_the_namespace_is_not` |
| a dot-segment may follow the namespace | `test_anything_that_could_leave_the_namespace_is_not` |
| the token ignores the deal number | `test_it_is_bound_to_the_deal_the_seller_and_the_namespace` |
| the token ignores the seller | `test_it_is_bound_to_the_deal_the_seller_and_the_namespace` |
| the token ignores the namespace | `test_it_is_bound_to_the_deal_the_seller_and_the_namespace` |
| the token depends on the case of the address | `test_the_case_of_a_hex_address_does_not_change_the_token` |
| the token is shorter than it says | `test_it_has_a_fixed_shape` |
| the token has no fixed prefix | `test_it_has_a_fixed_shape` |
| a token is looked for case-sensitively | `test_a_token_is_found_in_a_file_that_carries_it_in_any_case` |
| any file carries the token | `test_a_token_is_not_found_in_a_file_that_does_not` |
| no file carries the token | `test_a_token_is_found_in_a_file_that_carries_it_in_any_case` |
| only the start of a token is needed | `test_a_token_is_not_found_in_a_file_that_does_not` |
| anything is a sound answer | `test_the_structural_check` |
| yes is not a sound answer | `test_the_structural_check` |
| agreement ignores soundness | `test_agreement_is_exact_symmetric_and_over_sound_answers` |
| agreement is not exact | `test_agreement_is_exact_symmetric_and_over_sound_answers` |
| a fetch error is swallowed and read as no | `test_an_unreachable_address_is_an_error_and_never_an_attempt` |
| a status other than 200 is searched | `test_an_address_that_does_not_answer_200_is_an_error_and_never_an_attempt` |
| the address is never actually fetched | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| a file of any length is searched | `test_only_the_first_million_characters_of_a_file_are_searched` |
| the validator agrees with an error | `test_an_address_that_does_not_answer_200_is_an_error_and_never_an_attempt` |
| the validator skips the structural check | `test_a_leader_that_sends_an_unsound_answer_is_refused_before_any_fetch_by_the_validator` |
| the validator agrees with anything sound | `test_nodes_that_read_the_file_differently_do_not_agree` |
| the validator agrees when its own fetch fails | `test_a_validator_whose_own_fetch_fails_does_not_agree` |
| the agreed answer is not checked again | `test_the_contract_does_not_trust_a_consensus_value_it_cannot_read` |
| every attempt pays | `test_a_file_without_the_token_is_recorded_and_the_deal_stays_open` |
| a proof pays nobody | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| a proof pays the buyer | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| a proof is not marked proven | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| the proof address is not recorded | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| the settlement time is not recorded on a proof | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| attempts are not linked | `test_the_seller_may_try_again_once_the_file_is_there` |
| the attempt count is not raised | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| the attempt time is not recorded | `test_an_attempt_sooner_than_the_gap_is_refused_and_the_gap_itself_is_allowed` |
| the answer is not recorded | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| anyone may prove | `test_only_the_seller_may_prove` |
| a proof is taken on a deal that is not open | `test_a_settled_deal_takes_no_more_proofs` |
| proofs never close | `test_nothing_is_taken_after_the_deadline_and_the_last_moment_is_open` |
| a deal takes any number of attempts | `test_a_deal_takes_a_bounded_number_of_attempts` |
| attempts may come sooner than the gap | `test_an_attempt_sooner_than_the_gap_is_refused_and_the_gap_itself_is_allowed` |
| the gap is exclusive | `test_the_first_attempt_is_never_too_soon_and_the_gap_is_inclusive` |
| the first attempt is too soon | `test_the_first_attempt_is_never_too_soon_and_the_gap_is_inclusive` |
| the gap is ignored | `test_the_first_attempt_is_never_too_soon_and_the_gap_is_inclusive` |
| a proof may live anywhere | `test_an_address_outside_the_namespace_is_refused` |
| the proof address is not checked | `test_the_address_must_be_a_plain_address` |
| a deal settles while it can still be proven | `test_nothing_settles_while_the_deal_can_still_be_proven` |
| a proven or refunded deal settles again | `test_a_proven_deal_does_not_settle` |
| settle returns less than the price | `test_after_the_deadline_anyone_returns_the_price_to_the_buyer` |
| settle pays the seller | `test_after_the_deadline_anyone_returns_the_price_to_the_buyer` |
| settle is not recorded | `test_a_refunded_deal_takes_no_more_proofs` |
| a price of nothing is accepted | `test_everything_else_is_bounded` |
| the held counter is not raised | `test_a_deal_opens_with_its_terms_frozen_and_the_challenge_computed` |
| a payout beyond what is held is sent | `test_a_payout_beyond_what_is_held_is_refused` |
| the held counter is not lowered | `test_a_file_that_carries_the_token_pays_the_seller_at_once` |
| the seller need not look like an address | `test_the_seller_must_be_an_address_and_not_the_buyer` |
| the buyer may name itself as the seller | `test_the_seller_must_be_an_address_and_not_the_buyer` |
| the namespace is not checked | `test_everything_else_is_bounded` |
| the window is unbounded | `test_everything_else_is_bounded` |
| the window does not set the clock | `test_a_deal_opens_with_its_terms_frozen_and_the_challenge_computed` |
| the title is unbounded | `test_everything_else_is_bounded` |
| the token is computed for the wrong deal | `test_a_deal_opens_with_its_terms_frozen_and_the_challenge_computed` |
| an address with angle brackets is accepted | `test_a_fetchable_address` |
| a host without a dot is accepted | `test_a_fetchable_address` |
| control characters are stored | `test_clean_text_collapses_whitespace_and_control_characters` |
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
