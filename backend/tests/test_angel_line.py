"""How a program's requests travel to Angel (angel_line/), against a stand-in for Angel's gateway that closes, cuts and
stalls connections at chosen moments. What has to hold: an order is sent once and on a connection of its own, whatever
happens; a read is answered although its connection was closed; and a program cannot tell the difference otherwise."""

from __future__ import annotations

import errno
import json
import random
import socket
import ssl
import subprocess
import sys
import threading
import time
from collections import Counter
from pathlib import Path

import pytest
import requests

from tests.angel_gateway import HOST, Gateway, certificates

FOLDER = Path(__file__).resolve().parent.parent / "angel_line"
sys.path.insert(0, str(FOLDER))
import meridian_angel  # noqa: E402

BASE = f"https://{HOST}"
SECURE = BASE + "/rest/secure/angelbroking/"
READ = SECURE + "order/v1/getLtpData"
SENT_ONCE = [SECURE + "order/v1/placeOrder", SECURE + "order/v1/modifyOrder", SECURE + "order/v1/cancelOrder",
             SECURE + "order/v1/convertPosition", BASE + "/gtt-service/rest/secure/angelbroking/gtt/v1/createRule",
             BASE + "/rest/auth/angelbroking/user/v1/loginByPassword", BASE + "/rest/auth/angelbroking/jwt/v1/generateTokens",
             SECURE + "user/v1/logout", SECURE + "order/v1/somethingNew"]
ORDER = SENT_ONCE[0]


@pytest.fixture(scope="module")
def certs(tmp_path_factory):
    return certificates(tmp_path_factory.mktemp("certs"))


@pytest.fixture
def gateway(certs, monkeypatch):
    """gateway(plan) starts a stand-in, and Angel's name leads to it; every other name leads nowhere."""
    made: list[Gateway] = []

    def start(plan=None, certificate="angel", headers=""):
        made.append(Gateway(certs[certificate], plan, headers))
        return made[-1]

    def look_up(host, port, *_, **__):
        if host != HOST or not made:
            raise socket.gaierror(-2, "no such name in this test")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", made[-1].port))]

    for name in ("http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", certs["trusted"])
    monkeypatch.setattr(socket, "getaddrinfo", look_up)
    yield start
    for g in made:
        g.close()


USUAL = requests.Session.get_adapter


@pytest.fixture
def way(monkeypatch):
    """way(True): requests go the quicker way from here on. way(False): as Angel's library alone sends them."""
    monkeypatch.setattr(requests.Session, "get_adapter", USUAL)            # put back when the test ends
    monkeypatch.setattr(meridian_angel.os, "register_at_fork", lambda **_: None)

    def choose(quick: bool):
        requests.Session.get_adapter = USUAL
        return meridian_angel.install() if quick else None

    return choose


@pytest.fixture
def quick(way):
    ours = way(True)
    yield ours
    ours.close()


@pytest.fixture
def notes(tmp_path, monkeypatch):
    path = tmp_path / "angel_line.log"
    monkeypatch.setenv("MERIDIAN_ANGEL_NOTES", str(path))
    return lambda: path.read_text().splitlines() if path.exists() else []


def well(answer) -> bool:
    return answer.status_code == 200 and "html" not in answer.headers["Content-Type"]


def ask(url=READ, what="x", timeout=5.0):
    """As Angel's library asks."""
    return requests.request("POST", url, data=json.dumps({"n": what}), headers={"X-PrivateKey": "k"}, verify=True,
                            allow_redirects=True, timeout=timeout, proxies={})


# ── which way each request goes ─────────────────────────────────────────────
def test_reads_share_one_connection_and_every_order_has_its_own(gateway, quick):
    angel = gateway()
    where = [ask(url).json()["data"]["conn"] for url in (READ, READ, ORDER, READ, ORDER, SECURE + "order/v1/getOrderBook", ORDER)]
    assert where == [1, 1, 2, 1, 3, 1, 4], "orders 2, 3 and 4; every read on 1"
    assert all(r["nth"] == 1 for r in angel.orders()), "nothing travelled on an order's connection before it"


def test_what_is_not_known_to_be_a_read_is_sent_like_an_order():
    for url in SENT_ONCE:
        assert not meridian_angel.is_read(url.removeprefix(BASE)), url
    for path in ("order/v1/getOrderBook", "order/v1/getPosition", "order/v1/details/250101000000001", "user/v1/getRMS?x=1"):
        assert meridian_angel.is_read(SECURE.removeprefix(BASE) + path), path


def test_every_address_of_the_library_is_known_as_a_read_or_as_something_sent_once():
    """A new version of the library with a new address: look at it, and add it to READS only if it changes nothing."""
    from SmartApi import SmartConnect

    routes = {k: "/" + v.lstrip("/") for k, v in SmartConnect._routes.items()}
    once = {k for k, v in routes.items() if not meridian_angel.is_read(v)}
    assert once == {"api.login", "api.logout", "api.token", "api.refresh", "api.order.place", "api.order.placefullresponse",
                    "api.order.modify", "api.order.cancel", "api.convert.position", "api.gtt.create", "api.gtt.modify",
                    "api.gtt.cancel", "api.gtt.details", "api.gtt.list", "api.verifyDis", "api.generateTPIN",
                    "api.getTranStatus", "api.optionGreek", "api.gainersLosers", "api.putCallRatio", "api.oIBuildup",
                    "api.nseIntraday", "api.bseIntraday"}


# ── an order is sent once ───────────────────────────────────────────────────
@pytest.mark.parametrize("fault", ["close", "reset", "cut", "stall", "then close", 500, 408])
@pytest.mark.parametrize("url", [ORDER, SENT_ONCE[2], SENT_ONCE[5]])
def test_an_order_is_sent_once_and_its_trouble_is_the_same_as_before(gateway, way, url, fault):
    def attempt(quick: bool):
        way(quick)
        angel = gateway(lambda conn, nth, path: "answer" if "getLtp" in path else fault)
        ask()                                                   # a connection is open now, and must not tempt it
        try:
            result = ask(url, timeout=0.3).status_code
        except requests.RequestException as e:
            result = type(e)
        time.sleep(0.02)
        assert [r["path"] for r in angel.seen] == ["/rest/secure/angelbroking/order/v1/getLtpData", url.removeprefix(BASE)]
        return result

    assert attempt(quick=True) == attempt(quick=False)


# ── a read is answered ──────────────────────────────────────────────────────
@pytest.mark.parametrize("fault", ["close", "reset", "cut", 408])
def test_a_read_is_answered_although_angel_closes_its_connection_under_it(gateway, quick, fault):
    angel = gateway(lambda conn, nth, path: fault if (conn, nth) == (1, 3) else "answer")
    said = [ask(what=str(i)).json()["data"] for i in range(6)]
    assert [json.loads(d["asked"])["n"] for d in said] == list("012345")
    assert [d["conn"] for d in said] == [1, 1, 2, 2, 2, 2] and len(angel.seen) == 7, "asked once more, on a new one"


def test_a_connection_closed_between_two_reads_is_noticed_before_the_next_one_is_sent(gateway, quick):
    angel = gateway(lambda conn, nth, path: "then close")
    for i in range(4):
        assert ask(what=str(i)).ok
        time.sleep(0.02)
    assert len(angel.seen) == 4


def test_a_connection_whose_answers_say_close_is_not_used_again(gateway, quick):
    angel = gateway(lambda conn, nth, path: "then close", headers="Connection: close\r\n")
    assert [ask().json()["data"]["conn"] for _ in range(3)] == [1, 2, 3] and len(angel.seen) == 3


def test_a_slow_answer_is_waited_for_once_and_then_only_new_connections_are_used(gateway, quick):
    angel = gateway(lambda conn, nth, path: "stall" if (conn, nth) == (1, 2) else "answer")
    ask()
    began = time.monotonic()
    with pytest.raises(requests.ReadTimeout):
        ask(timeout=0.3)
    assert 0.25 < time.monotonic() - began < 0.6 and len(angel.seen) == 2, "no second wait on top of the first"
    assert [ask().json()["data"]["conn"] for _ in range(3)] == [2, 3, 4], "Angel may not like open connections: none is used"


def test_the_first_read_on_a_new_connection_fails_as_it_always_did(gateway, quick):
    angel = gateway(lambda *_: "close")
    with pytest.raises(requests.ConnectionError):
        ask()
    assert len(angel.seen) == 1


@pytest.mark.skipif(not hasattr(socket, "TCP_USER_TIMEOUT"), reason="Linux only")
def test_a_connection_nothing_arrives_on_is_given_up_at_once_and_the_read_goes_again(gateway, quick, monkeypatch):
    """The system's own notice (TCP_USER_TIMEOUT) comes as a timeout with a number; a slow answer has none."""
    angel = gateway()
    ask()
    line = quick._lines[0]
    (pool,) = [line.adapter.poolmanager.pools[k] for k in line.adapter.poolmanager.pools.keys()]
    sock = next(c.sock for c in pool.pool.queue if c)
    assert sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT) == 1500, "or it would take the full time limit"
    monkeypatch.setattr(line.adapter, "send", lambda *a, **k: _raise_dead())
    assert ask().json()["data"]["conn"] == 2 and len(angel.seen) == 2


def _raise_dead():
    try:
        raise TimeoutError(errno.ETIMEDOUT, "Connection timed out")
    except TimeoutError as e:
        raise requests.ReadTimeout(e) from e


def test_trouble_at_one_machine_does_not_stay(gateway, quick):
    gateway(lambda conn, nth, path: 503 if (conn, nth) == (1, 2) else "answer")
    answers = [ask() for _ in range(3)]
    assert [a.status_code for a in answers] == [200, 503, 200], "the program is told, as before"
    assert answers[2].json()["data"]["conn"] == 2


@pytest.mark.parametrize(("no", "seen_by_the_program"), [(403, False), (503, False), ("page", False), ("reset", True),
                                                         ("close", True), (408, True)])
def test_when_the_first_second_request_goes_wrong_the_rest_of_the_run_is_as_before(gateway, quick, monkeypatch, notes, no,
                                                                                   seen_by_the_program):
    """Whether the real Angel takes to open connections is found out by one read, at the program's start."""
    now = [1000.0]
    monkeypatch.setattr(meridian_angel.time, "monotonic", lambda: now[0])
    angel = gateway(lambda conn, nth, path: no if nth > 1 else "answer")
    assert [well(ask()), well(ask())] == [True, seen_by_the_program]
    now[0] += 86400
    assert all(well(ask()) for _ in range(6)) and [r["nth"] for r in angel.seen[-6:]] == [1] * 6 and not quick._lines
    assert len(notes()) == 1 and "only new connections until the next start: " in notes()[0]


@pytest.mark.parametrize("no", [503, "reset"])
def test_trouble_later_on_gives_open_connections_a_rest_and_each_time_a_longer_one(gateway, quick, monkeypatch, notes, no):
    now, bad = [1000.0], [False]
    monkeypatch.setattr(meridian_angel.time, "monotonic", lambda: now[0])
    angel = gateway(lambda conn, nth, path: no if bad[0] and nth > 1 else "answer")
    assert ask().ok and ask().ok and len(notes()) == 1 and "share one from here on" in notes()[0]
    for minutes in (10, 20, 40):
        bad[0] = False
        ask()
        bad[0] = True
        assert [well(ask()) for _ in range(3)] == [no == "reset", True, no == "reset"], "two of them on open connections"
        for wait in (0, 5, minutes * 60 - 10):
            now[0] += wait
            assert all(well(ask()) for _ in range(3)) and [r["nth"] for r in angel.seen[-3:]] == [1] * 3
        assert f"only new connections for {minutes} minutes: " in notes()[-1]
        now[0] += 6
    assert len(notes()) == 4


def test_a_connection_angel_closes_after_each_answer_says_nothing_about_open_ones(gateway, quick, notes):
    gateway(lambda *_: "then close")
    for _ in range(4):
        assert ask().ok
        time.sleep(0.02)
    assert not quick._proved and notes() == []


@pytest.mark.parametrize(("form", "connections"), [("chunked", 1), ("gzip", 1), ("old", 6), ("too long", None)])
def test_an_answer_in_any_form_is_read_whole_and_so_is_the_next_one(gateway, quick, form, connections):
    angel = gateway(lambda *_: form)
    said = [ask(what=str(i)).json()["data"] for i in range(6)]
    assert [json.loads(d["asked"])["n"] for d in said] == list("012345") and connections in (None, angel.opened)


def test_a_read_that_was_given_up_leaves_nothing_open(gateway, quick):
    """Its answer may still come, and must not be there for the next one. The program may hold on to the error."""
    gateway(lambda conn, nth, path: "stall" if nth > 1 else "answer")
    ask()
    line = quick._lines[0]
    with pytest.raises(requests.ReadTimeout) as held:
        ask(timeout=0.2)
    assert held and not quick._lines and len(line.adapter.poolmanager.pools) == 0


def test_an_order_without_a_time_limit_is_left_without_one(gateway, quick, monkeypatch):
    """How long a program waits for its order is the program's own decision."""
    monkeypatch.setattr(meridian_angel, "LIMIT_SEC", 0.1)
    angel = gateway(lambda *_: time.sleep(0.4) or "answer")
    assert ask(ORDER, timeout=None).ok and len(angel.orders()) == 1


def test_a_refusal_now_and_then_changes_nothing(gateway, quick):
    """Angel refuses a request that comes too soon, on whatever connection."""
    gateway(lambda conn, nth, path: 403 if nth == 5 else "answer")
    assert [ask().json()["data"]["conn"] for _ in range(20)] == [1] * 5 + [2] * 5 + [3] * 5 + [4] * 5


def test_a_request_without_a_time_limit_gets_one(gateway, quick, monkeypatch):
    """The library asks for a single order's details without any: a program could wait for that answer for ever."""
    monkeypatch.setattr(meridian_angel, "LIMIT_SEC", 0.3)
    gateway(lambda *_: "stall")
    began = time.monotonic()
    with pytest.raises(requests.ReadTimeout):
        ask(SECURE + "order/v1/details/u-1", timeout=None)
    assert time.monotonic() - began < 1


def test_an_idle_or_old_connection_is_not_used(gateway, quick, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(meridian_angel.time, "monotonic", lambda: now[0])
    gateway()
    used = []
    for pause in (0, 29, 29, 5, 31, 1):            # 58 s old after the second; 63 s after the third
        now[0] += pause
        used.append(ask().json()["data"]["conn"])
    assert used == [1, 1, 1, 2, 3, 3]


# ── nothing else changes ────────────────────────────────────────────────────
def test_the_library_sends_the_same_bytes_and_gives_the_program_the_same_answers(gateway, way):
    from SmartApi import SmartConnect

    order = {"variety": "NORMAL", "tradingsymbol": "X", "symboltoken": "1", "transactiontype": "BUY", "exchange": "NFO",
             "ordertype": "MARKET", "producttype": "INTRADAY", "duration": "DAY", "quantity": "65", "ordertag": "t1"}

    def session(quick: bool):
        way(quick)
        angel, api = gateway(), SmartConnect(api_key="k")
        api.access_token = "token"
        said = [api.ltpData("NFO", "X", "1"), api.placeOrderFullResponse(order), api.orderBook(), api.tradeBook(),
                api.individual_order_details("u-1"), api.position(), api.rmsLimit(), api.cancelOrder("1", "STOPLOSS"),
                api.modifyOrder({**order, "orderid": "1"}), api.getMarketData("FULL", {"NFO": ["1"]}),
                api.getCandleData({"exchange": "NSE", "symboltoken": "1", "interval": "ONE_MINUTE"})]
        for one in said:
            one["data"].pop("conn")
        return [(r["head"], r["body"]) for r in angel.seen], said, angel.opened

    (sent, said, opened), (sent_before, said_before, opened_before) = session(True), session(False)
    assert sent == sent_before and said == said_before
    assert (opened, opened_before) == (4, 11), "one for the reads, one for each of the three orders"


def greeting(way, monkeypatch, quick: bool, url: str) -> list:
    """What the first message of a new connection says, but for what is drawn at random each time."""
    way(quick)
    door, said = socket.create_server(("127.0.0.1", 0)), b""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", door.getsockname())])
    caller = threading.Thread(target=lambda: pytest.raises(requests.RequestException, ask, url))
    caller.start()
    door.settimeout(10)
    line, _ = door.accept()
    line.settimeout(10)
    while len(said) < 5 or len(said) < 5 + int.from_bytes(said[3:5]):
        said += line.recv(65536)
    line.close()
    caller.join()
    door.close()
    at, parts = 5 + 4 + 2 + 32, [said[:3], said[5:6], said[9:11]]       # record, kind, version; 32 random bytes left out
    for size, keep in ((1, False), (2, True), (1, True)):               # session number, ciphers, compression
        n = int.from_bytes(said[at:at + size])
        parts.append(said[at + size:at + size + n] if keep else n)
        at += size + n
    at += 2
    while at < len(said):                                               # extensions, in their order
        kind, n = int.from_bytes(said[at:at + 2]), int.from_bytes(said[at + 2:at + 4])
        parts.append((kind, n if kind == 51 else said[at + 4:at + 4 + n]))      # 51: a key, new each time
        at += 4 + n
    return parts


@pytest.mark.parametrize("url", [READ, ORDER])
def test_a_new_connection_introduces_itself_as_the_library_does(gateway, way, monkeypatch, url):
    """A gateway may turn away a caller by how it greets: Angel must see the one it has always seen."""
    before, now = greeting(way, monkeypatch, False, url), greeting(way, monkeypatch, True, url)
    assert now == before and HOST.encode() in dict(p for p in now if isinstance(p, tuple))[0]


@pytest.mark.parametrize("url", [READ, ORDER])
@pytest.mark.parametrize("certificate", ["another name", "expired", "unknown"])
def test_a_false_certificate_is_refused_and_nothing_is_sent(gateway, quick, certificate, url):
    angel = gateway(certificate=certificate)
    with pytest.raises(requests.exceptions.SSLError):
        ask(url)
    assert angel.seen == []


def test_what_all_threads_share_is_never_changed_after_its_first_use(gateway, quick, monkeypatch):
    """OpenSSL frees and replaces a value that another thread may be reading at that moment: at worst the program ends.
    urllib3 sets it for each connection, so with one certificate list for all of them it must not get through."""
    gateway()
    ask()
    changed = []

    class Watched(ssl.SSLContext):
        def __setattr__(self, name, value):
            changed.append(name)

        def __getattribute__(self, name):
            if name.startswith(("set_", "load_")):
                changed.append(name)
            return super().__getattribute__(name)

    (shared,) = quick._contexts.values()
    shared.context.__class__ = Watched
    for url in (ORDER, READ, ORDER):
        assert ask(url).ok
    quick._lines.clear()
    assert ask().ok and changed == []
    for name, value in (("verify_mode", ssl.CERT_NONE), ("check_hostname", False)):
        with pytest.raises(ValueError, match="fixed"):
            setattr(shared, name, value)


def test_without_a_list_of_certificates_the_error_is_the_usual_one(gateway, way, monkeypatch):
    gateway()
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", "/no/such/list.pem")
    said = []
    for quick in (True, False):
        way(quick)
        with pytest.raises(OSError, match="invalid path") as e:
            ask()
        said.append(str(e.value))
    assert said[0] == said[1]


def test_what_angel_sets_as_a_cookie_does_not_come_back(gateway, quick):
    angel = gateway(headers="Set-Cookie: node=7; Path=/\r\n")
    for url in (READ, READ, ORDER, READ):
        ask(url)
    assert not [r for r in angel.seen if b"ookie" in r["head"]]


def test_other_addresses_and_other_transports_are_left_alone(quick):
    class Own(requests.adapters.HTTPAdapter):
        pass

    with requests.Session() as s:
        assert type(s.get_adapter("https://margincalculator.angelone.in/x.json")) is requests.adapters.HTTPAdapter
        assert type(s.get_adapter(f"https://{HOST}.example.com/")) is requests.adapters.HTTPAdapter
        assert s.get_adapter(READ) is quick
        s.mount("https://", Own())
        assert type(s.get_adapter(READ)) is Own, "a program that brings its own keeps it"


def test_a_proxy_is_used_as_before(gateway, quick, monkeypatch):
    gateway()
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    with pytest.raises(requests.exceptions.ProxyError):
        ask()


# ── many at once ────────────────────────────────────────────────────────────
def test_threads_never_get_each_others_answers_and_no_order_goes_twice(gateway, quick, monkeypatch):
    """Eight threads, reads and orders mixed, on a gateway that closes, cuts and resets at random moments, and now and
    then just as the next request is on its way. The rests are short here, or the trouble would end the sharing."""
    monkeypatch.setattr(meridian_angel, "GROWS", 1)
    quick._proved, quick._pause = True, 0.002
    chance = random.Random(7)

    def plan(conn, nth, path):
        what = chance.choices(["answer", "then close", "close", "reset", "cut", chance.uniform(0, 0.003)], [70, 5, 5, 5, 5, 10])[0]
        return what if nth > 1 or path.endswith("Order") else "answer"

    angel = gateway(plan)
    wrong, lost = [], Counter()

    def work(n: int):
        for i in range(60):
            url, me = (ORDER if i % 4 == 0 else READ), f"{n}-{i}"
            try:
                if json.loads(ask(url, me).json()["data"]["asked"])["n"] != me:
                    wrong.append(me)
            except requests.RequestException:
                lost[url] += 1

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert wrong == [] and lost[READ] == 0, "every read was answered, with its own answer"
    times = Counter(r["body"] for r in angel.orders())
    assert len(times) == 120 and set(times.values()) == {1}, "every order arrived exactly once"
    assert angel.opened < 120 + 200, "and the reads shared connections"


def test_a_process_split_in_two_does_not_share_a_connection(certs):
    """fork: the child must open its own. Run apart, because a test process has threads."""
    code = f"""
import os, socket, sys
sys.path[:0] = [{str(FOLDER)!r}, {str(FOLDER.parent)!r}]
import requests, meridian_angel
from tests.angel_gateway import Gateway
from tests.test_angel_line import ask
angel = Gateway({certs["angel"]!r})
socket.getaddrinfo = lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", angel.port))]
meridian_angel.install()
first = ask().json()["data"]["conn"]
child = os.fork()
if child == 0:
    os._exit(ask().json()["data"]["conn"])
print(first, os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]), ask().json()["data"]["conn"])
"""
    r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], capture_output=True, text=True, timeout=60,
                       env={"PATH": "/usr/bin:/bin", "REQUESTS_CA_BUNDLE": certs["trusted"]})
    assert r.stdout.split() == ["1", "2", "1"], r.stdout + r.stderr[-800:]


# ── on the desk ─────────────────────────────────────────────────────────────
PROGRAM = '''
import json, os, signal, socket, sys, time
def look_up(host, *_, **__):
    if host != "apiconnect.angelone.in":
        raise socket.gaierror(-2, "no such name in this test")
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", int(os.environ["GATEWAY_PORT"])))]
socket.getaddrinfo = look_up
from SmartApi import SmartConnect
api = SmartConnect(api_key="k")
api.access_token = "t"
order = {"tradingsymbol": "X", "transactiontype": "BUY"}
said = [api.ltpData("NFO", "X", "1"), api.orderBook(), api.placeOrderFullResponse(order), api.position(),
        api.placeOrderFullResponse(order), api.cancelOrder("1", "NORMAL"), api.ltpData("NFO", "X", "1")]
json.dump([d["data"]["conn"] for d in said], open("said.tmp", "w"))
os.replace("said.tmp", "said.json")
print("up", flush=True)
while True:
    time.sleep(0.05)
'''
SHARED, APART = [1, 1, 2, 1, 3, 4, 1], [1, 2, 3, 4, 5, 6, 7]


def on_the_desk(db, folder, monkeypatch, angel, mode, setting):
    from app.config import settings
    from app.supervisor import Supervisor

    monkeypatch.setenv("GATEWAY_PORT", str(angel.port))
    monkeypatch.setattr(settings, "angel_line", setting)
    db.upsert_algo("og", "Og")
    sup = Supervisor(db, "og")
    sup.pidfile, sup.outfile, sup.program_path = folder / "engine.pid", folder / "engine.out", folder / "og.py"
    sup.desired_mode = lambda: mode
    sup.program_path.write_text(PROGRAM)
    try:
        assert sup.start()["ok"]
        until = time.time() + 30
        while not (folder / "said.json").exists() and time.time() < until:
            time.sleep(0.02)
        said = [e["message"] for e in db.events(limit=20) if e["message"].startswith("engine started")]
        return json.loads((folder / "said.json").read_text()), said[0], sup.outfile.read_text()
    finally:
        sup.stop()


@pytest.mark.parametrize(("setting", "mode", "conns"), [("paper", "paper", SHARED), ("paper", "live", APART),
                                                        ("on", "live", SHARED), ("off", "paper", APART)])
def test_the_desk_gives_it_to_the_programs_the_setting_names(tmp_db, tmp_path, monkeypatch, gateway, setting, mode, conns):
    """The program is as its author wrote it: Angel's own library, and nothing about connections."""
    used, line, _ = on_the_desk(tmp_db, tmp_path, monkeypatch, gateway(), mode, setting)
    assert used == conns and ("quick line to Angel" in line) is (conns is SHARED) is (tmp_path / "angel_line.log").exists()


def test_a_program_starts_and_trades_the_usual_way_when_the_file_is_broken(tmp_db, tmp_path, monkeypatch, gateway):
    from app import child_env

    broken = tmp_path / "angel_line"
    broken.mkdir()
    (broken / "sitecustomize.py").write_text((FOLDER / "sitecustomize.py").read_text())
    (broken / "meridian_angel.py").write_text("raise RuntimeError('broken')\n")
    monkeypatch.setattr(child_env, "ANGEL_LINE", broken)
    used, _, printed = on_the_desk(tmp_db, tmp_path, monkeypatch, gateway(), "paper", "on")
    assert used == APART and "broken" not in printed, "and says nothing: its first line means it hears a Stop"


def test_old_packages_that_do_not_notice_a_cut_answer_are_left_alone():
    code = f"import sys; sys.path.insert(0, {str(FOLDER)!r}); import urllib3; urllib3.__version__ = '1.26.20'; import meridian_angel"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert r.returncode and "needs urllib3 2" in r.stderr


@pytest.mark.parametrize(("value", "meant"), [("", "on"), ("on", "on"), ("ON ", "on"), ("1", "on"), ("off", "off"),
                                              ("0", "off"), ("paper", "paper"), (" Paper", "paper"), ("of", "off")])
def test_every_program_has_it_unless_the_setting_says_otherwise(monkeypatch, value, meant):
    from app.config import Settings

    monkeypatch.setenv("MERIDIAN_ANGEL_LINE", value)
    assert Settings().angel_line == meant


def test_the_gate_and_the_path_a_program_had_are_left_alone():
    from app import child_env

    assert "PYTHONPATH" not in child_env.for_gate({"PATH": "/bin"})
    assert child_env.with_angel_line({"PYTHONPATH": "/x"}, Path("/p"))["PYTHONPATH"].split(":") == [str(FOLDER), "/x"]


@pytest.mark.parametrize(("plan", "headers", "says"), [
    ("answer", "", "Angel keeps a connection open: yes; still open after 0 s unused: yes"),
    ("then close", "", "Angel keeps a connection open: NO\n"),
    ("minds a second", "", "NOT THE SAME ANSWERS: [200] on new connections, [200, 403] on an open one"),
    ("then close", "Connection: close\r\n", "Angel keeps a connection open: NO\n")])
def test_the_speed_check_times_the_three_ways_without_a_login(gateway, monkeypatch, capsys, plan, headers, says):
    import importlib.util

    spec = importlib.util.spec_from_file_location("angel_speed", FOLDER.parent / "scripts" / "angel_speed.py")
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    monkeypatch.setattr(check, "WAIT", 0.0)
    monkeypatch.setattr(check.time, "sleep", lambda _: None if plan != "then close" else threading.Event().wait(0.02))
    angel = gateway(lambda conn, nth, path: plan if plan != "minds a second" else 403 if nth > 1 else "answer", headers=headers)
    assert check.main() == 0
    said = capsys.readouterr().out
    assert says in said and said.count(" ms, of which") == 3
    assert {(r["method"], r["path"]) for r in angel.seen} == {("GET", "/")} and len(angel.seen) <= 18
    assert not any(b"Authorization" in r["head"] or b"X-PrivateKey" in r["head"] for r in angel.seen)
