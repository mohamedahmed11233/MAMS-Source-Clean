from django.urls import path
from rest_framework.routers import DefaultRouter

from .api import AuditViewSet, BackupViewSet, PolicyView, RecycleViewSet, StorageView

router = DefaultRouter()
router.register("audit", AuditViewSet, basename="audit")
router.register("recycle", RecycleViewSet, basename="recycle")
router.register("backups", BackupViewSet, basename="backup")
urlpatterns = [
    path("permissions/", PolicyView.as_view()),
    path("storage/", StorageView.as_view()),
] + router.urls
