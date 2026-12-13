import hashlib
from unittest.mock import patch

import pytest
from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.assets.models import Asset
from apps.projects.models import Delivery, ProjectVersion, VersionReview, WorkflowActivity
from apps.projects.services import create_version
from apps.projects.workflow_services import review_version, submit_version

pytestmark = pytest.mark.django_db


@pytest.fixture
def output_factory(settings, tmp_path, editor):
    settings.MEDIA_ROOT = tmp_path
    counter = 0

    def create(*, sensitive=False):
        nonlocal counter
        counter += 1
        content = f"workflow-test-original-{counter}".encode()
        key = f"output-{counter}.mp4"
        (tmp_path / key).write_bytes(content)
        return Asset.objects.create(
            original_filename=key,
            media_type="video",
            uploaded_by=editor,
            storage_key=key,
            checksum=hashlib.sha256(content).hexdigest(),
            size_bytes=len(content),
            is_sensitive=sensitive,
        )

    return create


@pytest.fixture
def version(project, editor, output_factory):
    return create_version(
        data={"project": project, "output_asset": output_factory(), "changelog": "First output"},
        actor=editor,
    )


def command(client, version, action, **data):
    version.refresh_from_db()
    return client.post(
        f"/api/versions/{version.pk}/{action}/",
        {"expected_revision": version.workflow_revision, **data},
        format="json",
    )


def approve(editor_client, admin_client, version):
    assert command(editor_client, version, "submit").status_code == 200
    response = command(
        admin_client,
        version,
        "review",
        status="approved",
        comment="Approved for internal presentation",
    )
    assert response.status_code == 200, response.data
    return response


def plan_delivery(editor_client, version, **kwargs):
    return editor_client.post(
        "/api/deliveries/",
        {
            "version": version.pk,
            "recipient": "Internal leadership",
            "kind": "internal_presentation",
            **kwargs,
        },
        format="json",
    )


def test_production_approval_and_delivery_remain_independent(
    editor_client, admin_client, viewer_client, project, version, editor, output_factory
):
    response = editor_client.post(
        f"/api/projects/{project.pk}/production/",
        {"status": "filmed", "expected_status": "planned"},
    )
    assert response.status_code == 200
    version.refresh_from_db()
    assert version.approval_status == "pending"
    assert not version.submitted_at and not Delivery.objects.exists()
    approve(editor_client, admin_client, version)
    planned = plan_delivery(editor_client, version)
    assert planned.status_code == 201, planned.data
    assert (
        viewer_client.get(f"/api/projects/{project.pk}/workflow/").data["presented_version"] is None
    )
    assert (
        editor_client.post(
            f"/api/deliveries/{planned.data['id']}/complete/", {"expected_revision": 0}
        ).status_code
        == 200
    )
    second = create_version(
        data={"project": project, "output_asset": output_factory()}, actor=editor
    )
    summary = viewer_client.get(f"/api/projects/{project.pk}/workflow/").data
    assert summary["latest_uploaded_version"]["id"] == second.pk
    assert (
        summary["latest_approved_version"]["id"] == summary["presented_version"]["id"] == version.pk
    )
    approve(editor_client, admin_client, second)
    summary = viewer_client.get(f"/api/projects/{project.pk}/workflow/").data
    assert summary["latest_approved_version"]["id"] == second.pk
    assert summary["presented_version"]["id"] == version.pk
    assert summary["production_status"] == "filmed"
    assert project.status == "active"


@pytest.mark.parametrize("status", ["approved", "rejected", "changes_requested"])
def test_only_admin_reviews_and_records_identity_time_and_comment(
    editor_client, admin_client, viewer_client, administrator, version, status
):
    assert command(admin_client, version, "review", status=status).status_code == 400
    assert command(editor_client, version, "submit").status_code == 200
    for client in (editor_client, viewer_client):
        assert command(client, version, "review", status=status).status_code == 403
    response = command(admin_client, version, "review", status=status, comment="تفاصيل المراجعة")
    assert response.status_code == 200
    review = VersionReview.objects.get(version=version)
    assert (
        review.reviewer_id == administrator.pk
        and review.reviewed_at
        and review.comment == "تفاصيل المراجعة"
    )
    assert review.status == status
    history = viewer_client.get(f"/api/versions/{version.pk}/reviews/")
    assert history.status_code == 200 and history.data["count"] == 1
    assert history.data["results"][0]["reviewer_username"] == administrator.username


def test_submit_freezes_content_and_direct_m2m_mutation(editor_client, version, output_factory):
    original = version.output_asset_id
    assert command(editor_client, version, "submit").status_code == 200
    for data in (
        {"changelog": "rewritten"},
        {"output_asset_id": output_factory().pk},
        {"asset_ids": []},
    ):
        assert (
            editor_client.patch(f"/api/versions/{version.pk}/", data, format="json").status_code
            == 409
        )
    version.refresh_from_db()
    with pytest.raises(ModelValidationError), transaction.atomic():
        version.assets.add(output_factory())
    with pytest.raises(ModelValidationError), transaction.atomic():
        output_factory().versions.add(version)
    version.changelog = "bypass"
    with pytest.raises(ModelValidationError):
        version.save()
    assert ProjectVersion.objects.get(pk=version.pk).output_asset_id == original


def test_draft_updates_record_history_and_advance_revision(editor_client, version):
    response = editor_client.patch(
        f"/api/versions/{version.pk}/", {"changelog": "Corrected draft"}, format="json"
    )
    assert response.status_code == 200
    assert response.data["workflow_revision"] == 1
    assert WorkflowActivity.objects.filter(version=version, action="version_updated").count() == 1
    assert command(editor_client, version, "submit").status_code == 200


def test_stale_revision_cannot_double_submit_or_review(editor_client, admin_client, version):
    assert command(editor_client, version, "submit").status_code == 200
    assert (
        editor_client.post(
            f"/api/versions/{version.pk}/submit/", {"expected_revision": 0}
        ).status_code
        == 409
    )
    assert (
        admin_client.post(
            f"/api/versions/{version.pk}/review/", {"expected_revision": 0, "status": "approved"}
        ).status_code
        == 409
    )
    assert VersionReview.objects.count() == 0


def test_reopening_preserves_old_approval_and_invalidates_planned_delivery(
    editor_client, admin_client, version
):
    approve(editor_client, admin_client, version)
    planned = plan_delivery(editor_client, version).data
    approval_id = planned["approval"]
    assert (
        command(
            admin_client, version, "review", status="pending", comment="Recheck requested"
        ).status_code
        == 200
    )
    assert (
        editor_client.post(
            f"/api/deliveries/{planned['id']}/complete/", {"expected_revision": 0}
        ).status_code
        == 400
    )
    assert command(admin_client, version, "review", status="approved").status_code == 200
    assert (
        editor_client.post(
            f"/api/deliveries/{planned['id']}/complete/", {"expected_revision": 0}
        ).status_code
        == 409
    )
    assert (
        editor_client.post(
            f"/api/deliveries/{planned['id']}/cancel/", {"expected_revision": 0}
        ).status_code
        == 200
    )
    assert VersionReview.objects.get(pk=approval_id).status == "approved"
    assert version.reviews.count() == 3


@pytest.mark.parametrize("status", ["pending", "rejected", "changes_requested"])
def test_unapproved_versions_cannot_be_officially_delivered(
    editor_client, admin_client, version, status
):
    if status != "pending":
        command(editor_client, version, "submit")
        command(admin_client, version, "review", status=status)
    assert plan_delivery(editor_client, version).status_code == 400
    assert not Delivery.objects.exists()


def test_delivery_completion_is_explicit_timestamped_and_append_only(
    editor_client, admin_client, viewer_client, version
):
    approve(editor_client, admin_client, version)
    delivery = plan_delivery(editor_client, version, kind="internal_delivery").data
    url = f"/api/deliveries/{delivery['id']}/"
    assert viewer_client.post(url + "complete/", {"expected_revision": 0}).status_code == 403
    done = editor_client.post(url + "complete/", {"expected_revision": 0})
    assert done.status_code == 200 and done.data["delivered_at"] and done.data["completed_by"]
    assert editor_client.post(url + "complete/", {"expected_revision": 0}).status_code == 409
    assert editor_client.patch(url, {"recipient": "replacement"}).status_code == 405
    assert editor_client.delete(url).status_code == 405
    summary = viewer_client.get(f"/api/projects/{version.project_id}/workflow/").data
    assert summary["presented_version"] is None


@pytest.mark.parametrize("stage", ["submit", "approve", "deliver"])
def test_integrity_mismatch_blocks_transition_and_preserves_original(
    editor_client, admin_client, version, settings, stage
):
    if stage in ("approve", "deliver"):
        command(editor_client, version, "submit")
    if stage == "deliver":
        command(admin_client, version, "review", status="approved")
    delivery = plan_delivery(editor_client, version).data if stage == "deliver" else None
    path = settings.MEDIA_ROOT / version.output_asset.storage_key
    path.write_bytes(b"changed original bytes")
    if stage == "submit":
        response = command(editor_client, version, "submit")
    elif stage == "approve":
        response = command(admin_client, version, "review", status="approved")
    else:
        response = editor_client.post(
            f"/api/deliveries/{delivery['id']}/complete/", {"expected_revision": 0}
        )
    assert response.status_code == 400
    assert path.read_bytes() == b"changed original bytes"
    if delivery:
        assert Delivery.objects.get(pk=delivery["id"]).status == "pending"


def test_missing_output_and_injected_reviewer_or_states_rejected(
    editor_client, admin_client, project, editor, version
):
    empty = create_version(data={"project": project}, actor=editor)
    assert command(editor_client, empty, "submit").status_code == 400
    for data in (
        {"approval_status": "approved"},
        {"submitted_at": "2026-11-27T10:00:00Z"},
        {"workflow_revision": 20},
    ):
        assert editor_client.patch(f"/api/versions/{version.pk}/", data).status_code == 400
    assert command(editor_client, version, "submit", reviewer=1).status_code == 400
    assert command(editor_client, version, "submit").status_code == 200
    assert (
        command(
            admin_client, version, "review", status="approved", reviewed_at="2026-01-01"
        ).status_code
        == 400
    )


def test_recurring_workflows_are_scoped_per_occurrence(
    editor_client,
    admin_client,
    viewer_client,
    recurring,
    occurrence,
    later_occurrence,
    editor,
    output_factory,
):
    left = create_version(
        data={"project": recurring, "occurrence": occurrence, "output_asset": output_factory()},
        actor=editor,
    )
    right = create_version(
        data={
            "project": recurring,
            "occurrence": later_occurrence,
            "output_asset": output_factory(),
        },
        actor=editor,
    )
    approve(editor_client, admin_client, left)
    assert viewer_client.get(f"/api/projects/{recurring.pk}/workflow/").status_code == 400
    assert (
        viewer_client.get(
            f"/api/projects/{recurring.pk}/workflow/", {"occurrence": occurrence.pk}
        ).data["latest_approved_version"]["id"]
        == left.pk
    )
    summary = viewer_client.get(
        f"/api/projects/{recurring.pk}/workflow/", {"occurrence": later_occurrence.pk}
    ).data
    assert (
        summary["latest_uploaded_version"]["id"] == right.pk
        and summary["latest_approved_version"] is None
    )
    assert (
        viewer_client.get(f"/api/versions/{left.pk}/compare/", {"other": right.pk}).status_code
        == 400
    )
    assert (
        editor_client.post(
            f"/api/projects/{recurring.pk}/production/",
            {"status": "ready", "expected_status": "planned", "occurrence": occurrence.pk},
        ).status_code
        == 200
    )
    later_occurrence.refresh_from_db()
    recurring.refresh_from_db()
    assert later_occurrence.production_status == recurring.production_status == "planned"


def test_sensitive_workflow_data_and_outputs_remain_private(
    viewer_client, editor_client, admin_client, private_project, editor, output_factory, project
):
    # Use an ongoing private project to isolate scope from required occurrence validation.
    private_project.project_type = "ongoing"
    private_project.save()
    hidden = create_version(
        data={"project": private_project, "output_asset": output_factory(sensitive=True)},
        actor=private_project.created_by,
    )
    assert viewer_client.get(f"/api/projects/{private_project.pk}/workflow/").status_code == 404
    assert viewer_client.get(f"/api/versions/{hidden.pk}/reviews/").status_code == 404
    assert (
        viewer_client.get("/api/workflow-activities/", {"project": private_project.pk}).data[
            "count"
        ]
        == 0
    )
    public = create_version(
        data={"project": project, "output_asset": output_factory(sensitive=True)},
        actor=private_project.created_by,
    )
    summary = viewer_client.get(f"/api/projects/{project.pk}/workflow/").data
    assert summary["latest_uploaded_version"]["output_asset"] is None
    assert command(editor_client, public, "submit").status_code == 400
    assert command(admin_client, public, "submit").status_code == 200


def test_comparison_uses_visible_assets_and_byte_equality(
    viewer_client, project, version, editor, output_factory
):
    source = output_factory()
    version.assets.add(source)
    second = create_version(
        data={"project": project, "output_asset": version.output_asset}, actor=editor
    )
    compared = viewer_client.get(f"/api/versions/{version.pk}/compare/", {"other": second.pk})
    assert compared.status_code == 200 and compared.data["byte_identical"] is True
    assert compared.data["removed_asset_ids"] == [source.pk]
    assert "storage_key" not in str(compared.data) and "checksum" not in str(compared.data)
    Asset.objects.filter(pk=version.output_asset_id).update(integrity_status="invalid")
    assert (
        viewer_client.get(f"/api/versions/{version.pk}/compare/", {"other": second.pk}).data[
            "byte_identical"
        ]
        is None
    )


def test_review_and_activity_rollback_together(version, editor, administrator):
    submit_version(version_id=version.pk, actor=editor, expected_revision=0)
    with patch(
        "apps.projects.workflow_services.event", side_effect=IntegrityError("history unavailable")
    ):
        with pytest.raises(IntegrityError):
            review_version(
                version_id=version.pk,
                actor=administrator,
                status="approved",
                comment="",
                expected_revision=1,
            )
    version.refresh_from_db()
    assert version.approval_status == "pending" and version.workflow_revision == 1
    assert not VersionReview.objects.exists()


def test_history_is_read_only_and_anonymous_rejected(
    viewer_client, admin_client, version, editor_client
):
    assert command(editor_client, version, "submit").status_code == 200
    command(admin_client, version, "review", status="approved")
    review = VersionReview.objects.get(version=version)
    review.comment = "rewritten"
    with pytest.raises(ModelValidationError):
        review.save()
    with pytest.raises(ModelValidationError):
        review.delete()
    activity = WorkflowActivity.objects.first()
    assert viewer_client.post("/api/workflow-activities/", {}).status_code == 405
    assert admin_client.delete(f"/api/workflow-activities/{activity.pk}/").status_code == 405
    for url in (
        "/api/deliveries/",
        "/api/workflow-activities/",
        f"/api/versions/{version.pk}/reviews/",
    ):
        assert APIClient().get(url).status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"status": "delivered", "expected_status": "planned"},
        {"status": "ready"},
        {"status": "ready", "expected_status": "planned", "approval_status": "approved"},
    ],
)
def test_production_input_validation(editor_client, project, payload):
    assert editor_client.post(f"/api/projects/{project.pk}/production/", payload).status_code == 400


def test_production_stale_state_and_viewer_writes_rejected(editor_client, viewer_client, project):
    url = f"/api/projects/{project.pk}/production/"
    payload = {"status": "editing", "expected_status": "planned"}
    assert viewer_client.post(url, payload).status_code == 403
    assert editor_client.post(url, payload).status_code == 200
    assert editor_client.post(url, payload).status_code == 409
    assert (
        editor_client.patch(
            f"/api/projects/{project.pk}/", {"production_status": "ready"}
        ).status_code
        == 400
    )


def test_presented_version_history_survives_reopened_approval(
    editor_client, admin_client, viewer_client, version
):
    approve(editor_client, admin_client, version)
    delivery = plan_delivery(editor_client, version).data
    assert (
        editor_client.post(
            f"/api/deliveries/{delivery['id']}/complete/", {"expected_revision": 0}
        ).status_code
        == 200
    )
    assert command(admin_client, version, "review", status="pending").status_code == 200
    summary = viewer_client.get(f"/api/projects/{version.project_id}/workflow/").data
    assert summary["latest_approved_version"] is None
    assert summary["presented_version"]["id"] == version.pk
    assert summary["presentation"]["approval"] == delivery["approval"]
    assert summary["presented_version"]["approval_status"] == "pending"
    record = Delivery.objects.get(pk=delivery["id"])
    record.status = "pending"
    record.delivered_at = None
    with pytest.raises(ModelValidationError):
        record.save()


def test_actor_role_is_rechecked_by_commands(editor_client, admin_client, administrator, version):
    assert command(editor_client, version, "submit").status_code == 200
    administrator.role = "editor"
    administrator.save()
    from rest_framework.exceptions import PermissionDenied

    with pytest.raises(PermissionDenied):
        review_version(
            version_id=version.pk,
            actor=administrator,
            status="approved",
            comment="",
            expected_revision=1,
        )
    assert not version.reviews.exists()


def test_missing_original_stops_submission_without_deleting_asset(editor_client, version, settings):
    path = settings.MEDIA_ROOT / version.output_asset.storage_key
    path.unlink()  # Remove only this test's own temporary fixture to simulate missing storage.
    assert command(editor_client, version, "submit").status_code == 503
    assert Asset.objects.filter(pk=version.output_asset_id).exists()
    version.refresh_from_db()
    assert version.submitted_at is None


def test_comparison_hides_sensitive_outputs_and_asset_differences(
    viewer_client, admin_client, project, editor, output_factory, version, administrator
):
    restricted = output_factory(sensitive=True)
    other = create_version(
        data={"project": project, "output_asset": restricted, "assets": [restricted]},
        actor=administrator,
    )
    result = viewer_client.get(f"/api/versions/{version.pk}/compare/", {"other": other.pk})
    assert result.status_code == 200
    assert result.data["right"]["output"] is None and result.data["added_asset_ids"] == []
    assert result.data["byte_identical"] is None
    assert restricted.original_filename not in str(result.data)
    assert (
        admin_client.get(f"/api/versions/{version.pk}/compare/", {"other": other.pk}).data["right"][
            "output"
        ]["id"]
        == restricted.pk
    )


def test_delivery_filters_and_history_query_budgets(
    editor_client, admin_client, viewer_client, version, project, django_assert_num_queries
):
    approve(editor_client, admin_client, version)
    for _ in range(5):
        assert plan_delivery(editor_client, version).status_code == 201
    with django_assert_num_queries(3):
        result = viewer_client.get(
            "/api/deliveries/", {"project": project.pk, "version": version.pk}
        )
    assert result.data["count"] == 5
    with django_assert_num_queries(3):
        result = viewer_client.get("/api/workflow-activities/", {"project": project.pk})
    assert result.data["count"] >= 8
    assert viewer_client.get("/api/deliveries/", {"version": "bad"}).status_code == 400
    assert viewer_client.get("/api/workflow-activities/", {"project": "bad"}).status_code == 400


def test_workflow_read_responses_do_not_expose_private_integrity_snapshot(
    viewer_client, version, editor_client, admin_client
):
    approve(editor_client, admin_client, version)
    for url in (
        f"/api/projects/{version.project_id}/workflow/",
        f"/api/versions/{version.pk}/reviews/",
        "/api/deliveries/",
        "/api/workflow-activities/",
    ):
        response = viewer_client.get(url)
        assert response.status_code == 200 and response["Cache-Control"] == "private, no-store"
        for key in ("submitted_checksum", "submitted_size_bytes", "storage_key", "password"):
            assert key not in str(response.data)
