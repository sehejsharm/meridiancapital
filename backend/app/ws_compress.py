"""The live feed's compression, sized for what it carries.

uvicorn gives every WebSocket its own compressor of 256 KB and more, made when a dashboard connects and thrown away
when it leaves. The feed's messages are a few KB of figures: a window of 4 KB makes them just as small (a minute of an
open dashboard: 71 KB, sent as 9.4 KB with either) in a tenth of the memory. The big ones, freed with every dashboard
that left, broke up the process's memory: it grew by 0.8 MB a minute for as long as it was watched (23 Dec 2026), most
of all on the Python of Ubuntu 26.04 (3.14.4), which is slow to notice what nobody uses any more. These are the sizes the
websockets library uses itself when nothing else is asked for.
"""

from __future__ import annotations

import functools

WINDOW_BITS = 12
MEMORY_LEVEL = 5


def use_small_windows() -> None:
    """For every WebSocket this process accepts from now on."""
    from uvicorn.protocols.websockets import websockets_impl
    from websockets.extensions.permessage_deflate import ServerPerMessageDeflateFactory

    websockets_impl.ServerPerMessageDeflateFactory = functools.partial(
        ServerPerMessageDeflateFactory, server_max_window_bits=WINDOW_BITS, client_max_window_bits=WINDOW_BITS,
        compress_settings={"memLevel": MEMORY_LEVEL})
