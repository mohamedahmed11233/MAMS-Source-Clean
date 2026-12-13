import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from rest_framework.test import APIClient

from apps.assets.models import Asset, Category, Tag

pytestmark = pytest.mark.django_db


def test_asset_reusable_taxonomy_and_metadata(asset):
    category = Category.objects.create(name="Source")
    tag = Tag.objects.create(name="Intro")
    asset.categories.add(category)
    asset.tags.add(tag)
    assert list(asset.tags.all()) == [tag]
    assert list(category.assets.all()) == [asset]
    assert asset.size_bytes is None and not asset.storage_key


@pytest.mark.parametrize(
    "filename", ["", "  ", "../photo.jpg", "C:\\NAS\\photo.jpg", "a/b.jpg", "a\n.jpg", ".", ".."]
)
def test_asset_filename_validation(editor, filename):
    with pytest.raises(ValidationError):
        Asset.objects.create(original_filename=filename, media_type="image", uploaded_by=editor)


@pytest.mark.parametrize(
    "values",
    [
        {"media_type": "invalid"},
        {"size_bytes": -1},
        {"width": 10},
        {"width": 0, "height": 20},
        {"duration_seconds": -1},
        {"checksum": "not-sha256"},
        {"storage_key": "/private/nas/file.jpg"},
        {"storage_key": "../outside.jpg"},
    ],
)
def test_asset_model_rejects_invalid_metadata(asset, values):
    for key, value in values.items():
        setattr(asset, key, value)
    with pytest.raises(ValidationError):
        asset.save()


def test_asset_dimension_constraint_protects_bulk_updates(asset):
    with pytest.raises(IntegrityError), transaction.atomic():
        Asset.objects.filter(pk=asset.pk).update(width=20, height=None)


def test_checksum_equality_does_not_enforce_unique_or_delete(editor):
    for name in ["first.jpg", "second.jpg"]:
        Asset.objects.create(
            original_filename=name, media_type="image", uploaded_by=editor, checksum="a" * 64
        )
    assert Asset.objects.filter(checksum="a" * 64).count() == 2


@pytest.mark.parametrize("model", [Category, Tag])
def test_taxonomy_case_insensitive_unique_and_nonblank(model):
    first = model.objects.create(name=" Intro ")
    assert first.name == "Intro"
    with pytest.raises(ValidationError):
        model.objects.create(name="intro")
    with pytest.raises(ValidationError):
        model.objects.create(name="   ")


@pytest.mark.parametrize(
    "role,expected", [("administrator", 201), ("editor", 403), ("viewer", 403)]
)
@pytest.mark.parametrize("endpoint", ["tags", "categories"])
def test_taxonomy_writes_admin_only(editor, role, expected, endpoint):
    editor.role = role
    editor.save()
    client = APIClient()
    client.force_authenticate(editor)
    assert (
        client.post(f"/api/{endpoint}/", {"name": "Approved classification"}).status_code
        == expected
    )


def test_metadata_api_creates_and_updates_with_server_provenance(editor_client, editor):
    category = Category.objects.create(name="Source")
    tag = Tag.objects.create(name="Logo")
    response = editor_client.post(
        "/api/assets/",
        {
            "original_filename": "شعار.png",
            "media_type": "image",
            "category_ids": [category.pk],
            "tag_ids": [tag.pk],
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    data = response.json()
    assert data["uploaded_by"] == editor.pk
    assert data["tags"] == [tag.pk] and data["categories"] == [category.pk]
    assert data["uploaded_at"] is None and data["size_bytes"] is None
    assert "storage_key" not in data and "checksum" not in data
    result = editor_client.patch(f"/api/assets/{data['id']}/", {"notes": "Updated note"})
    assert result.status_code == 200 and result.json()["notes"] == "Updated note"


@pytest.mark.parametrize(
    "field,value",
    [
        ("storage_key", "nas/private.jpg"),
        ("thumbnail_key", "x"),
        ("checksum", "a" * 64),
        ("size_bytes", 100),
        ("uploaded_by", 123),
        ("width", 100),
    ],
)
def test_api_rejects_forged_media_fields(editor_client, field, value):
    response = editor_client.post(
        "/api/assets/",
        {"original_filename": "safe.jpg", "media_type": "image", field: value},
        format="json",
    )
    assert response.status_code == 400


def test_metadata_validation_transaction_does_not_leave_partial_row(editor_client):
    response = editor_client.post(
        "/api/assets/",
        {"original_filename": "safe.jpg", "media_type": "image", "tag_ids": [999999]},
        format="json",
    )
    assert response.status_code == 400
    assert not Asset.objects.exists()


def test_viewer_read_only_and_anonymous_denied(viewer_client, asset):
    assert viewer_client.get("/api/assets/").status_code == 200
    assert viewer_client.patch(f"/api/assets/{asset.pk}/", {"notes": "bad"}).status_code == 403
    assert viewer_client.post("/api/assets/", {}).status_code == 403
    assert APIClient().get("/api/assets/").status_code == 403
    assert viewer_client.delete(f"/api/assets/{asset.pk}/").status_code == 403


def test_private_assets_hidden_in_counts_details_and_related_fields(
    editor_client, admin_client, asset, private_asset
):
    public_tag = Tag.objects.create(name="Public tag")
    private_tag = Tag.objects.create(name="Restricted tag", is_sensitive=True)
    asset.tags.add(public_tag, private_tag)
    assert editor_client.get("/api/assets/").json()["count"] == 1
    assert editor_client.get(f"/api/assets/{private_asset.pk}/").status_code == 404
    assert admin_client.get("/api/assets/").json()["count"] == 2
    response = editor_client.get(f"/api/assets/{asset.pk}/").json()
    assert response["tags"] == [public_tag.pk]
    assert editor_client.get("/api/tags/").json()["count"] == 1
    assert editor_client.get(f"/api/tags/{private_tag.pk}/").status_code == 404
    assert (
        editor_client.patch(
            f"/api/assets/{asset.pk}/", {"tag_ids": [private_tag.pk]}, format="json"
        ).status_code
        == 400
    )
    assert (
        editor_client.patch(f"/api/assets/{asset.pk}/", {"tag_ids": []}, format="json").status_code
        == 200
    )
    assert asset.tags.filter(pk=private_tag.pk).exists()


def test_editor_cannot_create_sensitive_records(editor_client):
    assert (
        editor_client.post(
            "/api/assets/",
            {"original_filename": "x.jpg", "media_type": "image", "is_sensitive": True},
        ).status_code
        == 400
    )


def test_uploader_fk_protected_from_cascade_deletion(asset, editor):
    with pytest.raises(ProtectedError):
        editor.delete()
