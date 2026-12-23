"""Give a test subprocess its own machine name and login shell.

A Hub client declares ``(kind, name, host, repo)``. Setting
``LUX_TEST_HOSTNAME`` before Python starts makes the daemon and the menu helper
it spawns declare that host, which is what an instance id in the identity does:
the new instance is a different Hub client from the one it replaces.

Setting ``LUX_TEST_NO_FRIENDLY`` makes the terminal daemon declare no friendly
name, as the releases before that field did.

Setting ``LUX_TEST_SHELL`` makes the account's login shell, as the daemon reads
it from the password database, that program, so a terminal the daemon opens runs
no startup file of the user's. Its home directory is the process's own
``HOME``, the rig's sandbox, never the account's real one.

This module is found as ``sitecustomize`` through ``PYTHONPATH``, which is put
first, so it replaces any other ``sitecustomize`` on the path (a virtualenv's or
the platform's) for the processes the rig starts with either setting.
"""

import os
import pwd
import socket

_HOSTNAME = os.environ.get("LUX_TEST_HOSTNAME", "")
_SHELL = os.environ.get("LUX_TEST_SHELL", "")
_HOME = os.environ.get("HOME", "")
_UNNAMED = bool(os.environ.get("LUX_TEST_NO_FRIENDLY", ""))
if _HOSTNAME:
    socket.gethostname = lambda: _HOSTNAME
if _SHELL:
    _real_getpwuid = pwd.getpwuid

    def _getpwuid(uid: int) -> pwd.struct_passwd:
        entry = _real_getpwuid(uid)
        return pwd.struct_passwd(
            (
                entry.pw_name,
                entry.pw_passwd,
                entry.pw_uid,
                entry.pw_gid,
                entry.pw_gecos,
                _HOME or entry.pw_dir,
                _SHELL,
            )
        )

    pwd.getpwuid = _getpwuid

if _UNNAMED:
    # The terminal daemon of a release that declared no friendly name.
    from punt_lux.wire.model import client_identity

    _constant = "_TERMINAL_DAEMON_FRIENDLY"  # a str constant there; None clears it
    setattr(client_identity, _constant, None)
