"""Give a test subprocess its own machine name, so its Hub identity differs.

A Hub client declares ``(kind, name, host, repo)``. Setting
``LUX_TEST_HOSTNAME`` before Python starts makes the daemon and the menu helper
it spawns declare that host, which is what an instance id in the identity does:
the new instance is a different Hub client from the one it replaces.

This module is found as ``sitecustomize`` through ``PYTHONPATH``, which is put
first, so it replaces any other ``sitecustomize`` on the path (a virtualenv's or
the platform's) for the processes the rig starts with a hostname.
"""

import os
import socket

_HOSTNAME = os.environ.get("LUX_TEST_HOSTNAME", "")
if _HOSTNAME:
    socket.gethostname = lambda: _HOSTNAME
