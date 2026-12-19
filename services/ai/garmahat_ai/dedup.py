"""AI-3 merging duplicate street reports.

find_duplicate(request) -> DedupResponse
  1. candidates: OPEN cases within 150 m and 45 min (hard limits: never merged outside them),
     read from the Cases table through its ``by_gh7`` index (the cell and its 8 neighbours);
  2. embed the blurred photo (embeddings.py: Gemini now, Titan later) and store it in S3 Vectors;
  3. compare with the candidates' stored vectors; merge / possible / none by provider thresholds.
Without vectors (provider off or failing) distance and time alone give "possible", never
"merge": a wrong merge hides a person, so precision beats recall.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol

from garmahat_contracts.ai import DedupRequest, DedupResponse
from garmahat_contracts.enums import CaseStatus, DedupVerdict
from garmahat_contracts.geo import geohash_encode, geohash_neighbors, haversine_m
from garmahat_contracts.rules import DEDUP_RADIUS_M, DEDUP_WINDOW_MINUTES

from .embeddings import Embedding, EmbeddingUnavailable, cosine, embed_image

WINDOW = timedelta(minutes=DEDUP_WINDOW_MINUTES)
CLOSED = {CaseStatus.closed.value, CaseStatus.merged.value}


@dataclass(frozen=True)
class CaseRef:
    case_id: str
    lat: float
    lng: float
    at: datetime


class CaseSource(Protocol):
    def open_cases_near(self, lat: float, lng: float, since: datetime) -> Iterable[CaseRef]: ...


class VectorStore(Protocol):
    def put(self, emb: Embedding, key: str, metadata: dict[str, Any]) -> None: ...
    def get(self, emb: Embedding, keys: list[str]) -> dict[str, list[float]]: ...


def candidates(req: DedupRequest, source: CaseSource) -> list[tuple[CaseRef, float]]:
    """Open cases within the hard limits, nearest first, with their distance in metres."""
    out = []
    for c in source.open_cases_near(req.lat, req.lng, req.at - WINDOW):
        if c.case_id == req.case_id or abs(req.at - c.at) > WINDOW:
            continue
        d = haversine_m(req.lat, req.lng, c.lat, c.lng)
        if d <= DEDUP_RADIUS_M:
            out.append((c, d))
    return sorted(out, key=lambda x: x[1])


def find_duplicate(
    req: DedupRequest,
    *,
    source: CaseSource,
    image: bytes | None,
    vectors: VectorStore | None,
    embed: Any = embed_image,
) -> DedupResponse:
    near = candidates(req, source)

    emb: Embedding | None = None
    if image is not None and vectors is not None:
        try:
            emb = embed(image)
            vectors.put(emb, req.case_id, {"lat": req.lat, "lng": req.lng, "at": req.at.isoformat()})
        except (EmbeddingUnavailable, Exception):  # vectors are an improvement, never a blocker
            emb = None

    if not near:
        return DedupResponse(match_case_id=None, similarity=0.0, verdict=DedupVerdict.none)

    nearest = near[0][0].case_id
    if emb is None or vectors is None:
        return DedupResponse(match_case_id=nearest, similarity=0.0, verdict=DedupVerdict.possible)

    try:
        stored = vectors.get(emb, [c.case_id for c, _ in near])
    except Exception:
        stored = {}
    scored = [(c, cosine(emb.vector, stored[c.case_id])) for c, _ in near if c.case_id in stored]
    if not scored:
        return DedupResponse(match_case_id=nearest, similarity=0.0, verdict=DedupVerdict.possible)
    best, sim = max(scored, key=lambda x: x[1])
    sim = min(1.0, max(0.0, sim))
    merge_at, possible_at = emb.thresholds
    if sim >= merge_at:
        verdict = DedupVerdict.merge
    elif sim >= possible_at:
        verdict = DedupVerdict.possible
    else:
        verdict = DedupVerdict.none
    return DedupResponse(
        match_case_id=best.case_id if verdict is not DedupVerdict.none else None,
        similarity=round(sim, 4),
        verdict=verdict,
    )


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    return value


class DynamoCases:
    """Reads open cases from the shared Cases table (layout: core's db.TABLES, GSI ``by_gh7``)."""

    def __init__(self, table: Any) -> None:
        self.table = table  # boto3 DynamoDB Table resource

    def open_cases_near(self, lat: float, lng: float, since: datetime) -> Iterable[CaseRef]:
        from boto3.dynamodb.conditions import Key

        cell = geohash_encode(lat, lng, 7)
        since_iso = since.isoformat().replace("+00:00", "Z")
        for gh in [cell, *geohash_neighbors(cell)]:
            kwargs: dict[str, Any] = {
                "IndexName": "by_gh7",
                "KeyConditionExpression": Key("gh7").eq(gh) & Key("reported_at").gte(since_iso),
            }
            while True:
                page = self.table.query(**kwargs)
                for row in page.get("Items", []):
                    if row.get("status") in CLOSED:
                        continue
                    yield CaseRef(
                        case_id=str(row["case_id"]),
                        lat=_plain(row["lat"]),
                        lng=_plain(row["lng"]),
                        at=datetime.fromisoformat(str(row["reported_at"]).replace("Z", "+00:00")),
                    )
                if "LastEvaluatedKey" not in page:
                    break
                kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]


class S3VectorStore:
    """Amazon S3 Vectors: one index per provider and dimension (cases-gemini-768, ...)."""

    def __init__(self, client: Any, bucket: str) -> None:
        self.client, self.bucket = client, bucket
        self._ready: set[str] = set()

    def _ensure(self, emb: Embedding) -> str:
        name = emb.index_name
        if name in self._ready:
            return name
        try:
            self.client.create_index(
                vectorBucketName=self.bucket,
                indexName=name,
                dataType="float32",
                dimension=len(emb.vector),
                distanceMetric="cosine",
            )
        except Exception as exc:
            if "Conflict" not in type(exc).__name__ and "already exists" not in str(exc):
                raise
        self._ready.add(name)
        return name

    def put(self, emb: Embedding, key: str, metadata: dict[str, Any]) -> None:
        self.client.put_vectors(
            vectorBucketName=self.bucket,
            indexName=self._ensure(emb),
            vectors=[{"key": key, "data": {"float32": emb.vector}, "metadata": metadata}],
        )

    def get(self, emb: Embedding, keys: list[str]) -> dict[str, list[float]]:
        if not keys:
            return {}
        resp = self.client.get_vectors(
            vectorBucketName=self.bucket, indexName=self._ensure(emb), keys=keys, returnData=True
        )
        return {v["key"]: list(v["data"]["float32"]) for v in resp.get("vectors", [])}
