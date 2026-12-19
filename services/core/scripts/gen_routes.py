"""Write every registered endpoint into template.yaml, with its authorizer.

``python scripts/gen_routes.py`` rewrites the block; ``--check`` only verifies it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from garmahat_core.api import app  # noqa: F401  (registers the routes)
from garmahat_core.api.http import ROUTES

TEMPLATE = Path(__file__).resolve().parent.parent / "template.yaml"
START, END = "        # routes:start", "        # routes:end"


def event_name(method: str, path: str) -> str:
    words = path.replace("{", "by-").replace("}", "").replace("_", "-").replace("/", "-").split("-")
    return method.capitalize() + "".join(w.capitalize() for w in words if w)


def block() -> str:
    lines = []
    for r in ROUTES:
        auth = "Auth: { Authorizer: Cognito }" if r.roles else "Auth: { Authorizer: NONE }"
        lines.append(f"        {event_name(r.method, r.path)}:")
        lines.append("          Type: Api")
        lines.append(f'          Properties: {{ RestApiId: !Ref Api, Method: {r.method}, Path: "{r.path}", {auth} }}')
    return "\n".join(lines)


def render(text: str) -> str:
    head, rest = text.split(START, 1)
    marker, rest = rest.split("\n", 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}{marker}\n{block()}\n{END}{tail}"


def main() -> int:
    text = TEMPLATE.read_text()
    fresh = render(text)
    if "--check" in sys.argv:
        if fresh != text:
            print("template.yaml routes are stale: run `make -C services/core routes`")
            return 1
        return 0
    TEMPLATE.write_text(fresh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
