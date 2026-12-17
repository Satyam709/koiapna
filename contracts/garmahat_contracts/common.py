"""Shared building blocks: base model, UTC datetimes, id types, coordinates.

Conventions (frozen with the contracts):
- JSON field names are snake_case, exactly the Python attribute names.
- Every datetime is timezone-aware and normalised to UTC. It serialises as
  ISO-8601 with a ``Z`` suffix, e.g. ``2026-12-17T17:30:00Z``. The UI converts
  to IST (``Asia/Kolkata``) for display only.
- Generated ids are ``<prefix>_<ULID>``. Seed and fixture ids are readable and
  stable, e.g. ``sit_shelter_01``. Both match the same pattern.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints


class ContractModel(BaseModel):
    """Base for every contract model: unknown fields are rejected."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        # Response schemas list defaulted fields as required: the server always sends them.
        json_schema_serialization_defaults_required=True,
    )


def _to_utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


UtcDateTime = Annotated[AwareDatetime, AfterValidator(_to_utc)]
"""A timezone-aware datetime, stored and returned in UTC."""


ID_BODY = r"[0-9A-Za-z_]{2,40}"
"""What follows the prefix: a ULID (generated) or a readable seed id."""

OrgId = Annotated[str, StringConstraints(pattern=r"^org_[0-9A-Za-z_]{2,40}$")]
SiteId = Annotated[str, StringConstraints(pattern=r"^sit_[0-9A-Za-z_]{2,40}$")]
NeedId = Annotated[str, StringConstraints(pattern=r"^ned_[0-9A-Za-z_]{2,40}$")]
OfferId = Annotated[str, StringConstraints(pattern=r"^ofr_[0-9A-Za-z_]{2,40}$")]
TaskId = Annotated[str, StringConstraints(pattern=r"^tsk_[0-9A-Za-z_]{2,40}$")]
CaseId = Annotated[str, StringConstraints(pattern=r"^cas_[0-9A-Za-z_]{2,40}$")]
VolunteerId = Annotated[str, StringConstraints(pattern=r"^vol_[0-9A-Za-z_]{2,40}$")]
CheckId = Annotated[str, StringConstraints(pattern=r"^chk_[0-9A-Za-z_]{2,40}$")]
DraftId = Annotated[str, StringConstraints(pattern=r"^drf_[0-9A-Za-z_]{2,40}$")]
DonorRef = Annotated[str, StringConstraints(pattern=r"^dnr_[0-9A-Za-z_]{2,40}$")]
BundleId = Annotated[str, StringConstraints(pattern=r"^bnd_[0-9A-Za-z_]{2,40}$")]
EventId = Annotated[str, StringConstraints(pattern=r"^evt_[0-9A-Za-z_]{2,40}$")]
ReplayId = Annotated[str, StringConstraints(pattern=r"^rpl_[0-9A-Za-z_]{2,40}$")]

ItemCode = Annotated[str, StringConstraints(pattern=r"^GM-[A-Z0-9]{4}$")]
"""Human-readable item code printed on the QR label, e.g. ``GM-7K3P``."""

Lat = Annotated[float, Field(ge=-90, le=90)]
Lng = Annotated[float, Field(ge=-180, le=180)]
Geohash = Annotated[str, StringConstraints(pattern=r"^[0-9b-hjkmnp-z]{1,12}$")]
S3Key = Annotated[str, StringConstraints(min_length=1, max_length=1024)]
NonEmptyStr = Annotated[str, StringConstraints(min_length=1, max_length=500)]
ShortText = Annotated[str, StringConstraints(max_length=500)]
