"""A question to a model on this computer that can be taken back. Its server answers one after the other, so a question that is out of date has to hang up at once:
the one that counts is waiting behind it. httpx only lets go when something arrives, and before the first word nothing does."""
from __future__ import annotations

import selectors
import socket
import time
from collections.abc import Callable, Iterator

import h11
import httpx


class TakenBack(Exception):
    """Nobody wants the answer any more."""


def ask(question: httpx.Request, patience: float, over: Callable[[], bool]) -> Iterator[bytes]:
    """The lines of the answer as they come, with at most `patience` seconds before each. As soon as `over` says so, it hangs up. Other trouble comes as httpx's errors."""
    talk, url, rest = h11.Connection(h11.CLIENT), question.url, b""
    body = question.read()
    if over():
        raise TakenBack
    try:
        with socket.create_connection((url.host, url.port), timeout=2) as line, selectors.DefaultSelector() as ready:
            ready.register(line, selectors.EVENT_READ)
            line.settimeout(max(2, patience))
            line.sendall(b"".join(talk.send(e) or b"" for e in (h11.Request(method=question.method, target=url.raw_path, headers=question.headers.raw), h11.Data(data=body), h11.EndOfMessage())))
            end = time.monotonic() + patience
            while type(event := talk.next_event()) is not h11.EndOfMessage:
                if event is h11.NEED_DATA:
                    while not over() and not ready.select(0.01):
                        if time.monotonic() > end:
                            raise httpx.ReadTimeout("It takes too long")
                    if over():
                        raise TakenBack
                    talk.receive_data(line.recv(65536))
                elif isinstance(event, h11.Response) and event.status_code >= 300:
                    raise httpx.HTTPStatusError(str(event.status_code), request=question, response=httpx.Response(event.status_code))
                elif isinstance(event, h11.Data):
                    *rows, rest = (rest + event.data).split(b"\n")
                    for row in rows:
                        yield row
                        end = time.monotonic() + patience
            if rest:
                yield rest
    except h11.ProtocolError as e:
        raise httpx.RemoteProtocolError(str(e)) from None
    except OSError as e:
        raise httpx.ConnectError(str(e)) from None
