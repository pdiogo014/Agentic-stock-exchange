"""Paper trading of the jump after a funding payment, on quotes made by hand."""
import asyncio
import gzip
import json

import pytest

from src.paper.funding import FEE, Quote, add_payment, fill, find_signal, new_account, trade
from tools import paper_funding
from tools.paper_funding import large, parse_book, parse_quote, record, save_tape

T = 1_000_000


def q(ms, mid, usd=50_000, travel=140):
    """A quote ms after the payment, with a spread of 0.02 around mid."""
    return Quote(T + ms, T + ms + travel, mid - 0.01, usd, mid + 0.01, usd)


def jump(rate=-0.01):
    """The price is 100, and falls to 99 between 200 and 400 ms after the payment."""
    path = [(-500, 100), (-10, 100), (100, 100), (200, 99.7), (250, 99.6), (400, 99), (800, 99), (6_000, 98.9), (59_900, 98.8), (61_000, 98.8)]
    return [q(ms, mid) for ms, mid in path]


def test_the_signal_waits_for_a_quarter_of_the_rate_and_for_20_ms():
    assert find_signal(jump(), T, -0.01).time_ms == T + 250
    assert find_signal(jump(), T, -0.05) is None  # the fall is too small for this rate
    odd = [q(-10, 100), q(100, 99.5), q(110, 100), q(6_000, 100)]
    assert find_signal(odd, T, -0.01) is None


def test_the_price_must_move_to_the_side_that_paid():
    assert find_signal(jump(), T, 0.01) is None


def test_no_signal_without_a_price_before_the_payment():
    assert find_signal(jump()[2:], T, -0.01) is None


def test_an_order_gets_the_price_of_when_it_arrives():
    assert fill(jump(), T + 399, False, 1_000) == pytest.approx(99.59)
    assert fill(jump(), T + 400, False, 1_000) == pytest.approx(98.99)
    assert fill(jump(), T + 400, True, 1_000) == pytest.approx(99.01)


def test_a_large_order_gets_the_worst_price_it_needed():
    quotes = [q(0, 100, usd=600), q(10, 99.9, usd=300), q(20, 100, usd=300)]
    assert fill(quotes, T, False, 500) == pytest.approx(99.99)
    assert fill(quotes, T, False, 1_000) == pytest.approx(99.89)
    assert fill(quotes, T, False, 5_000) is None


def test_the_real_delay_counts_both_ways():
    done = trade(jump(), T, -0.01, 1_000, send_ms=120)
    assert done["result"] == "traded"
    assert done["late_ms"] == 140 + 120
    assert done["entry"] == pytest.approx(98.99)  # at 510 ms the fall is over
    assert done["exit"] == pytest.approx(98.81)
    assert done["gain"] == pytest.approx(1 - 98.81 / 98.99 - FEE * (1 + 98.81 / 98.99))


def test_arriving_sooner_gets_a_better_price():
    assert trade(jump(), T, -0.01, 1_000, 120, 100)["gain"] > trade(jump(), T, -0.01, 1_000, 120, 500)["gain"]


def test_quotes_that_stop_are_not_a_trade():
    assert trade(jump()[:-2], T, -0.01, 1_000, 120)["result"] == "no quotes"
    assert trade([], T, -0.01, 1_000, 120)["result"] == "no quotes"
    still = [q(-10, 100), q(100, 100), q(7_000, 100)]
    assert trade(still, T, -0.01, 1_000, 120)["result"] == "no jump"


def test_a_payment_moves_every_account():
    account = new_account("2026-12-27")
    add_payment(account, T, "2026-12-27", {"AUSDT": (-0.01, jump())}, 120)
    real = account["accounts"]["real"]
    gain = account["trades"][0]["real"]["gain"]
    assert real["equity"] == pytest.approx(10_000 + 1_000 * gain)
    assert real["if_charged"] == pytest.approx(10_000 + 1_000 * (gain - 0.01))
    assert real["days"] == {"2026-12-27": [real["equity"], real["if_charged"]]}
    json.dumps(account)


def test_no_more_than_ten_trades_and_the_largest_rates_first():
    coins = {f"C{i}USDT": (-0.01 - i / 1000, jump()) for i in range(12)}
    account = new_account("2026-12-27")
    add_payment(account, T, "2026-12-27", coins, 120)
    assert len(account["trades"]) == 10
    assert account["trades"][0]["symbol"] == "C11USDT"
    sizes = {round(row["real"]["usd"] / row["real"]["gain"]) for row in account["trades"] if row["real"]["result"] == "traded"}
    assert sizes == {1_000}  # all entered together, so all have the size of before


def test_only_usdt_contracts_that_pay_now():
    rows = [
        {"symbol": "AUSDT", "lastFundingRate": "-0.0111", "nextFundingTime": T},
        {"symbol": "BUSDT", "lastFundingRate": "0.0099", "nextFundingTime": T},
        {"symbol": "CUSDT", "lastFundingRate": "0.02", "nextFundingTime": T + 1},
        {"symbol": "DUSDC", "lastFundingRate": "0.02", "nextFundingTime": T},
        {"symbol": "EUSDT", "lastFundingRate": "", "nextFundingTime": T},
    ]
    assert large(rows, T, 0.01) == {"AUSDT": -0.0111}


MESSAGE = {"e": "bookTicker", "s": "AUSDT", "b": "2.00", "B": "100", "a": "2.01", "A": "50", "T": T, "E": T + 1}


def test_a_message_becomes_a_quote_in_dollars():
    symbol, quote = parse_quote(json.dumps(MESSAGE), T + 140)
    assert symbol == "AUSDT"
    assert quote == Quote(T, T + 140, 2.0, 200.0, 2.01, pytest.approx(100.5))
    assert parse_quote('{"result": null}', T) is None


def test_the_levels_of_the_book_are_read_from_their_own_stream():
    message = {"e": "depthUpdate", "s": "AUSDT", "b": [["2.00", "100"], ["1.99", "30"]], "a": [["2.01", "50"]], "T": T, "E": T + 1}
    assert parse_book(json.dumps(message), T + 140) == ("AUSDT", [T, T + 140, [[2.0, 100.0], [1.99, 30.0]], [[2.01, 50.0]]])
    urls = []

    def connect(url):
        urls.append(url)
        return FakeSocket([message, MESSAGE], True)

    tape = asyncio.run(record(["AUSDT"], T + 50, connect, clock=lambda: T, stream="depth20@100ms", parse=parse_book))
    assert urls[0].endswith("/ausdt@depth20@100ms") and len(tape["AUSDT"]) == 1


def test_a_tape_keeps_the_quotes_and_the_book(tmp_path):
    save_tape(tmp_path, T, {"AUSDT": (-0.01, [q(0, 100)])}, 120, {"AUSDT": [[T, T + 140, [[2.0, 100.0]], []]]})
    [path] = tmp_path.iterdir()
    with gzip.open(path, "rt") as f:
        coin = json.load(f)["coins"]["AUSDT"]
    assert len(coin["quotes"]) == 1 and coin["book"] == [[T, T + 140, [[2.0, 100.0]], []]]


class FakeSocket:
    """Gives its messages and then fails or stays silent."""

    def __init__(self, messages, fails):
        self.messages, self.fails = messages, fails

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return False

    async def __aiter__(self):
        for m in self.messages:
            yield json.dumps(m)
        if self.fails:
            raise OSError("closed")
        await asyncio.sleep(60)


@pytest.mark.parametrize("fails", [True, False])
def test_recording_ends_at_its_time_or_when_the_connection_fails(fails):
    urls = []

    def connect(url):
        urls.append(url)
        return FakeSocket([MESSAGE, {"e": "other"}], fails)

    tape = asyncio.run(record(["AUSDT", "BUSDT"], T + 50, connect, clock=lambda: T))
    assert urls[0].endswith("/ausdt@bookTicker/busdt@bookTicker")
    assert [len(tape[s]) for s in ("AUSDT", "BUSDT")] == [1, 0]


def test_every_account_trades_the_same_payment_with_its_own_delay():
    account = new_account("2026-12-27")
    add_payment(account, T, "2026-12-27", {"AUSDT": (-0.01, jump())}, 120)
    row = account["trades"][0]
    assert [row[name]["late_ms"] for name in ("real", "tokyo", "0.1 s", "0.5 s")] == [260, 20, 100, 500]
    assert row["tokyo"]["gain"] > row["real"]["gain"]


def crash():
    """A purchase at 101 (funding of +1%), and then the coin falls to 60 in a few seconds."""
    path = [(-10, 100), (100, 100.5), (200, 100.5), (400, 101), (5_000, 97), (5_200, 95), (5_400, 90), (5_600, 88), (59_900, 60), (61_000, 60)]
    return [q(ms, mid) for ms, mid in path]


def test_a_stop_closes_at_the_price_of_when_its_order_arrives():
    free, stopped = (trade(crash(), T, 0.01, 1_000, 120, None, stop) for stop in (None, 0.05))
    assert not free["stopped"] and free["exit"] == pytest.approx(59.99)
    assert stopped["stopped"]
    assert stopped["entry"] == free["entry"] == pytest.approx(101.01)
    assert stopped["exit"] == pytest.approx(89.99)  # seen at 5,200 ms, there at 5,460


def test_a_sooner_stop_loses_less_and_one_out_of_reach_changes_nothing():
    late, soon = (trade(crash(), T, 0.01, 1_000, 120, delay, 0.05) for delay in (500, 20))
    assert soon["gain"] > late["gain"]
    assert trade(crash(), T, 0.01, 1_000, 120, None, 0.5) == trade(crash(), T, 0.01, 1_000, 120)


def test_the_stop_works_on_the_other_side():
    path = [(-10, 100), (100, 99.5), (200, 99.5), (400, 99), (5_000, 106), (6_000, 108), (59_900, 120), (61_000, 120)]
    done = trade([q(ms, mid) for ms, mid in path], T, -0.01, 1_000, 120, None, 0.05)
    assert done["stopped"] and done["exit"] == pytest.approx(106.01)


def test_a_record_with_no_payments_takes_the_new_accounts_and_keeps_its_day(tmp_path, monkeypatch):
    out = tmp_path / "paper.json"
    old = new_account("2026-12-27")
    del old["accounts"]["no stop"]
    out.write_text(json.dumps(old))

    async def nothing(*args):
        return {}, None

    monkeypatch.setattr(paper_funding, "follow", nothing)
    asyncio.run(paper_funding.run(out, tmp_path, once=True))
    now = json.loads(out.read_text())
    assert now["start"] == "2026-12-27" and "no stop" in now["accounts"]
