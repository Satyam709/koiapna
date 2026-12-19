"""Health, identity, sites and stock."""

from __future__ import annotations

from garmahat_contracts.api import Health, Me
from garmahat_contracts.enums import SiteKind
from garmahat_contracts.models import Org, Site, StockLine, Volunteer

from .. import __version__, config, deps
from .http import caller, query, query_as, route


@route("GET", "/health")
def health() -> Health:
    return Health(status="ok", stage=config.stage(), version=__version__)


@route("GET", "/me", roles=("citizen", "org", "volunteer", "coordinator", "admin"))
def me() -> Me:
    who = caller()
    repo = deps.get().repo
    name = who.display_name
    if name is None and who.volunteer_id:
        volunteer = repo.find(Volunteer, who.volunteer_id)
        name = volunteer.display_name if volunteer else None
    if name is None and who.org_id:
        org = repo.find(Org, who.org_id)
        name = org.name if org else None
    return Me(role=who.role, org_id=who.org_id, volunteer_id=who.volunteer_id, display_name=name)


@route("GET", "/sites")
def list_sites() -> list[Site]:
    kind: SiteKind | None = query_as("kind", SiteKind, None)
    return [s for s in deps.get().repo.scan(Site) if kind is None or s.kind is kind]


@route("GET", "/sites/{site_id}")
def get_site(site_id: str) -> Site:
    return deps.get().repo.get(Site, site_id)


@route("GET", "/stock", roles=("org", "volunteer", "coordinator"))
def list_stock() -> list[StockLine]:
    repo = deps.get().repo
    site_id = query("site_id")
    return repo.query(StockLine, eq=("site_id", site_id)) if site_id else repo.scan(StockLine)
