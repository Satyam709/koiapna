"""Who is calling. API Gateway's Cognito authorizer has already verified the token;
the claims arrive in ``requestContext.authorizer.claims``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from garmahat_contracts.enums import Role
from garmahat_contracts.errors import ErrorCode

from .errors import ApiError

# The strongest group wins when a user is in several.
_PRECEDENCE = (Role.admin, Role.coordinator, Role.org, Role.volunteer, Role.citizen)


@dataclass(frozen=True)
class Caller:
    subject: str | None
    roles: frozenset[Role]
    org_id: str | None = None
    volunteer_id: str | None = None
    display_name: str | None = None

    @property
    def role(self) -> Role:
        return next((r for r in _PRECEDENCE if r in self.roles), Role.public)

    @property
    def is_coordinator(self) -> bool:
        return bool(self.roles & {Role.coordinator, Role.admin})


PUBLIC = Caller(subject=None, roles=frozenset())


def caller_from(event: Mapping[str, Any]) -> Caller:
    authorizer = (event.get("requestContext") or {}).get("authorizer") or {}
    claims = authorizer.get("claims") or {}
    if not claims:
        return PUBLIC
    groups = re.split(r"[\s,\[\]]+", str(claims.get("cognito:groups", "")))
    return Caller(
        subject=claims.get("sub"),
        roles=frozenset(Role(g) for g in groups if g in Role.__members__ and g != Role.public),
        org_id=claims.get("custom:org_id") or None,
        volunteer_id=claims.get("custom:volunteer_id") or None,
        display_name=claims.get("name") or None,
    )


def require(caller: Caller, roles: tuple[Role, ...]) -> None:
    """``roles`` empty means public. Admins may do anything."""
    if not roles:
        return
    if caller.subject is None:
        raise ApiError(ErrorCode.UNAUTHORIZED, "Please sign in.")
    if not caller.roles & {*roles, Role.admin}:
        raise ApiError(ErrorCode.FORBIDDEN, "Your account can't do this.")


def require_volunteer(caller: Caller, volunteer_id: str) -> None:
    """A volunteer acts only as themselves."""
    if not caller.is_coordinator and caller.volunteer_id != volunteer_id:
        raise ApiError(ErrorCode.FORBIDDEN, "You can only act as yourself.")


def require_org(caller: Caller, org_id: str | None) -> None:
    """Org accounts only touch their own org's records."""
    if not caller.is_coordinator and (org_id is None or caller.org_id != org_id):
        raise ApiError(ErrorCode.FORBIDDEN, "This belongs to another organisation.")
