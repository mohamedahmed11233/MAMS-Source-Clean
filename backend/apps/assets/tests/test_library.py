import json
from datetime import datetime
from datetime import timezone as dt_timezone
from time import perf_counter
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.assets.models import Asset, Category, Tag
from apps.projects.models import ProjectVersion

pytestmark = pytest.mark.django_db


def ids(response):
    assert response.status_code == 200, response.data
    return [item["id"] for item in response.data["results"]]


@pytest.mark.parametrize(
    "query", ["رحلة", "ceremony", "ORANGE", '"orange ceremony"', "orange OR absent", "IMG_12"]
)
def test_postgresql_fulltext_and_filename_fragments(editor, viewer_client, query):
    asset = Asset.objects.create(
        original_filename="IMG_1234.jpg",
        notes="رحلة orange ceremony",
        media_type="image",
        uploaded_by=editor,
    )
    assert ids(viewer_client.get("/api/assets/", {"q": query, "ordering": "relevance"})) == [
        asset.pk
    ]


@pytest.mark.parametrize("kind,model", [("tag", Tag), ("category", Category)])
def test_labels_search_scope_and_immediate_reclassification(
    viewer_client, admin_client, asset, kind, model
):
    label = model.objects.create(name="مناسبة احتفال", is_sensitive=True)
    relation = asset.tags if kind == "tag" else asset.categories
    relation.add(label)
    for filters in ({"q": "احتفال"}, {kind: "احتفال"}, {f"{kind}_id": label.pk}):
        assert ids(viewer_client.get("/api/assets/", filters)) == []
        assert ids(admin_client.get("/api/assets/", filters)) == [asset.pk]
    assert not viewer_client.get("/api/library/options/", {"kind": kind}).data["results"]
    detail = viewer_client.get(f"/api/assets/{asset.pk}/").data
    assert detail[f"{kind}_labels"] == []
    label.is_sensitive = False
    label.save()
    assert ids(viewer_client.get("/api/assets/", {"q": "احتفال"})) == [asset.pk]


def test_private_assets_never_leak_in_search_facets_or_related(
    viewer_client, asset, private_asset, administrator
):
    label = Tag.objects.create(name="Visible label")
    asset.tags.add(label)
    private_asset.tags.add(label)
    private_label = Category.objects.create(name="Only used privately")
    private_asset.categories.add(private_label)
    assert ids(viewer_client.get("/api/assets/", {"q": private_asset.original_filename})) == []
    assert viewer_client.get(f"/api/assets/{private_asset.pk}/").status_code == 404
    assert viewer_client.get(f"/api/assets/{private_asset.pk}/related/").status_code == 404
    assert ids(viewer_client.get(f"/api/assets/{asset.pk}/related/")) == []
    assert viewer_client.get("/api/library/options/", {"kind": "category"}).data["count"] == 0
    assert (
        viewer_client.get(
            "/api/library/options/", {"kind": "uploader", "q": administrator.username}
        ).data["count"]
        == 0
    )


@pytest.mark.parametrize("path", ["direct", "occurrence", "version", "final", "output"])
def test_all_project_association_paths_and_details(
    viewer_client, asset, recurring, occurrence, editor, path
):
    version = ProjectVersion.objects.create(
        project=recurring, occurrence=occurrence, number=1, created_by=editor
    )
    if path == "direct":
        recurring.assets.add(asset)
    if path == "occurrence":
        occurrence.assets.add(asset)
    if path == "version":
        version.assets.add(asset)
    if path == "final":
        occurrence.final_asset = asset
        occurrence.save()
    if path == "output":
        version.output_asset = asset
        version.save()
    assert ids(viewer_client.get("/api/assets/", {"project": recurring.pk})) == [asset.pk]
    assert ids(viewer_client.get("/api/assets/", {"project_type": "recurring_occasion"})) == [
        asset.pk
    ]
    detail = viewer_client.get(f"/api/assets/{asset.pk}/")
    assert [item["id"] for item in detail.data["projects"]] == [recurring.pk]
    assert detail["Cache-Control"] == "private, no-store"


def test_private_project_relationship_cannot_be_discovered(
    viewer_client, admin_client, asset, private_project, editor
):
    private_project.assets.add(asset)
    other = Asset.objects.create(
        original_filename="public-but-context-private.jpg", media_type="image", uploaded_by=editor
    )
    private_project.assets.add(other)
    assert ids(viewer_client.get("/api/assets/", {"project": private_project.pk})) == []
    assert ids(viewer_client.get("/api/assets/", {"project": 987654321})) == []
    assert viewer_client.get(f"/api/assets/{asset.pk}/").data["projects"] == []
    assert ids(viewer_client.get(f"/api/assets/{asset.pk}/related/")) == []
    assert set(ids(admin_client.get(f"/api/assets/{asset.pk}/related/"))) == {other.pk}
    assert not viewer_client.get("/api/library/options/", {"kind": "project"}).data["results"]


def test_related_contexts_do_not_require_matching_checksums(viewer_client, asset, project, editor):
    project.assets.add(asset)
    other = Asset.objects.create(
        original_filename="another.png", media_type="image", uploaded_by=editor
    )
    project.assets.add(other)
    assert ids(viewer_client.get(f"/api/assets/{asset.pk}/related/")) == [other.pk]
    assert Asset.objects.get(pk=asset.pk).checksum == ""


@pytest.mark.parametrize("relation,model", [("tags", Tag), ("categories", Category)])
def test_shared_taxonomy_related_assets_recheck_classification(
    viewer_client, asset, editor, relation, model
):
    other = Asset.objects.create(
        original_filename="shared-context.jpg", media_type="image", uploaded_by=editor
    )
    label = model.objects.create(name="Shared context")
    getattr(asset, relation).add(label)
    getattr(other, relation).add(label)
    assert ids(viewer_client.get(f"/api/assets/{asset.pk}/related/")) == [other.pk]
    label.is_sensitive = True
    label.save()
    assert ids(viewer_client.get(f"/api/assets/{asset.pk}/related/")) == []


def test_filters_are_intersected_without_duplicate_rows(viewer_client, asset, project, editor):
    tag = Tag.objects.create(name="Office")
    category = Category.objects.create(name="Events")
    asset.tags.add(tag)
    asset.categories.add(category)
    project.assets.add(asset)
    filters = {
        "q": "Office",
        "filename": "source",
        "tag_id": tag.pk,
        "category_id": category.pk,
        "project": project.pk,
        "project_type": "ongoing",
        "media_type": "image",
        "uploaded_by": editor.pk,
        "uploader": "phase3-editor",
    }
    assert ids(viewer_client.get("/api/assets/", filters)) == [asset.pk]
    assert ids(viewer_client.get("/api/assets/", {**filters, "media_type": "video"})) == []
    editor.first_name = "مصور"
    editor.last_name = "القسم"
    editor.save()
    assert ids(viewer_client.get("/api/assets/", {"q": '"مصور القسم"'})) == [asset.pk]
    assert ids(viewer_client.get("/api/assets/", {"uploader": "مصور"})) == [asset.pk]


@pytest.mark.parametrize("field", ["capture_date", "uploaded_at", "created_at"])
def test_inclusive_dates_use_cairo_day_boundaries_and_exclude_unknown(viewer_client, editor, field):
    matching = Asset.objects.create(
        original_filename="inside.jpg", media_type="image", uploaded_by=editor
    )
    outside = Asset.objects.create(
        original_filename="outside.jpg", media_type="image", uploaded_by=editor
    )
    Asset.objects.filter(pk=matching.pk).update(
        **{field: datetime(2026, 11, 25, 23, 59, 59, tzinfo=ZoneInfo("Africa/Cairo"))}
    )
    Asset.objects.filter(pk=outside.pk).update(
        **{field: datetime(2026, 11, 25, 22, 0, tzinfo=dt_timezone.utc)}
    )
    assert ids(
        viewer_client.get(
            "/api/assets/",
            {"date_field": field, "date_from": "2026-11-25", "date_to": "2026-11-25"},
        )
    ) == [matching.pk]


@pytest.mark.parametrize(
    "filters",
    [
        {"q": "x" * 201},
        {"date_from": "bad"},
        {"date_from": "2026-12-01", "date_to": "2026-11-01"},
        {"date_to": "9999-12-31"},
        {"project": -1},
        {"tag_id": "oops"},
        {"uploaded_by": "9" * 50},
        {"page_size": 101},
        {"page_size": 0},
        {"ordering": "storage_key"},
        {"media_type": "other"},
        {"date_field": "notes"},
    ],
)
def test_invalid_filters_return_400(viewer_client, filters):
    assert viewer_client.get("/api/assets/", filters).status_code == 400


def test_pagination_is_stable_and_joins_never_duplicate(
    viewer_client, asset, recurring, occurrence, editor
):
    recurring.assets.add(asset)
    occurrence.assets.add(asset)
    version = ProjectVersion.objects.create(
        project=recurring, occurrence=occurrence, number=1, created_by=editor
    )
    version.assets.add(asset)
    other = Asset.objects.create(
        original_filename="source.jpg", media_type="image", uploaded_by=editor
    )
    recurring.assets.add(other)
    Asset.objects.filter(pk=other.pk).update(created_at=asset.created_at)
    page1 = viewer_client.get("/api/assets/", {"project": recurring.pk, "page_size": 1})
    page2 = viewer_client.get("/api/assets/", {"project": recurring.pk, "page_size": 1, "page": 2})
    assert page1.data["count"] == page2.data["count"] == 2
    assert ids(page1) == [other.pk] and ids(page2) == [asset.pk]
    assert page1.data["next"] and page2.data["previous"]


def test_facets_are_searchable_paginated_and_do_not_expose_secrets(viewer_client, asset):
    for name in ("Alpha", "Beta"):
        asset.tags.add(Tag.objects.create(name=name))
    first = viewer_client.get("/api/library/options/", {"kind": "tag", "page_size": 1})
    assert first.data["count"] == 2 and first.data["next"]
    assert first["Cache-Control"] == "private, no-store"
    assert viewer_client.get("/api/library/options/", {"kind": "unknown"}).status_code == 400
    assert (
        viewer_client.get("/api/library/options/", {"kind": "tag", "q": "Beta"}).data["count"] == 1
    )
    assert viewer_client.get("/api/library/options/", {"page_size": 101}).status_code == 400
    payload = json.dumps(viewer_client.get(f"/api/assets/{asset.pk}/").data)
    for forbidden in ("storage_key", "thumbnail_key", "checksum", "password", "email"):
        assert forbidden not in payload


def test_library_requires_authentication_and_viewer_cannot_write(viewer_client, asset):
    anonymous = APIClient()
    for url in ("/api/assets/", "/api/library/options/", f"/api/assets/{asset.pk}/related/"):
        assert anonymous.get(url).status_code == 403
    assert viewer_client.patch(f"/api/assets/{asset.pk}/", {"notes": "forged"}).status_code == 403


def test_500_asset_search_query_budget_and_local_timing(viewer_client, editor, project, capsys):
    assets = Asset.objects.bulk_create(
        [
            Asset(
                original_filename=f"office-{number:04}.jpg",
                media_type="image",
                uploaded_by=editor,
                notes="اجتماع office ceremony",
            )
            for number in range(500)
        ]
    )
    tags = [Tag.objects.create(name=f"Office {number}") for number in range(3)]
    Asset.tags.through.objects.bulk_create(
        [Asset.tags.through(asset_id=asset.pk, tag_id=tag.pk) for asset in assets for tag in tags]
    )
    project.assets.add(*assets)
    timings = []
    for filters in (
        {"page_size": 100},
        {"q": "اجتماع", "ordering": "relevance", "page_size": 100},
        {"project": project.pk, "q": "Office", "page_size": 100},
    ):
        started = perf_counter()
        with CaptureQueriesContext(connection) as queries:
            response = viewer_client.get("/api/assets/", filters)
        elapsed = perf_counter() - started
        assert response.status_code == 200, response.data
        assert response.data["count"] == 500 and len(response.data["results"]) == 100
        assert len(queries) == 7  # Four library queries, two cached ACL queries and request audit.
        assert elapsed < 3
        timings.append(round(elapsed, 4))
    with capsys.disabled():
        print(f"\nPHASE8_LOCAL_500_ASSET_SECONDS={timings}; QUERIES_PER_REQUEST=7")
    with connection.cursor() as cursor:
        cursor.execute("SELECT indexdef FROM pg_indexes WHERE indexname = 'asset_search_gin'")
        assert "USING gin" in cursor.fetchone()[0]
