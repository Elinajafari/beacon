"""
Beacon, tested: the pure rules, then the real contract file executed.

    pytest tests -q

The contract is loaded from beacon.py itself, so what is tested is what is
deployed. glsim gives the leader and each validator their own web answers,
rolls storage and transfers back when a call raises, and refuses what GenVM
refuses. There is no model anywhere in this contract, and a test says so.
"""

import ast
import itertools
import pathlib
import random
import re

import pytest

import glsim as S

CONTRACT_PATH = str(pathlib.Path(__file__).absolute().parent.parent / "beacon.py")
M = S.load_contract(CONTRACT_PATH)

BUYER = "0x" + "11" * 20
SELLER = "0x" + "22" * 20
STRANGER = "0x" + "99" * 20

PREFIX = "https://raw.githubusercontent.com/alice/site/main/proofs/"
GOOD_URL = PREFIX + "deal-0.txt"
OTHER_URL = PREFIX + "deal-0-again.txt"
TITLE = "Handle verification"

PRICE = 300
W = 3600
T0 = 1_790_000_000


def at(offset):
    S.set_time(M.iso(T0 + offset))


def file(body, status=200):
    return {"status": status, "body": body if isinstance(body, bytes) else body.encode()}


class Base:
    def setup_method(self):
        S.reset_transfers()
        S.set_mocks()
        at(0)

    def deploy(self, price=PRICE, window=W, value=None, seller=SELLER, title=TITLE, prefix=PREFIX):
        c = S.deploy(CONTRACT_PATH)
        S.set_sender(BUYER)
        S.call(c, "open", seller, title, prefix, window, value=price if value is None else value)
        return c

    def token(self, c, did=0):
        return c.challenge(did)["token"]

    def prove(self, c, url=GOOD_URL, body=None, who=SELLER, did=0, pages=None, v_pages=None):
        if pages is None:
            body = ("My site. " + self.token(c, did) + " end") if body is None else body
            pages = {url: file(body)}
        S.set_mocks(leader_pages=pages, validator_pages=v_pages if v_pages is not None else pages)
        S.set_sender(who)
        try:
            return S.call(c, "prove", did, url)
        finally:
            S.set_sender(BUYER)

    def settle(self, c, who=STRANGER, did=0):
        S.set_sender(who)
        try:
            return S.call(c, "settle", did)
        finally:
            S.set_sender(BUYER)


# ---------------------------------------------------------------------------
# the pure rules
# ---------------------------------------------------------------------------

class TestText:
    def test_clean_text_collapses_whitespace_and_control_characters(self):
        assert M.clean_text("  the\tdeal\n now ") == "the deal now"
        assert M.clean_text("bell\x07x") == "bell x"

    def test_a_well_formed_address_passes(self):
        assert M.looks_like_address("0x" + "ab" * 20) and M.looks_like_address("0X" + "AB" * 20)
        for bad in ("", "0x1234", "ab" * 20, "0x" + "zz" * 20, "0x" + "a" * 39):
            assert not M.looks_like_address(bad)

    def test_a_fetchable_address(self):
        for ok in (GOOD_URL, "http://a.example.org", "https://x.example.com/p?q=1,2#f"):
            assert M.is_http_url(ok), ok
        for bad in ("", "ftp://a.example.org/x", "a.example.org", "https://", "https://localhost/x",
                    "https://a.example.org/<x>", "https://a.example.org/x y", "https://.example.org",
                    'https://a.example.org/"x', "javascript:alert(1)"):
            assert not M.is_http_url(bad), bad

    def test_seconds_and_iso_round_trip(self):
        assert M.iso(M.seconds("2026-10-10T10:00:00Z")) == "2026-10-10T10:00:00Z"
        assert M.seconds("2026-10-10T12:00:00+02:00") == M.seconds("2026-10-10T10:00:00Z")


class TestNamespaces:
    @pytest.mark.parametrize("prefix", [PREFIX, "https://github.com/alice/", "https://example.org/~bob/files/",
                                        "http://example.org/a/"])
    def test_a_namespace_is_a_place_below_a_host(self, prefix):
        assert M.valid_prefix(prefix)

    @pytest.mark.parametrize("prefix", ["", "https://github.com/alice", "https://github.com/", "https://github.com",
                                        "https://github.com//", "https://github.com/a/?x=1", "https://github.com/a/#x",
                                        "https://github.com/a/../", "https://github.com/./a/", "ftp://github.com/a/",
                                        "https://github.com/a b/", "https://github.com/<a>/", "https://example.org/a?b=1/", "https://example.org/a#b/"])
    def test_anything_else_is_not(self, prefix):
        assert not M.valid_prefix(prefix)

    def test_an_address_below_the_namespace_is_under_it(self):
        assert M.under_prefix(PREFIX + "deal-0.txt", PREFIX) and M.under_prefix(PREFIX + "a/b/c.txt", PREFIX)

    @pytest.mark.parametrize("url", [
        PREFIX, PREFIX[:-1], PREFIX + "../secret.txt", PREFIX + "a/../../b.txt", PREFIX + "./x.txt", PREFIX + "a/./b",
        PREFIX + "x.txt?y=1", PREFIX + "x.txt#frag", PREFIX + "%2e%2e/x.txt", PREFIX + "%2E%2E/x.txt",
        PREFIX + "a%2Fb", PREFIX + "a\\b", "https://raw.githubusercontent.com/alice/site/main/proofs-evil/x.txt",
        "https://raw.githubusercontent.com/Alice/site/main/proofs/x.txt", "https://evil.example.com/alice/site/main/proofs/x.txt",
        "http://raw.githubusercontent.com/alice/site/main/proofs/x.txt",
    ])
    def test_anything_that_could_leave_the_namespace_is_not(self, url):
        assert not M.under_prefix(url, PREFIX)


class TestTheChallenge:
    def test_it_has_a_fixed_shape(self):
        t = M.challenge_token(0, SELLER, PREFIX)
        assert t.startswith("beacon-") and len(t) == len("beacon-") + 32
        assert all(ch in "0123456789abcdef" for ch in t[len("beacon-"):])

    def test_the_case_of_a_hex_address_does_not_change_the_token(self):
        assert M.challenge_token(3, "0x" + "ab" * 20, PREFIX) == M.challenge_token(3, "0x" + "AB" * 20, PREFIX)

    def test_it_is_deterministic_and_ignores_the_case_of_the_address(self):
        assert M.challenge_token(3, SELLER, PREFIX) == M.challenge_token(3, SELLER, PREFIX)
        assert M.challenge_token(3, SELLER.upper().replace("0X", "0x"), PREFIX) == M.challenge_token(3, SELLER, PREFIX)

    def test_it_is_bound_to_the_deal_the_seller_and_the_namespace(self):
        base = M.challenge_token(0, SELLER, PREFIX)
        assert M.challenge_token(1, SELLER, PREFIX) != base
        assert M.challenge_token(0, "0x" + "23" * 20, PREFIX) != base
        assert M.challenge_token(0, SELLER, PREFIX + "x/") != base

    def test_a_token_is_found_in_a_file_that_carries_it_in_any_case(self):
        t = M.challenge_token(0, SELLER, PREFIX)
        assert M.token_in("hello " + t + " bye", t) and M.token_in(t.upper(), t) and M.token_in(t, t)

    def test_a_token_is_not_found_in_a_file_that_does_not(self):
        t = M.challenge_token(0, SELLER, PREFIX)
        assert not M.token_in("", t) and not M.token_in("beacon-", t) and not M.token_in(t[:-1], t)
        assert not M.token_in(M.challenge_token(1, SELLER, PREFIX), t)


class TestTheAnswer:
    def test_the_structural_check(self):
        assert M.found_sound("yes") and M.found_sound("no")
        for bad in ("", "Yes", "true", "1", None):
            assert not M.found_sound(bad)

    def test_agreement_is_exact_symmetric_and_over_sound_answers(self):
        for a, b in itertools.product(["yes", "no", "", "x"], repeat=2):
            assert M.beacon_agrees(a, b) == M.beacon_agrees(b, a)
            assert M.beacon_agrees(a, b) == (a == b and M.found_sound(a))

    def test_the_first_attempt_is_never_too_soon_and_the_gap_is_inclusive(self):
        assert not M.too_soon(100, 0, 0) and not M.too_soon(30, 0, 0)
        assert M.too_soon(159, 100, 1) and not M.too_soon(160, 100, 1) and not M.too_soon(900, 100, 1)


# ---------------------------------------------------------------------------
# the contract
# ---------------------------------------------------------------------------

class TestOpen(Base):

    def test_a_deal_opens_with_its_terms_frozen_and_the_challenge_computed(self):
        c = self.deploy()
        d = c.deal(0)
        assert (d["buyer"], d["seller"], d["price"], d["status"], d["namespace"]) == (BUYER, SELLER, str(PRICE), "open", PREFIX)
        assert d["token"] == M.challenge_token(0, SELLER, PREFIX) and d["deadline"] == M.iso(T0 + W)
        assert c.challenge(0) == {"token": d["token"], "namespace": PREFIX, "seller": SELLER}
        assert c.held_total() == PRICE and c.status(0) == "open" and c.count() == 1

    def test_every_deal_has_a_challenge_of_its_own(self):
        c = self.deploy()
        S.set_sender(BUYER)
        S.call(c, "open", SELLER, TITLE, PREFIX, W, value=PRICE)
        S.call(c, "open", "0x" + "23" * 20, TITLE, PREFIX, W, value=PRICE)
        assert len({c.challenge(i)["token"] for i in range(3)}) == 3

    def test_the_seller_must_be_an_address_and_not_the_buyer(self):
        with pytest.raises(S.UserError, match="the seller is not an address"):
            self.deploy(seller="not-an-address")
        with pytest.raises(S.UserError, match="cannot name itself as the seller"):
            self.deploy(seller=BUYER)

    def test_everything_else_is_bounded(self):
        with pytest.raises(S.UserError, match="a title is 2 to 120"):
            self.deploy(title="x")
        for bad in ("https://github.com/alice", "https://github.com/", "not a url", "https://a.example.org/x/?y=1"):
            with pytest.raises(S.UserError, match="the namespace is a plain address"):
                self.deploy(prefix=bad)
        for window in (119, 365 * 86400 + 1):
            with pytest.raises(S.UserError, match="the window is 120 to"):
                self.deploy(window=window)
        with pytest.raises(S.UserError, match="the price is 1 to"):
            self.deploy(price=0, value=0)

    def test_a_read_with_a_bad_id_is_a_user_error(self):
        c = self.deploy()
        for bad in (-1, 1):
            with pytest.raises(S.UserError, match="no such deal"):
                c.deal(bad)
        with pytest.raises(S.UserError, match="no such deal"):
            c.challenge(7)


class TestProve(Base):

    def test_a_file_that_carries_the_token_pays_the_seller_at_once(self):
        c = self.deploy()
        at(30)
        self.prove(c)
        d = c.deal(0)
        assert (d["status"], d["paid_to"], d["proof_url"], d["settled_at"]) == ("proven", "seller", GOOD_URL, M.iso(T0 + 30))
        assert S.transfers() == [(SELLER, PRICE)] and c.held_total() == 0
        assert c.attempts_of(0)["attempts"][0]["found"] == "yes"

    def test_a_file_without_the_token_is_recorded_and_the_deal_stays_open(self):
        c = self.deploy()
        self.prove(c, body="a page about me, and no proof")
        row = c.attempts_of(0)["attempts"][0]
        assert (row["found"], row["url"]) == ("no", GOOD_URL)
        assert c.status(0) == "open" and S.transfers() == [] and c.held_total() == PRICE and c.deal(0)["attempts"] == 1

    def test_a_token_made_for_another_deal_proves_nothing(self):
        c = self.deploy()
        S.set_sender(BUYER)
        S.call(c, "open", SELLER, TITLE, PREFIX, W, value=PRICE)
        self.prove(c, body="proof: " + c.challenge(1)["token"], did=0)
        assert c.attempts_of(0)["attempts"][0]["found"] == "no" and c.status(0) == "open"

    def test_a_token_made_for_another_seller_proves_nothing(self):
        c = self.deploy()
        self.prove(c, body=M.challenge_token(0, "0x" + "23" * 20, PREFIX))
        assert c.attempts_of(0)["attempts"][0]["found"] == "no"

    def test_the_seller_may_try_again_once_the_file_is_there(self):
        c = self.deploy()
        at(0)
        self.prove(c, body="not yet", url=GOOD_URL)
        at(M.MIN_GAP)
        self.prove(c, url=OTHER_URL)
        assert c.status(0) == "paid" if False else c.status(0) == "proven"
        assert [r["found"] for r in c.attempts_of(0)["attempts"]] == ["no", "yes"] and S.transfers() == [(SELLER, PRICE)]

    def test_no_model_is_asked_and_only_the_named_address_is_fetched(self):
        c = self.deploy()
        self.prove(c)
        assert S.RT.leader_env.web_calls == [GOOD_URL] and S.RT.validator_env.web_calls == [GOOD_URL]
        assert S.RT.leader_env.prompt_calls == [] and S.RT.validator_env.prompt_calls == []

    @pytest.mark.parametrize("status", [404, 500, 301, 204])
    def test_an_address_that_does_not_answer_200_is_an_error_and_never_an_attempt(self, status):
        c = self.deploy()
        S.set_mocks(leader_pages={GOOD_URL: file(self.token(c), status=status)})
        S.set_sender(SELLER)
        with pytest.raises(S.UserError, match="did not agree"):
            S.call(c, "prove", 0, GOOD_URL)
        assert c.deal(0)["attempts"] == 0 and S.transfers() == []

    def test_an_unreachable_address_is_an_error_and_never_an_attempt(self):
        c = self.deploy()
        S.set_mocks(leader_pages={GOOD_URL: RuntimeError("connection reset")})
        S.set_sender(SELLER)
        with pytest.raises(S.UserError, match="did not agree"):
            S.call(c, "prove", 0, GOOD_URL)
        assert c.deal(0)["attempts"] == 0

    def test_a_failed_fetch_does_not_use_up_the_gap_or_an_attempt(self):
        c = self.deploy()
        S.set_mocks(leader_pages={})
        S.set_sender(SELLER)
        for _ in range(M.MAX_ATTEMPTS + 1):
            with pytest.raises(S.UserError):
                S.call(c, "prove", 0, GOOD_URL)
        at(1)
        self.prove(c)
        assert c.status(0) == "proven"

    def test_only_the_first_million_characters_of_a_file_are_searched(self):
        c = self.deploy()
        self.prove(c, body="x" * M.MAX_BODY + self.token(c))
        assert c.attempts_of(0)["attempts"][0]["found"] == "no"
        at(M.MIN_GAP)
        self.prove(c, body="x" * (M.MAX_BODY - 100) + self.token(c))
        assert c.status(0) == "proven"

    def test_a_body_is_read_as_text_whether_it_arrives_as_bytes_or_str(self):
        c = self.deploy()
        S.set_mocks(leader_pages={GOOD_URL: {"status": 200, "body": "plain text " + self.token(c)}})
        S.set_sender(SELLER)
        S.call(c, "prove", 0, GOOD_URL)
        assert c.status(0) == "proven"

    def test_fetch_wraps_a_non_user_error_as_fetch_error(self):
        S.set_mocks(leader_pages={GOOD_URL: RuntimeError("connection reset")})
        S.RT.active = S.RT.leader_env
        try:
            with pytest.raises(S.UserError, match=r"\[FETCH_ERROR\] the address could not be fetched"):
                M.look_for(GOOD_URL, "beacon-x")
        finally:
            S.RT.active = None

    def test_nodes_that_read_the_file_differently_do_not_agree(self):
        c = self.deploy()
        with pytest.raises(S.UserError, match="did not agree"):
            self.prove(c, v_pages={GOOD_URL: file("a different file")})
        assert S.transfers() == [] and c.deal(0)["attempts"] == 0

    def test_a_validator_whose_own_fetch_fails_does_not_agree(self):
        c = self.deploy()
        with pytest.raises(S.UserError, match="did not agree"):
            self.prove(c, v_pages={})
        assert S.transfers() == []

    @pytest.mark.parametrize("lie", [{"found": "true"}, {"found": "Yes"}, {"found": ""}, {}, {"yes": "yes"}])
    def test_a_leader_that_sends_an_unsound_answer_is_refused_before_any_fetch_by_the_validator(self, lie):
        c = self.deploy()
        S.set_mocks(leader_pages={GOOD_URL: file(self.token(c))})
        S.set_leader_payload(lie)
        S.set_sender(SELLER)
        with pytest.raises(S.UserError, match="did not agree"):
            S.call(c, "prove", 0, GOOD_URL)
        assert S.RT.validator_env.web_calls == [] and S.transfers() == []

    def test_a_leader_that_says_yes_about_a_file_without_the_token_is_refused(self):
        c = self.deploy()
        S.set_mocks(leader_pages={GOOD_URL: file("no proof here")})
        S.set_leader_payload({"found": "yes"})
        S.set_sender(SELLER)
        with pytest.raises(S.UserError, match="did not agree"):
            S.call(c, "prove", 0, GOOD_URL)
        assert S.transfers() == [] and c.deal(0)["attempts"] == 0

    def test_a_leader_that_sends_something_that_is_not_a_dict_is_refused(self):
        c = self.deploy()
        S.set_mocks(leader_pages={GOOD_URL: file(self.token(c))})
        S.set_leader_payload("yes")
        S.set_sender(SELLER)
        with pytest.raises(S.UserError, match="did not agree"):
            S.call(c, "prove", 0, GOOD_URL)

    def test_the_contract_does_not_trust_a_consensus_value_it_cannot_read(self, monkeypatch):
        c = self.deploy()
        monkeypatch.setattr(S.gl.vm, "run_nondet_unsafe", staticmethod(lambda a, b: {"found": "maybe"}))
        S.set_sender(SELLER)
        with pytest.raises(S.UserError, match="neither yes nor no"):
            S.call(c, "prove", 0, GOOD_URL)
        assert S.transfers() == [] and c.deal(0)["attempts"] == 0


class TestFreeRefusals(Base):
    """Every refusal that costs nothing: no address fetched."""

    def _refused(self, c, who, match, url=GOOD_URL, did=0):
        S.set_mocks(leader_pages={url: file("anything")})
        S.set_sender(who)
        with pytest.raises(S.UserError, match=match):
            S.call(c, "prove", did, url)
        assert S.RT.leader_env.web_calls == []

    def test_only_the_seller_may_prove(self):
        c = self.deploy()
        self._refused(c, BUYER, "only the named seller may prove")
        self._refused(c, STRANGER, "only the named seller may prove")

    def test_an_address_outside_the_namespace_is_refused(self):
        c = self.deploy()
        for bad in ("https://evil.example.com/alice/x.txt", PREFIX + "../x.txt", PREFIX, PREFIX + "x.txt?y=1",
                    "https://raw.githubusercontent.com/alice/other/main/x.txt"):
            self._refused(c, SELLER, "has to live under", url=bad)

    def test_the_address_must_be_a_plain_address(self):
        c = self.deploy()
        for bad in ("not a url", "ftp://a.example.org/x/y.txt", "https://a.example.org/<x>"):
            self._refused(c, SELLER, "plain http or https", url=bad)

    def test_nothing_is_taken_after_the_deadline_and_the_last_moment_is_open(self):
        c = self.deploy()
        at(W + 1)
        self._refused(c, SELLER, "a late proof is never read")
        at(W)
        self.prove(c)
        assert c.status(0) == "proven"

    def test_a_settled_deal_takes_no_more_proofs(self):
        c = self.deploy()
        self.prove(c)
        self._refused(c, SELLER, "this deal is proven")

    def test_a_refunded_deal_takes_no_more_proofs(self):
        c = self.deploy()
        at(W + 5)
        self.settle(c)
        self._refused(c, SELLER, "this deal is refunded")

    def test_an_attempt_sooner_than_the_gap_is_refused_and_the_gap_itself_is_allowed(self):
        c = self.deploy()
        at(100)
        self.prove(c, body="no proof yet")
        at(100 + M.MIN_GAP - 1)
        self._refused(c, SELLER, "the next attempt is allowed at")
        at(100 + M.MIN_GAP)
        self.prove(c, body="still none")
        assert c.deal(0)["attempts"] == 2

    def test_a_deal_takes_a_bounded_number_of_attempts(self):
        c = self.deploy(window=365 * 86400)
        for k in range(M.MAX_ATTEMPTS):
            at(k * M.MIN_GAP)
            self.prove(c, body="no proof")
        at(M.MAX_ATTEMPTS * M.MIN_GAP)
        self._refused(c, SELLER, "has taken all 5 attempts")

    def test_an_unknown_deal_is_a_refusal_not_the_newest_row(self):
        c = self.deploy()
        self._refused(c, SELLER, "no such deal", did=1)


class TestSettle(Base):

    def test_nothing_settles_while_the_deal_can_still_be_proven(self):
        c = self.deploy()
        at(W)
        with pytest.raises(S.UserError, match="the deal is open until"):
            self.settle(c)
        assert S.transfers() == []

    def test_after_the_deadline_anyone_returns_the_price_to_the_buyer(self):
        c = self.deploy()
        at(W + 1)
        self.settle(c)
        d = c.deal(0)
        assert (d["status"], d["paid_to"], d["settled_at"]) == ("refunded", "buyer", M.iso(T0 + W + 1))
        assert S.transfers() == [(BUYER, PRICE)] and c.held_total() == 0

    def test_failed_attempts_do_not_stop_the_refund(self):
        c = self.deploy()
        self.prove(c, body="no")
        at(W + 1)
        self.settle(c)
        assert S.transfers() == [(BUYER, PRICE)]

    def test_a_proven_deal_does_not_settle(self):
        c = self.deploy()
        self.prove(c)
        at(W + 1)
        with pytest.raises(S.UserError, match="this deal is proven; nothing to settle"):
            self.settle(c)
        assert S.transfers() == [(SELLER, PRICE)]

    def test_a_deal_settles_once(self):
        c = self.deploy()
        at(W + 1)
        self.settle(c)
        with pytest.raises(S.UserError, match="nothing to settle"):
            self.settle(c)
        assert S.transfers() == [(BUYER, PRICE)]

    def test_settle_fetches_nothing(self):
        c = self.deploy()
        at(W + 1)
        S.set_mocks()
        self.settle(c)
        assert S.RT.leader_env.web_calls == []

    def test_an_unknown_deal_does_not_settle(self):
        c = self.deploy()
        with pytest.raises(S.UserError, match="no such deal"):
            self.settle(c, did=3)


class TestMoney(Base):

    def test_deals_never_touch_each_others_money(self):
        c = self.deploy(price=100)
        S.set_sender(BUYER)
        S.call(c, "open", SELLER, TITLE, PREFIX, W, value=250)
        assert c.held_total() == 350
        self.prove(c, did=1)
        assert S.transfers() == [(SELLER, 250)] and c.held_total() == 100
        at(W + 1)
        self.settle(c, did=0)
        assert S.transfers() == [(SELLER, 250), (BUYER, 100)] and c.held_total() == 0

    def test_a_refused_proof_pays_nobody_and_rolls_back(self):
        c = self.deploy()
        with pytest.raises(S.UserError):
            self.prove(c, who=STRANGER)
        assert S.transfers() == [] and c.held_total() == PRICE and c.deal(0)["attempts"] == 0

    def test_a_payout_beyond_what_is_held_is_refused(self):
        c = self.deploy()
        c.held = 0
        with pytest.raises(S.UserError, match="payout exceeds what is held"):
            self.prove(c)
        assert S.transfers() == []

    def test_the_contract_always_holds_exactly_what_is_owed(self):
        rng = random.Random(17)
        c = S.deploy(CONTRACT_PATH)
        paid_in, clock = 0, 0
        for _ in range(80):
            clock += rng.choice([20, 70, 400, 4000])
            at(clock)
            roll = rng.random()
            n = c.count()
            if roll < 0.25 or n == 0:
                amount = rng.randint(1, 500)
                S.set_sender(BUYER)
                S.call(c, "open", SELLER, TITLE, PREFIX, rng.choice([300, 3000]), value=amount)
                paid_in += amount
            elif roll < 0.75:
                did = rng.randrange(n)
                try:
                    self.prove(c, body=rng.choice(["no proof", None]), did=did)
                except S.UserError:
                    pass
            else:
                try:
                    self.settle(c, did=rng.randrange(n))
                except S.UserError:
                    pass
            owed = sum(int(c.deal(i)["price"]) for i in range(c.count()) if c.status(i) == "open")
            sent = sum(v for _, v in S.transfers())
            assert c.held_total() == owed and paid_in == owed + sent


class TestRules:
    """Static checks over the contract file itself."""

    SRC = pathlib.Path(CONTRACT_PATH).read_text(encoding="utf-8")
    TREE = ast.parse(SRC)

    def _methods(self):
        cls = next(n for n in self.TREE.body if isinstance(n, ast.ClassDef) and n.name == "Beacon")
        return {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}

    def _kind(self, fn):
        names = [ast.unparse(d) for d in fn.decorator_list]
        if any("public.view" in d for d in names):
            return "view"
        if any("public.write" in d for d in names):
            return "write"
        return "internal"

    # Every write is bound to an address, or is open on purpose and says why.
    WRITES = {
        "open": ("records the caller", "the caller is the buyer: the price is theirs"),
        "prove": ("records the caller", "only the named seller: the one who is paid"),
        "settle": ("open by design", "the refund goes to the recorded buyer whoever asks, only after the "
                                     "deadline; it fetches nothing"),
    }

    def test_every_write_is_classified_and_the_classification_holds(self):
        writes = {n for n, fn in self._methods().items() if self._kind(fn) == "write"}
        assert writes == set(self.WRITES), "a write was added or removed without being classified here"
        for name, (kind, reason) in self.WRITES.items():
            reads_sender = "sender_address" in ast.unparse(self._methods()[name])
            assert reads_sender == (kind == "records the caller"), (name, reason)
            assert reason

    def test_there_is_no_model_in_this_contract(self):
        assert "exec_prompt" not in self.SRC

    def test_the_token_is_computed_by_the_contract_and_never_taken_from_a_caller(self):
        open_args = [a.arg for a in self._methods()["open"].args.args]
        prove_args = [a.arg for a in self._methods()["prove"].args.args]
        assert "token" not in open_args and "token" not in prove_args
        assert "challenge_token(deal_id, who.as_hex, ns)" in ast.unparse(self._methods()["open"])

    def test_a_block_returns_only_flat_strings_and_never_stores_or_pays(self):
        fn = self._methods()["prove"]
        inner = {n.name: n for n in ast.walk(fn) if isinstance(n, ast.FunctionDef) and n is not fn}
        assert set(inner) == {"leader_fn", "validator_fn"}
        for node in inner.values():
            text = ast.unparse(node)
            assert "self." not in text and "emit_transfer" not in text and "_send" not in text

    def test_storage_holds_no_collection_and_no_bare_int(self):
        for n in self.TREE.body:
            if isinstance(n, ast.ClassDef) and n.name in ("Deal", "Attempt"):
                for item in n.body:
                    if isinstance(item, ast.AnnAssign):
                        assert ast.unparse(item.annotation) in ("str", "u256", "Address"), ast.unparse(item)

    def test_time_comes_only_from_the_message_clock(self):
        assert not re.search(r"\btime\.time\(|datetime\.now\(|utcnow\(", self.SRC)
        assert re.search(r'gl\.message_raw\["datetime"\]', self.SRC)
