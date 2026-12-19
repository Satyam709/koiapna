"""Garmahat shared contracts: models, API bodies, AI Lambda I/O, events, rules.

Import from the submodules, e.g. ``from garmahat_contracts.models import Task``.
The modules are:

- ``models``   domain records (Org, Site, StockLine, Need, Item, FoodLot, Case, Task, Volunteer, ...)
- ``api``      REST request/response bodies that are not domain records
- ``ai``       AI Lambda inputs and outputs, and ``ai_cache_key``
- ``events``   ``Event``, ``EventType``, payload models, CloudWatch metric names
- ``errors``   ``ErrorCode``, the error body, HTTP status per code
- ``rules``    spec numbers, task and item state machines, night window
- ``enums``    every enum
- ``ids``      id and item-code generation
- ``fixtures`` the fixture manifest and loaders
"""

__version__ = "0.1.0"
