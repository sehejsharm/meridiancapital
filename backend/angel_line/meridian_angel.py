"""A trading program's requests to Angel, without the set-up that Angel's library repeats for every one.

smartapi-python opens a new connection for each request and reads the whole list of trusted certificates again to check
it: three trips to Angel and about 15 ms of processor time before a single byte of the request is sent, several times
that on a small server. The desk loads this file into the programs it starts (app/child_env.py, sitecustomize.py). They
need no change and see nothing of it: same requests, same answers, same errors, same time limits (a read sent without
any gets one: LIMIT_SEC).

Two kinds of request, told apart by their address:

* **A read** (price, order list, trades, positions, funds, candles) goes over a connection that stays open. When Angel
  turns out to have closed it, the same read goes once more over a new one, so the program sees an answer either way.
* **Everything else, orders and logins first of all,** goes over a new connection of its own, as it always did. It is sent
  once, never again, and what goes wrong with it reaches the program as before. An order on a connection that Angel has
  just closed would be an order whose answer never came. All it saves is reading the certificate list again.

Nothing here runs by itself: no thread, no timer, no request the program did not make.
"""

from __future__ import annotations

import errno
import os
import socket
import threading
import time

import requests
import urllib3
from requests.adapters import BaseAdapter, HTTPAdapter
from requests.certs import where
from requests.utils import select_proxy
from urllib3.util.ssl_ import ALPN_PROTOCOLS, create_urllib3_context

if int(urllib3.__version__.split(".")[0]) < 2:
    raise ImportError("needs urllib3 2: version 1 takes an answer that was cut off for a whole one")

ANGEL = "https://apiconnect.angelone.in/"

IDLE_SEC = 30.0         # a connection unused for longer is not used again: front ends close theirs after 60 s and more
AGE_SEC = 60.0          # and none lives longer, so that a program is never tied to one sick machine at Angel
KEEP = 4                # unused ones held at the same time
DEAD_MS = 1500          # nothing of a request arrived at the other end in this time: the connection is dead, not slow
TROUBLE = 2             # reads in a row that went wrong on open connections, and went right on none in between
REST_SEC = 600.0        # after that, or after one without an answer: only new connections for this long
LIMIT_SEC = 7.0         # for a read without a time limit: the library sends one such, for a single order's details

_SECURE = "/rest/secure/angelbroking/"
READS = frozenset(_SECURE + p for p in (
    "order/v1/getLtpData", "order/v1/getOrderBook", "order/v1/getTradeBook", "order/v1/getPosition", "order/v1/searchScrip",
    "market/v1/quote", "historical/v1/getCandleData", "historical/v1/getOIData", "user/v1/getRMS", "user/v1/getProfile",
    "portfolio/v1/getHolding", "portfolio/v1/getAllHolding", "brokerage/v1/estimateCharges", "margin/v1/batch"))
ONE_ORDER = _SECURE + "order/v1/details/"      # followed by the order's own number


def is_read(path_url: str) -> bool:
    """Whether asking twice changes nothing at Angel. What is not known to be a read is not one."""
    path = path_url.partition("?")[0]
    return path in READS or path.startswith(ONE_ORDER)


def _slow(e: BaseException | None) -> bool:
    """Whether Angel has the request and gave no answer in time. False when the connection was closed or dead: then
    Angel never had it. The system reports a dead one (DEAD_MS) as a timeout too, but with a number."""
    slow = False
    while e is not None:
        if getattr(e, "errno", None) == errno.ETIMEDOUT:
            return False
        slow = slow or isinstance(e, (TimeoutError, requests.Timeout, urllib3.exceptions.TimeoutError))
        e = e.__cause__ or e.__context__
    return slow


def _good(answer) -> bool:
    """Angel itself answered. Its gateway says no with an error status, or with a page made for a browser."""
    return answer.status_code == 200 and "html" not in answer.headers.get("Content-Type", "").lower()


class _Shared:
    """The certificate list in memory, for all of a program's connections and threads at once. Python allows that only
    while nobody changes it, and urllib3 sets the same two values again for every connection: here they stop. A value
    that differs is refused, so nothing can switch the checking off."""

    def __init__(self, context):
        context.set_alpn_protocols(ALPN_PROTOCOLS)
        vars(self)["context"] = context

    def __getattr__(self, name):
        return getattr(self.context, name)

    def __setattr__(self, name, value):
        if getattr(self.context, name) != value:
            raise ValueError(f"{name} is fixed for every connection to Angel")

    def set_alpn_protocols(self, protocols):
        """Done once, above."""


class _Checked(HTTPAdapter):
    """One connection. Angel's certificate is checked in full, against a list that is in memory already."""

    def __init__(self, context, options=None):
        self.context, self._options = context, options
        super().__init__(pool_connections=1, pool_maxsize=1)

    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = self.context
        if self._options:
            kwargs["socket_options"] = self._options
        super().init_poolmanager(*args, **kwargs)

    def cert_verify(self, conn, url, verify, cert):
        conn.cert_reqs = "CERT_REQUIRED"
        conn.ca_certs = conn.ca_cert_dir = None        # it is in the context; naming it here would read it again


class _Line:
    """A connection that stays open between reads."""

    def __init__(self, context):
        dead = getattr(socket, "TCP_USER_TIMEOUT", None)
        self.adapter = _Checked(context, [(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1),
                                          *([(socket.IPPROTO_TCP, dead, DEAD_MS)] if dead else [])])
        self.opened = self.last = time.monotonic()

    def fresh(self, now: float) -> bool:
        return now - self.last < IDLE_SEC and now - self.opened < AGE_SEC

    def ask(self, request, timeout):
        """The answer, read to its end. Whatever stops that closes the connection: a late answer must never be taken
        for the next request's."""
        try:
            answer = self.adapter.send(request, timeout=timeout)
            _ = answer.content
        except BaseException:
            self.adapter.close()
            raise
        self.last = time.monotonic()
        return answer


class Angel(BaseAdapter):
    """Takes the place of the requests package's own transport, for Angel's address only."""

    def __init__(self):
        super().__init__()
        self.forget()

    def forget(self) -> None:
        self._lock = threading.Lock()
        self._contexts: dict = {}
        self._lines: list[_Line] = []
        self._rest_until, self._trouble = 0.0, 0

    close = forget

    def _context(self, verify):
        """The list of trusted certificates, read once per run: the one the requests package would use."""
        place = verify if isinstance(verify, str) else where()
        with self._lock:
            if place not in self._contexts:
                context = create_urllib3_context()       # certificate required, name checked
                context.load_verify_locations(**{"capath" if os.path.isdir(place) else "cafile": place})
                self._contexts[place] = _Shared(context)
            return self._contexts[place]

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        usual = stream or cert or not verify or select_proxy(request.url, proxies or {})
        if not usual:
            try:
                context = self._context(verify)
            except Exception:       # no usable list: the usual way says so in its own words
                usual = True
        if usual:
            return HTTPAdapter().send(request, stream=stream, timeout=timeout, verify=verify, cert=cert, proxies=proxies)
        return self._read(request, timeout, context) if is_read(request.path_url) else self._once(request, timeout, context)

    def _once(self, request, timeout, context):
        adapter = _Checked(context)
        try:
            answer = adapter.send(request, timeout=timeout)
            _ = answer.content
            return answer
        finally:
            adapter.close()

    def _read(self, request, timeout, context):
        timeout = LIMIT_SEC if timeout is None else timeout
        line = self._take(context)
        if line is not None:
            answer = None
            try:
                answer = line.ask(request, timeout)
            except requests.RequestException as e:
                if _slow(e):                         # asking again would not help, and would double the wait
                    self._rest()
                    raise
            self._trouble = 0 if answer is not None and _good(answer) else self._trouble + 1
            if self._trouble >= TROUBLE:             # perhaps Angel, or something on the way, minds open connections
                self._rest()
            if answer is not None and answer.status_code != 408:
                return self._keep(line, answer)
            line.adapter.close()                     # 408: "you were silent too long", sent just before it closes
        line = _Line(context)
        return self._keep(line, line.ask(request, timeout))

    def _rest(self) -> None:
        self._rest_until, self._trouble = time.monotonic() + REST_SEC, 0

    def _take(self, context) -> _Line | None:
        """An open connection that is young enough and was used lately, now this request's alone."""
        now = time.monotonic()
        with self._lock:
            keep = [x for x in self._lines if x.fresh(now)] if now >= self._rest_until else []
            old = [x for x in self._lines if x not in keep]
            line = next((x for x in reversed(keep) if x.adapter.context is context), None)
            self._lines = [x for x in keep if x is not line]
        for x in old:
            x.adapter.close()
        return line

    def _keep(self, line: _Line, answer):
        """The answer; its connection stays open for the next read, unless Angel had trouble answering: the trouble may
        be that one machine's, and a new connection can find another."""
        if _good(answer):
            with self._lock:
                if len(self._lines) < KEEP:
                    self._lines.append(line)
                    return answer
        line.adapter.close()
        return answer


def install() -> Angel:
    """From here on, requests to Angel made with the requests package go through this file. A program that brings a
    transport of its own keeps it."""
    usual, ours = requests.Session.get_adapter, Angel()

    def get_adapter(self, url):
        theirs = usual(self, url)
        plain = type(theirs) is HTTPAdapter and theirs.max_retries.total == 0
        return ours if plain and url.lower().startswith(ANGEL) else theirs

    requests.Session.get_adapter = get_adapter
    os.register_at_fork(after_in_child=ours.forget)       # two processes must never write into one connection
    return ours
