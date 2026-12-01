# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""
Beacon - a payment released only when the payee has published the contract's own challenge on the page it claims to control
==============================================================================================================================

WHAT IT IS
    An escrow that pays a named seller once the seller proves they control a
    place on the web. A buyer opens a deal naming the seller, a web namespace
    (an address prefix such as https://raw.githubusercontent.com/alice/) that the
    seller says is theirs, and a deadline, and pays the price in. The contract
    works out a challenge token for that deal on its own, from the deal number,
    the seller's address and the namespace, and anyone can read it. The seller
    publishes the token in a file anywhere under the namespace and calls prove()
    with that file's address. The contract fetches the file itself and looks for
    its own token in it. Found, and the seller is paid at once. Not found, and
    the attempt is recorded and the seller may try again, a few times. After the
    deadline an unproven deal returns to the buyer.

THE PROBLEM IT SOLVES
    "I own that account" is the cheapest claim on the internet. A buyer paying a
    stranger for something that depends on who controls a handle, a repository
    or a domain has only the stranger's word, or a screenshot. A challenge the
    seller can only answer by writing to the place is a proof: only someone who
    can publish under that namespace can put a file there, and the token is
    bound to this deal and this seller, so a proof made for one deal pays for
    nothing else and cannot be replayed by someone else.

HOW CONSENSUS IS USED
    Before any address is fetched, the contract refuses for free what no answer
    could change: a proof from anyone but the seller, a proof after the
    deadline, a proof on a deal that was already settled, a proof sooner than the
    minimum gap after the last attempt, a seller who has used all their attempts,
    and an address that is not under the namespace the deal named.

    Otherwise the block fetches the file with `gl.nondet.web.get`, independently
    on the leader and on each validator, requires an HTTP 200, and looks for the
    token in the text. No model is asked: finding a string in a file is not a
    judgment. A page that is not 200, or cannot be fetched, is raised as
    [FETCH_ERROR], which no validator agrees with, so a broken fetch can never
    pay the seller and never uses up an attempt.

    The block returns one word, yes or no. The validator, in two layers:
      1. structural, and free: the word is yes or no;
      2. exact agreement, after fetching the file and searching it itself.

WHAT THE CONTRACT DECIDES, NOT THE VALIDATORS
    The token is computed by the contract, never supplied by anyone. The
    validators only report whether it is in the file. Who is paid, how many
    attempts a seller has, and the refund are the contract's own arithmetic.

WHO MAY WRITE
    open(...)             anyone, paying the price in. The caller is the buyer.
    prove(id, url)        only the named seller, until the deadline.
    settle(id)            anyone, once the deadline has passed and nothing was proven.

EVERY CLOCK
    next attempt      last attempt + 60 seconds; sooner is refused for free
    deadline          open + window; after it prove() refuses for free and
                      settle() returns the price to the buyer
"""

from genlayer import *
from dataclasses import dataclass
import datetime
import hashlib


# ---------------------------------------------------------------------------
# Deterministic helpers. Pure, module level, unit tested in tests/test_beacon.py
# ---------------------------------------------------------------------------

YES = "yes"
NO = "no"

OPEN = "open"
PROVEN = "proven"
REFUNDED = "refunded"

ERR_EXPECTED = "[EXPECTED]"
ERR_FETCH = "[FETCH_ERROR]"

TOKEN_PREFIX = "beacon-"
TOKEN_HEX = 32
MIN_TITLE = 2
MAX_TITLE = 120
MIN_PREFIX = 12
MAX_PREFIX = 200
MIN_URL = 12
MAX_URL = 300
MAX_BODY = 1_000_000             # characters of a file searched
MAX_ATTEMPTS = 5
MIN_GAP = 60                     # seconds between attempts
MAX_AMOUNT = 10 ** 27            # wei, the price
MIN_WINDOW = 120                 # seconds
MAX_WINDOW = 365 * 86400

_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


def seconds(iso):
    """Transaction time as whole seconds, from gl.message_raw["datetime"],
    with integer arithmetic against a fixed epoch."""
    text = str(iso).strip()
    if text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    delta = parsed - _EPOCH
    return delta.days * 86400 + delta.seconds


def iso(secs):
    return (_EPOCH + datetime.timedelta(seconds=int(secs))).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_text(raw):
    """Caller text on its way into storage: one line, no control characters.
    Nothing is truncated: a string that is too long is refused, never cut."""
    out = []
    for ch in str(raw):
        if ord(ch) < 32 or ord(ch) == 127:
            out.append(" ")
        else:
            out.append(ch)
    return " ".join("".join(out).split())


def bounded(text, low, high):
    return low <= len(text) <= high


def looks_like_address(raw):
    s = str(raw).strip()
    if len(s) != 42 or not (s.startswith("0x") or s.startswith("0X")):
        return False
    return all(ch in "0123456789abcdefABCDEF" for ch in s[2:])


def is_http_url(raw):
    """A fetchable address: http or https, no spaces, no angle brackets, a host
    with a dot."""
    s = str(raw)
    if s.startswith("https://"):
        rest = s[8:]
    elif s.startswith("http://"):
        rest = s[7:]
    else:
        return False
    if rest == "" or any(ch in s for ch in " <>\"'`\\"):
        return False
    host = rest.split("/")[0].split("?")[0].split("#")[0]
    return "." in host and not host.startswith(".") and not host.endswith(".")


def valid_prefix(raw):
    """A namespace: a plain address that ends in a slash and names something
    below the host, so it names a place and not a whole website. No query, no
    fragment and no dot-segments, which could walk out of it."""
    s = str(raw)
    if not is_http_url(s) or not s.endswith("/") or "?" in s or "#" in s:
        return False
    rest = s.split("://", 1)[1]
    host, _, path = rest.partition("/")
    if path == "" or path == "/":
        return False
    return not any(seg in (".", "..") for seg in s.split("/"))


def under_prefix(url, prefix):
    """Whether an address lies below a namespace, by the contract's own check:
    it starts with it, is longer than it, has no dot-segment after it and no
    escaped slash that could be read as one. Exact and case sensitive."""
    u, p = str(url), str(prefix)
    if not u.startswith(p) or len(u) <= len(p):
        return False
    tail = u[len(p):]
    if "?" in tail or "#" in tail or "%2e" in tail.lower() or "%2f" in tail.lower() or "\\" in tail:
        return False
    return not any(seg in (".", "..") for seg in tail.split("/"))


def challenge_token(deal_id, seller_hex, prefix):
    """The deal's challenge, computed by the contract from the deal number, the
    seller's address and the namespace, and nothing anyone chooses. Pure."""
    text = f"beacon:{int(deal_id)}:{str(seller_hex).lower()}:{prefix}"
    return TOKEN_PREFIX + hashlib.sha256(text.encode("utf-8")).hexdigest()[:TOKEN_HEX]


def token_in(body, token):
    """Whether a file carries the token. The comparison ignores case, which a
    hex string does not need, and nothing else."""
    return str(token).lower() in str(body).lower()


def found_sound(found):
    """Layer 1 of the validator. Free. yes or no."""
    return found == YES or found == NO


def beacon_agrees(mine, theirs):
    """Layer 2. Exact and symmetric, over sound answers only."""
    return found_sound(mine) and found_sound(theirs) and str(mine) == str(theirs)


def too_soon(now, last_at, n_attempts):
    """An attempt sooner than the minimum gap after the last one. The first
    attempt is never too soon."""
    if int(n_attempts) == 0:
        return False
    return int(now) < int(last_at) + MIN_GAP


def look_for(url, token):
    """One search, by the contract itself: yes if the file the address serves
    carries the token. Anything that is not a clean 200 is a fetch error."""
    try:
        resp = gl.nondet.web.get(url)
    except Exception:                                  # noqa: BLE001
        raise gl.vm.UserError(f"{ERR_FETCH} the address could not be fetched")
    if str(getattr(resp, "status", 0)).strip() != "200":
        raise gl.vm.UserError(f"{ERR_FETCH} the address did not answer 200")
    body = resp.body
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="ignore")
    return YES if token_in(str(body)[:MAX_BODY], token) else NO


# ---------------------------------------------------------------------------
# Payouts, through the external EVM message form with `value` only.
# ---------------------------------------------------------------------------

@gl.evm.contract_interface
class _Payee:
    class View:
        pass

    class Write:
        pass


# ---------------------------------------------------------------------------
# Storage. Flat rows: a deal's attempts are linked.
# ---------------------------------------------------------------------------

@allow_storage
@dataclass
class Deal:
    title: str
    buyer: Address               # the caller of open(); refunded if nothing is proven
    seller: Address              # named at open(); paid on proof
    prefix: str                  # the namespace the proof has to live under
    token: str                   # the challenge, computed by the contract
    price: u256                  # wei, paid in at open
    status: str                  # open | proven | refunded
    opened_at: u256
    deadline: u256
    first_attempt: u256
    last_attempt: u256
    n_attempts: u256
    last_attempt_at: u256
    proof_url: str
    settled_at: u256
    paid_to: str                 # "" until settled; seller | buyer


@allow_storage
@dataclass
class Attempt:
    deal_id: u256
    url: str
    at: u256
    found: str                   # yes | no
    next: u256


class Beacon(gl.Contract):
    held: u256                   # wei owed to open deals; a counter, never a scan
    deals: DynArray[Deal]
    attempts: DynArray[Attempt]

    def __init__(self):
        self.held = u256(0)

    # -- internal ---------------------------------------------------------

    def _now(self) -> int:
        return seconds(gl.message_raw["datetime"])

    def _deal(self, deal_id: u256):
        i = int(deal_id)
        if i < 0 or i >= len(self.deals):
            raise gl.vm.UserError(f"{ERR_EXPECTED} no such deal")
        return self.deals[i]

    def _own_attempts(self, d) -> list:
        out = []
        i = int(d.first_attempt)
        for _ in range(int(d.n_attempts)):
            out.append(i)
            i = int(self.attempts[i].next)
        return out

    def _send(self, to: Address, amount: int) -> None:
        if amount == 0:
            return
        if amount > int(self.held):
            # Unreachable if the accounting is right. Kept because the failure
            # it guards against is paying out money that belongs to another deal.
            raise gl.vm.UserError(f"{ERR_EXPECTED} payout exceeds what is held")
        self.held = u256(int(self.held) - amount)
        _Payee(to).emit_transfer(value=u256(amount))

    # -- writes -----------------------------------------------------------

    @gl.public.write.payable
    def open(self, seller: str, title: str, prefix: str, window: u256) -> None:
        """Open a deal and pay the price in. The seller, the namespace and the
        clock are frozen here, and the challenge is computed from them."""
        if not looks_like_address(seller):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the seller is not an address")
        who = Address(str(seller).strip())
        if who == gl.message.sender_address:
            raise gl.vm.UserError(f"{ERR_EXPECTED} the buyer cannot name itself as the seller")
        t = clean_text(title)
        if not bounded(t, MIN_TITLE, MAX_TITLE):
            raise gl.vm.UserError(f"{ERR_EXPECTED} a title is {MIN_TITLE} to {MAX_TITLE} characters")
        ns = clean_text(prefix)
        if not bounded(ns, MIN_PREFIX, MAX_PREFIX) or not valid_prefix(ns):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the namespace is a plain address of {MIN_PREFIX} to "
                                  f"{MAX_PREFIX} characters that ends in a slash and names a place below the host")
        w = int(window)
        if w < MIN_WINDOW or w > MAX_WINDOW:
            raise gl.vm.UserError(f"{ERR_EXPECTED} the window is {MIN_WINDOW} to {MAX_WINDOW} seconds")
        price = int(gl.message.value)
        if price < 1 or price > MAX_AMOUNT:
            raise gl.vm.UserError(f"{ERR_EXPECTED} the price is 1 to {MAX_AMOUNT} wei")
        now = self._now()
        deal_id = len(self.deals)
        self.deals.append(Deal(
            title=t, buyer=gl.message.sender_address, seller=who, prefix=ns,
            token=challenge_token(deal_id, who.as_hex, ns), price=u256(price), status=OPEN,
            opened_at=u256(now), deadline=u256(now + w), first_attempt=u256(0), last_attempt=u256(0),
            n_attempts=u256(0), last_attempt_at=u256(0), proof_url="", settled_at=u256(0), paid_to="",
        ))
        self.held = u256(int(self.held) + price)

    @gl.public.write
    def prove(self, deal_id: u256, url: str) -> None:
        """Prove control. The contract fetches the file at `url` itself, in this
        call, and the validators report whether the deal's challenge token is
        in it."""
        d = self._deal(deal_id)
        did = int(deal_id)
        if gl.message.sender_address != d.seller:
            raise gl.vm.UserError(f"{ERR_EXPECTED} only the named seller may prove")
        if str(d.status) != OPEN:
            raise gl.vm.UserError(f"{ERR_EXPECTED} this deal is {d.status}; only an open one takes a proof")
        now = self._now()
        if now > int(d.deadline):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the deadline passed at {iso(int(d.deadline))}; "
                                  f"a late proof is never read")
        if int(d.n_attempts) >= MAX_ATTEMPTS:
            raise gl.vm.UserError(f"{ERR_EXPECTED} this deal has taken all {MAX_ATTEMPTS} attempts it will")
        if too_soon(now, int(d.last_attempt_at), int(d.n_attempts)):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the next attempt is allowed at "
                                  f"{iso(int(d.last_attempt_at) + MIN_GAP)}")
        link = clean_text(url)
        if not bounded(link, MIN_URL, MAX_URL) or not is_http_url(link):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the proof is a plain http or https address of "
                                  f"{MIN_URL} to {MAX_URL} characters")
        if not under_prefix(link, str(d.prefix)):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the proof has to live under {d.prefix}")

        # Everything the block needs, as plain values. No price, buyer or
        # seller ever enters it.
        token = str(d.token)

        # ------------------------------------------------------------------
        # non-deterministic half. no storage, no transfer, no nested block.
        # fetches the file itself and looks for the token. No model.
        # ------------------------------------------------------------------
        def leader_fn():
            return {"found": look_for(link, token)}

        def validator_fn(leaders_res: gl.vm.Result) -> bool:
            if not isinstance(leaders_res, gl.vm.Return):
                # A [FETCH_ERROR] is never agreed with.
                return False
            theirs = leaders_res.calldata
            if not isinstance(theirs, dict):
                return False
            proposed = str(theirs.get("found", ""))
            if not found_sound(proposed):
                return False
            try:
                mine = leader_fn()
            except gl.vm.UserError:
                return False
            return beacon_agrees(mine["found"], proposed)

        res = gl.vm.run_nondet_unsafe(leader_fn, validator_fn)

        # ------------------------------------------------------------------
        # deterministic half. the record and the payment, from numbers the
        # block never saw.
        # ------------------------------------------------------------------
        found = str(res.get("found", ""))
        if not found_sound(found):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the answer is neither yes nor no")
        aid = len(self.attempts)
        self.attempts.append(Attempt(deal_id=u256(did), url=link, at=u256(now), found=found, next=u256(0)))
        if int(d.n_attempts) == 0:
            d.first_attempt = u256(aid)
        else:
            self.attempts[int(d.last_attempt)].next = u256(aid)
        d.last_attempt = u256(aid)
        d.n_attempts = u256(int(d.n_attempts) + 1)
        d.last_attempt_at = u256(now)
        if found == YES:
            d.status = PROVEN
            d.proof_url = link
            d.settled_at = u256(now)
            d.paid_to = "seller"
            self._send(d.seller, int(d.price))

    @gl.public.write
    def settle(self, deal_id: u256) -> None:
        """Return the price. Anyone, deliberately, once the deadline has passed
        and nothing was proven. It reads no address."""
        d = self._deal(deal_id)
        if str(d.status) != OPEN:
            raise gl.vm.UserError(f"{ERR_EXPECTED} this deal is {d.status}; nothing to settle")
        now = self._now()
        if now <= int(d.deadline):
            raise gl.vm.UserError(f"{ERR_EXPECTED} the deal is open until {iso(int(d.deadline))}")
        d.status = REFUNDED
        d.settled_at = u256(now)
        d.paid_to = "buyer"
        self._send(d.buyer, int(d.price))

    # -- reads ------------------------------------------------------------

    @gl.public.view
    def count(self) -> u256:
        return u256(len(self.deals))

    @gl.public.view
    def held_total(self) -> u256:
        """Wei still owed to open deals. Equals the contract's accepted balance
        while the accounting is right."""
        return u256(int(self.held))

    @gl.public.view
    def status(self, deal_id: u256) -> str:
        """open, proven or refunded: one word for another contract."""
        return str(self._deal(deal_id).status)

    @gl.public.view
    def challenge(self, deal_id: u256) -> dict:
        """What the seller has to publish, and where it may live."""
        d = self._deal(deal_id)
        return {"token": str(d.token), "namespace": str(d.prefix), "seller": str(d.seller)}

    @gl.public.view
    def deal(self, deal_id: u256) -> dict:
        d = self._deal(deal_id)
        return {
            "title": str(d.title),
            "buyer": str(d.buyer),
            "seller": str(d.seller),
            "namespace": str(d.prefix),
            "token": str(d.token),
            "price": str(int(d.price)),
            "status": str(d.status),
            "opened_at": iso(int(d.opened_at)),
            "deadline": iso(int(d.deadline)),
            "attempts": int(d.n_attempts),
            "proof_url": str(d.proof_url),
            "settled_at": iso(int(d.settled_at)) if int(d.settled_at) > 0 else "",
            "paid_to": str(d.paid_to),
        }

    @gl.public.view
    def attempts_of(self, deal_id: u256) -> dict:
        """Every attempt, oldest first, with whether the token was in the file."""
        d = self._deal(deal_id)
        rows = []
        for i in self._own_attempts(d):
            a = self.attempts[i]
            rows.append({"id": i, "deal": int(a.deal_id), "url": str(a.url), "at": iso(int(a.at)), "found": str(a.found)})
        return {"title": str(d.title), "attempts": rows}
