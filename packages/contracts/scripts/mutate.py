"""Mutation pass: break every defence on purpose, confirm a test notices.

Passing tests prove nothing on their own. Each entry below is a small edit to
the contract that removes a defence. The suite must fail for every one of them,
and this script records WHICH test caught it, so the table in the README is
measured rather than claimed.

    python scripts/mutate.py            # run them all, print what caught what
    python scripts/mutate.py --md       # emit the markdown table for the README

An escaping mutation is a finding, not a nuisance: either a missing test, or a
later defence strict enough that an earlier test can no longer fail. The script
exits non-zero if anything escapes, and refuses to run on a red baseline. A find
string that is missing, or matches more than once, is a failure of the harness,
never a skip, so refactoring cannot quietly turn a row off.
"""

import argparse
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).absolute().parent.parent
TARGET = "beacon.py"

FENCE = '    return str(raw).replace("<", "(").replace(">", ")").replace("[", "(").replace("]", ")")'

MUTATIONS = [
    # -- the namespace
    ("a namespace may be a bare host", '    if not is_http_url(s) or not s.endswith("/") or "?" in s or "#" in s:\n        return False\n    rest = s.split("://", 1)[1]\n    host, _, path = rest.partition("/")\n    if path == "" or path == "/":\n        return False',
     '    if not is_http_url(s) or not s.endswith("/") or "?" in s or "#" in s:\n        return False\n    rest = s.split("://", 1)[1]\n    host, _, path = rest.partition("/")'),
    ("a namespace need not end in a slash", '    if not is_http_url(s) or not s.endswith("/") or "?" in s or "#" in s:', '    if not is_http_url(s) or "?" in s or "#" in s:'),
    ("a namespace may carry a query or a fragment", '    if not is_http_url(s) or not s.endswith("/") or "?" in s or "#" in s:', '    if not is_http_url(s) or not s.endswith("/"):'),
    ("a namespace may hold a dot-segment", '    return not any(seg in (".", "..") for seg in s.split("/"))\n\n\ndef under_prefix', '    return True\n\n\ndef under_prefix'),
    ("an address need not start with the namespace", "    if not u.startswith(p) or len(u) <= len(p):\n        return False", "    if len(u) <= len(p):\n        return False"),
    ("the namespace itself is a proof", "    if not u.startswith(p) or len(u) <= len(p):\n        return False", "    if not u.startswith(p):\n        return False"),
    ("a query or fragment may follow the namespace", '    if "?" in tail or "#" in tail or "%2e" in tail.lower() or "%2f" in tail.lower() or "\\\\" in tail:\n        return False',
     '    if "%2e" in tail.lower() or "%2f" in tail.lower() or "\\\\" in tail:\n        return False'),
    ("an escaped dot may follow the namespace", '"%2e" in tail.lower() or ', ""),
    ("an escaped slash may follow the namespace", ' or "%2f" in tail.lower()', ""),
    ("a backslash may follow the namespace", ' or "\\\\" in tail:', ":"),
    ("a dot-segment may follow the namespace", '    return not any(seg in (".", "..") for seg in tail.split("/"))', "    return True"),

    # -- the challenge
    ("the token ignores the deal number", 'text = f"beacon:{int(deal_id)}:{str(seller_hex).lower()}:{prefix}"', 'text = f"beacon:{str(seller_hex).lower()}:{prefix}"'),
    ("the token ignores the seller", 'text = f"beacon:{int(deal_id)}:{str(seller_hex).lower()}:{prefix}"', 'text = f"beacon:{int(deal_id)}:{prefix}"'),
    ("the token ignores the namespace", 'text = f"beacon:{int(deal_id)}:{str(seller_hex).lower()}:{prefix}"', 'text = f"beacon:{int(deal_id)}:{str(seller_hex).lower()}"'),
    ("the token depends on the case of the address", 'str(seller_hex).lower()', 'str(seller_hex)'),
    ("the token is shorter than it says", "[:TOKEN_HEX]", "[:8]"),
    ("the token has no fixed prefix", 'return TOKEN_PREFIX + hashlib', "return hashlib"),
    ("a token is looked for case-sensitively", "    return str(token).lower() in str(body).lower()", "    return str(token) in str(body)"),
    ("any file carries the token", "    return str(token).lower() in str(body).lower()", "    return True"),
    ("no file carries the token", "    return str(token).lower() in str(body).lower()", "    return False"),
    ("only the start of a token is needed", "    return str(token).lower() in str(body).lower()", "    return str(token).lower()[:10] in str(body).lower()"),

    # -- the answer
    ("anything is a sound answer", "    return found == YES or found == NO", "    return True"),
    ("yes is not a sound answer", "    return found == YES or found == NO", "    return found == NO"),
    ("agreement ignores soundness", "    return found_sound(mine) and found_sound(theirs) and str(mine) == str(theirs)", "    return str(mine) == str(theirs)"),
    ("agreement is not exact", "    return found_sound(mine) and found_sound(theirs) and str(mine) == str(theirs)", "    return found_sound(mine) and found_sound(theirs)"),

    # -- the fetch
    ("a fetch error is swallowed and read as no", '    except Exception:                                  # noqa: BLE001\n        raise gl.vm.UserError(f"{ERR_FETCH} the address could not be fetched")',
     '    except Exception:                                  # noqa: BLE001\n        return NO'),
    ("a status other than 200 is searched", '    if str(getattr(resp, "status", 0)).strip() != "200":', "    if False:"),
    ("the address is never actually fetched", "        resp = gl.nondet.web.get(url)", "        resp = None"),
    ("a file of any length is searched", "    return YES if token_in(str(body)[:MAX_BODY], token) else NO", "    return YES if token_in(str(body), token) else NO"),

    # -- the validator
    ("the validator agrees with an error", "                return False\n            theirs", "                return True\n            theirs"),
    ("the validator skips the structural check", "            if not found_sound(proposed):\n                return False", "            if False:\n                return False"),
    ("the validator agrees with anything sound", '            return beacon_agrees(mine["found"], proposed)', "            return True"),
    ("the validator agrees when its own fetch fails", "            except gl.vm.UserError:\n                return False", "            except gl.vm.UserError:\n                return True"),
    ("the agreed answer is not checked again", "        if not found_sound(found):\n            raise", "        if False:\n            raise"),

    # -- the deterministic half
    ("every attempt pays", "        if found == YES:\n            d.status = PROVEN", "        if True:\n            d.status = PROVEN"),
    ("a proof pays nobody", "            self._send(d.seller, int(d.price))", "            pass"),
    ("a proof pays the buyer", "            self._send(d.seller, int(d.price))", "            self._send(d.buyer, int(d.price))"),
    ("a proof is not marked proven", "            d.status = PROVEN", "            pass"),
    ("the proof address is not recorded", "            d.proof_url = link", "            pass"),
    ("the settlement time is not recorded on a proof", '            d.settled_at = u256(now)\n            d.paid_to = "seller"', '            d.paid_to = "seller"'),
    ("attempts are not linked", "            self.attempts[int(d.last_attempt)].next = u256(aid)", "            pass"),
    ("the attempt count is not raised", "        d.n_attempts = u256(int(d.n_attempts) + 1)", "        pass"),
    ("the attempt time is not recorded", "        d.last_attempt_at = u256(now)", "        pass"),
    ("the answer is not recorded", "url=link, at=u256(now), found=found, next=u256(0)", 'url=link, at=u256(now), found="no", next=u256(0)'),

    # -- the free refusals
    ("anyone may prove", "        if gl.message.sender_address != d.seller:\n            raise", "        if False:\n            raise"),
    ("a proof is taken on a deal that is not open",
     '        if str(d.status) != OPEN:\n            raise gl.vm.UserError(f"{ERR_EXPECTED} this deal is {d.status}; only an open one takes a proof")',
     '        if False:\n            raise gl.vm.UserError(f"{ERR_EXPECTED} this deal is {d.status}; only an open one takes a proof")'),
    ("proofs never close", "        if now > int(d.deadline):\n            raise gl.vm.UserError(f\"{ERR_EXPECTED} the deadline passed", "        if False:\n            raise gl.vm.UserError(f\"{ERR_EXPECTED} the deadline passed"),
    ("a deal takes any number of attempts", "        if int(d.n_attempts) >= MAX_ATTEMPTS:", "        if False:"),
    ("attempts may come sooner than the gap", "        if too_soon(now, int(d.last_attempt_at), int(d.n_attempts)):", "        if False:"),
    ("the gap is exclusive", "    return int(now) < int(last_at) + MIN_GAP", "    return int(now) <= int(last_at) + MIN_GAP"),
    ("the first attempt is too soon", "    if int(n_attempts) == 0:\n        return False", "    if False:\n        return False"),
    ("the gap is ignored", "    return int(now) < int(last_at) + MIN_GAP", "    return False"),
    ("a proof may live anywhere", "        if not under_prefix(link, str(d.prefix)):", "        if False:"),
    ("the proof address is not checked", "        if not bounded(link, MIN_URL, MAX_URL) or not is_http_url(link):\n            raise gl.vm.UserError(f\"{ERR_EXPECTED} the proof is", "        if False:\n            raise gl.vm.UserError(f\"{ERR_EXPECTED} the proof is"),

    # -- settle
    ("a deal settles while it can still be proven", "        if now <= int(d.deadline):\n            raise", "        if False:\n            raise"),
    ("a proven or refunded deal settles again",
     '        if str(d.status) != OPEN:\n            raise gl.vm.UserError(f"{ERR_EXPECTED} this deal is {d.status}; nothing to settle")',
     '        if False:\n            raise gl.vm.UserError(f"{ERR_EXPECTED} this deal is {d.status}; nothing to settle")'),
    ("settle returns less than the price", "        self._send(d.buyer, int(d.price))", "        self._send(d.buyer, int(d.price) - 1)"),
    ("settle pays the seller", "        self._send(d.buyer, int(d.price))", "        self._send(d.seller, int(d.price))"),
    ("settle is not recorded", "        d.status = REFUNDED", "        pass"),

    # -- money
    ("a price of nothing is accepted", "        if price < 1 or price > MAX_AMOUNT:", "        if price > MAX_AMOUNT:"),
    ("the held counter is not raised", "        self.held = u256(int(self.held) + price)", "        pass"),
    ("a payout beyond what is held is sent", "        if amount > int(self.held):", "        if False:"),
    ("the held counter is not lowered", "        self.held = u256(int(self.held) - amount)", "        pass"),

    # -- opening
    ("the seller need not look like an address", "        if not looks_like_address(seller):", "        if False:"),
    ("the buyer may name itself as the seller", "        if who == gl.message.sender_address:\n            raise", "        if False:\n            raise"),
    ("the namespace is not checked", "        if not bounded(ns, MIN_PREFIX, MAX_PREFIX) or not valid_prefix(ns):", "        if False:"),
    ("the window is unbounded", "        if w < MIN_WINDOW or w > MAX_WINDOW:", "        if False:"),
    ("the window does not set the clock", "deadline=u256(now + w)", "deadline=u256(now + MAX_WINDOW)"),
    ("the title is unbounded", "        if not bounded(t, MIN_TITLE, MAX_TITLE):", "        if False:"),
    ("the token is computed for the wrong deal", "token=challenge_token(deal_id, who.as_hex, ns)", "token=challenge_token(deal_id + 1, who.as_hex, ns)"),
    ("an address with angle brackets is accepted", '    if rest == "" or any(ch in s for ch in " <>\\"\'`\\\\"):', '    if rest == "":'),
    ("a host without a dot is accepted", '    return "." in host and not host.startswith(".") and not host.endswith(".")', "    return True"),
    ("control characters are stored", '            out.append(" ")\n        else:', "            out.append(ch)\n        else:"),
]

PYTEST = [sys.executable, "-m", "pytest", "tests", "-x", "-q", "--no-header", "-p", "no:cacheprovider"]


def copy_repo(tmp):
    dst = pathlib.Path(tmp) / "pkg"
    shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns(
        "__pycache__", ".pytest_cache", ".git", "node_modules", "*.pyc"))
    return dst


def run_one(label, find, replace):
    with tempfile.TemporaryDirectory() as tmp:
        dst = copy_repo(tmp)
        target = dst / TARGET
        src = target.read_text(encoding="utf-8")
        hits = src.count(find)
        if hits == 0:
            return "PATTERN NOT FOUND", None
        if hits > 1:
            return "PATTERN NOT UNIQUE", None
        target.write_text(src.replace(find, replace, 1), encoding="utf-8", newline="\n")
        proc = subprocess.run(PYTEST, cwd=dst, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode == 0:
            return "ESCAPED", None
        text = proc.stdout + proc.stderr
        m = re.search(r"^(?:FAILED|ERROR) (\S+?)::(\S+?)(?:\[|\s|$)", text, re.M)
        if m:
            return "caught", m.group(2).split("::")[-1]
        m = re.search(r"^E\s+(\w*(?:Error|Exception))", text, re.M)
        if m:
            return "caught", m.group(1) + " at import"
        return "caught", "unnamed failure"


def baseline_is_green():
    with tempfile.TemporaryDirectory() as tmp:
        dst = copy_repo(tmp)
        proc = subprocess.run(PYTEST, cwd=dst, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return proc.returncode == 0, (proc.stdout + proc.stderr)[-2000:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", action="store_true", help="emit the README table")
    args = ap.parse_args()

    green, tail = baseline_is_green()
    if not green:
        print("the unmutated suite is not green; every mutation would look caught:\n" + tail, file=sys.stderr)
        return 2

    rows, escaped = [], []
    for label, find, replace in MUTATIONS:
        status, test = run_one(label, find, replace)
        if status == "caught":
            rows.append((label, test))
            if not args.md:
                print("  caught   %-70s %s" % (label, test), flush=True)
        else:
            escaped.append((label, status))
            print("  %-8s %s" % (status, label), file=sys.stderr, flush=True)

    if args.md:
        print("| Mutation | Caught by |")
        print("|---|---|")
        for label, test in rows:
            print("| %s | `%s` |" % (label, test))
    else:
        print()
        print("  %d mutations, %d caught, %d escaped" % (len(MUTATIONS), len(rows), len(escaped)))
    return 1 if escaped else 0


if __name__ == "__main__":
    sys.exit(main())
