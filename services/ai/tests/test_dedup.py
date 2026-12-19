from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import boto3
import pytest
from garmahat_contracts import fixtures
from garmahat_contracts.ai import DedupRequest, DedupResponse
from garmahat_contracts.enums import DedupVerdict
from garmahat_contracts.geo import geohash_encode
from moto import mock_aws

from garmahat_ai import handlers
from garmahat_ai.dedup import CaseRef, DynamoCases, S3VectorStore, find_duplicate
from garmahat_ai.embeddings import DIMENSIONS, Embedding, EmbeddingUnavailable, index_name

REQ = DedupRequest.model_validate(fixtures.load_raw("ai_dedup_request.json"))  # cas_03 at 20:11Z
NORTH_100M = REQ.lat + 100 / 111_320
NORTH_200M = REQ.lat + 200 / 111_320


class Source:
    def __init__(self, *cases: CaseRef) -> None:
        self.cases = list(cases)

    def open_cases_near(self, lat: float, lng: float, since: datetime) -> Iterable[CaseRef]:
        return self.cases


class Vectors:
    def __init__(self, stored: dict[str, list[float]] | None = None) -> None:
        self.stored = dict(stored or {})
        self.puts: list[str] = []

    def put(self, emb: Embedding, key: str, metadata: dict[str, Any]) -> None:
        self.puts.append(key)
        self.stored[key] = emb.vector

    def get(self, index: str, keys: list[str]) -> dict[str, list[float]]:
        return {k: self.stored[k] for k in keys if k in self.stored}


def case(cid: str, lat: float = NORTH_100M, minutes_before: int = 10) -> CaseRef:
    return CaseRef(cid, lat, REQ.lng, REQ.at - timedelta(minutes=minutes_before))


def run(
    *cases: CaseRef, vec: list[float] | None = None, stored: dict[str, list[float]] | None = None
) -> tuple[DedupResponse, Vectors]:
    vectors = Vectors(stored)
    resp = find_duplicate(
        REQ,
        source=Source(*cases),
        image=b"blurred" if vec else None,
        vectors=vectors if vec else None,
        embed=(lambda _img: Embedding(vec, "titan")) if vec else None,  # titan: merge 0.85, possible 0.70
    )
    return resp, vectors


def test_outside_150m_never_merged() -> None:
    resp, _ = run(case("cas_01", lat=NORTH_200M), vec=[1.0, 0.0], stored={"cas_01": [1.0, 0.0]})
    assert resp == DedupResponse.model_validate(fixtures.load_raw("ai_dedup_none.json"))


def test_after_45min_never_merged() -> None:
    resp, _ = run(case("cas_01", minutes_before=46), vec=[1.0, 0.0], stored={"cas_01": [1.0, 0.0]})
    assert resp.verdict is DedupVerdict.none


def test_vectors_unavailable_falls_back_to_possible() -> None:
    resp, _ = run(case("cas_01"))
    assert resp.verdict is DedupVerdict.possible and resp.match_case_id == "cas_01" and resp.similarity == 0.0


def test_identical_photo_merges_and_vector_is_stored() -> None:
    resp, vectors = run(case("cas_01"), vec=[1.0, 0.0], stored={"cas_01": [1.0, 0.0]})
    assert resp.verdict is DedupVerdict.merge and resp.match_case_id == "cas_01" and resp.similarity == 1.0
    assert vectors.puts == ["cas_03"]


def test_middling_similarity_is_possible_and_low_is_none() -> None:
    resp, _ = run(case("cas_01"), vec=[0.8, 0.6], stored={"cas_01": [1.0, 0.0]})
    assert resp.verdict is DedupVerdict.possible
    resp, _ = run(case("cas_01"), vec=[0.5, 0.866], stored={"cas_01": [1.0, 0.0]})
    assert resp.verdict is DedupVerdict.none and resp.match_case_id is None


def test_negative_cosine_is_clamped_to_contract_range() -> None:
    resp, _ = run(case("cas_01"), vec=[-1.0, 0.0], stored={"cas_01": [1.0, 0.0]})
    assert resp.similarity == 0.0 and resp.verdict is DedupVerdict.none


def test_embedding_failure_never_blocks() -> None:
    def broken(_img: bytes) -> Embedding:
        raise EmbeddingUnavailable("429")

    resp = find_duplicate(REQ, source=Source(case("cas_01")), image=b"x", vectors=Vectors(), embed=broken)
    assert resp.verdict is DedupVerdict.possible


def test_own_case_is_not_a_candidate() -> None:
    resp, _ = run(CaseRef("cas_03", REQ.lat, REQ.lng, REQ.at))
    assert resp.verdict is DedupVerdict.none


# ---------------------------------------------------------------- neighbours that were never embedded
def backfill_run(photos: dict[str, list[float]], *cases: CaseRef) -> tuple[DedupResponse, Vectors, list[str]]:
    """``photos`` maps a media key to the vector its photo embeds to. Ours is ``media/new.jpg``."""
    vectors, loaded = Vectors(), []

    def load(key: str) -> bytes:
        loaded.append(key)
        return key.encode()

    resp = find_duplicate(
        REQ,
        source=Source(*cases),
        image=b"media/new.jpg",
        vectors=vectors,
        embed=lambda img: Embedding(photos[img.decode()], "titan"),
        load_image=load,
    )
    return resp, vectors, loaded


def photo_case(cid: str, metres: float = 10) -> CaseRef:
    return CaseRef(cid, REQ.lat + metres / 111_320, REQ.lng, REQ.at - timedelta(minutes=5), f"media/{cid}.jpg")


def test_second_report_merges_into_a_first_one_that_has_no_vector() -> None:
    resp, vectors, _ = backfill_run({"media/new.jpg": [1.0, 0.0], "media/cas_01.jpg": [1.0, 0.0]}, photo_case("cas_01"))
    assert resp.verdict is DedupVerdict.merge and resp.match_case_id == "cas_01"
    assert sorted(vectors.stored) == ["cas_01", "cas_03"]  # both are there for the next report


def test_descriptions_alone_never_merge() -> None:
    """Gemini embeds a description: similar-looking people score as high as the same photo."""
    resp = find_duplicate(
        REQ,
        source=Source(case("cas_01")),
        image=b"x",
        vectors=Vectors({"cas_01": [1.0, 0.0]}),
        embed=lambda _img: Embedding([1.0, 0.0], "gemini"),
    )
    assert resp.verdict is DedupVerdict.possible and resp.similarity == 1.0


def test_a_different_person_nearby_is_not_merged_after_backfill() -> None:
    resp, _, _ = backfill_run({"media/new.jpg": [1.0, 0.0], "media/cas_01.jpg": [0.0, 1.0]}, photo_case("cas_01"))
    assert resp.verdict is DedupVerdict.none


def test_unreadable_neighbour_photo_stays_possible() -> None:
    resp, _, _ = backfill_run({"media/new.jpg": [1.0, 0.0]}, photo_case("cas_01"))  # its embed raises
    assert resp.verdict is DedupVerdict.possible and resp.match_case_id == "cas_01"


def test_backfill_is_limited_to_the_nearest_three() -> None:
    photos = {f"media/cas_1{i}.jpg": [0.0, 1.0] for i in range(5)} | {"media/new.jpg": [1.0, 0.0]}
    _, _, loaded = backfill_run(photos, *(photo_case(f"cas_1{i}", metres=100 - 10 * i) for i in range(5)))
    assert sorted(loaded) == ["media/cas_12.jpg", "media/cas_13.jpg", "media/cas_14.jpg"]


def test_index_name_matches_the_embedding(monkeypatch: pytest.MonkeyPatch) -> None:
    for provider in ("gemini", "titan"):
        monkeypatch.setenv("EMBED_PROVIDER", provider)
        assert index_name() == Embedding([0.0] * DIMENSIONS[provider], provider).index_name


# ---------------------------------------------------------------- the Cases table, as core stores it
@pytest.fixture
def cases_table(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    for k, v in {
        "AWS_DEFAULT_REGION": "ap-southeast-2",
        "AWS_ACCESS_KEY_ID": "t",
        "AWS_SECRET_ACCESS_KEY": "t",
    }.items():
        monkeypatch.setenv(k, v)
    with mock_aws():
        t = boto3.resource("dynamodb").create_table(
            TableName="garmahat-test-cases",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[{"AttributeName": "case_id", "KeyType": "HASH"}],
            AttributeDefinitions=[
                {"AttributeName": n, "AttributeType": "S"} for n in ("case_id", "gh7", "reported_at")
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "by_gh7",
                    "KeySchema": [
                        {"AttributeName": "gh7", "KeyType": "HASH"},
                        {"AttributeName": "reported_at", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )
        yield t


def put_case(table: Any, cid: str, lat: float, lng: float, at: datetime, status: str = "outreach_dispatched") -> None:
    gh = geohash_encode(lat, lng, 9)
    table.put_item(
        Item={"case_id": cid, "lat": Decimal(str(lat)), "lng": Decimal(str(lng)), "geohash": gh, "gh7": gh[:7],
              "status": status, "reported_at": at.astimezone(UTC).isoformat().replace("+00:00", "Z")}
    )  # fmt: skip


def test_dynamo_source_finds_open_neighbours(cases_table: Any) -> None:
    put_case(cases_table, "cas_01", NORTH_100M, REQ.lng, REQ.at - timedelta(minutes=10))
    put_case(cases_table, "cas_02", REQ.lat, REQ.lng, REQ.at - timedelta(minutes=5), status="closed")
    put_case(cases_table, "cas_04", REQ.lat, REQ.lng, REQ.at - timedelta(hours=2))  # too old for the query
    found = {
        c.case_id for c in DynamoCases(cases_table).open_cases_near(REQ.lat, REQ.lng, REQ.at - timedelta(minutes=45))
    }
    assert found == {"cas_01"}


def test_dedup_handler_end_to_end(cases_table: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    put_case(cases_table, "cas_01", NORTH_100M, REQ.lng, REQ.at - timedelta(minutes=10))
    monkeypatch.setenv("TABLE_CASES", "garmahat-test-cases")
    monkeypatch.setenv("EMBED_PROVIDER", "none")
    monkeypatch.delenv("AI_MODE", raising=False)
    out = DedupResponse.model_validate(handlers.dedup(fixtures.load_raw("ai_dedup_request.json"), None))
    assert out.verdict is DedupVerdict.possible and out.match_case_id == "cas_01"


class S3VFake:
    def __init__(self) -> None:
        self.indexes: dict[str, dict[str, Any]] = {}
        self.data: dict[str, list[float]] = {}

    def create_index(self, **kw: Any) -> None:
        if kw["indexName"] in self.indexes:
            raise RuntimeError("ConflictException: already exists")
        self.indexes[kw["indexName"]] = kw

    def put_vectors(self, **kw: Any) -> None:
        for v in kw["vectors"]:
            self.data[v["key"]] = v["data"]["float32"]

    def get_vectors(self, **kw: Any) -> dict[str, Any]:
        return {"vectors": [{"key": k, "data": {"float32": self.data[k]}} for k in kw["keys"] if k in self.data]}


def test_s3_vector_store_round_trip_and_index_per_provider() -> None:
    fake = S3VFake()
    emb = Embedding([0.6, 0.8], "gemini")
    S3VectorStore(fake, "vec").put(emb, "cas_01", {})
    assert S3VectorStore(fake, "vec").get(emb.index_name, ["cas_01", "cas_x"]) == {"cas_01": [0.6, 0.8]}
    assert fake.indexes["cases-gemini-2"]["distanceMetric"] == "cosine"
