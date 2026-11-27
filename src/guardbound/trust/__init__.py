"""Guardbound trusted-execution boundary.

``ipc``       Windows named-pipe transport with a kernel DACL and HMAC client auth.
``service``   Fixed operations only: evidence validation, offline qualification,
              and a refusal-only provider adapter.
``client``    Narrow authenticated client; it cannot construct a provider client.
"""
