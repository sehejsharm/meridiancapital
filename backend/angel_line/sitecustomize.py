"""Python runs this file by itself when it starts. The desk puts this folder on the path of the programs it starts
(app/child_env.py), so that their requests to Angel go the quicker way of meridian_angel.py.

Whatever is wrong here, the program starts, and its requests go as Angel's library sends them. Nothing is printed then:
the desk takes a program's first line for "it hears a Stop now" (app/supervisor.py). install.sh tries this file at every
update and says when it does not load."""

import contextlib

with contextlib.suppress(Exception):
    import meridian_angel

    meridian_angel.install()
