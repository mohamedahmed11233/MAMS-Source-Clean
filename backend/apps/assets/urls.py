from django.urls import path
from rest_framework.routers import DefaultRouter

from .folder_import_api import FolderImportViewSet
from .library import LibraryOptionsView
from .media_views import ImportJobViewSet, UploadLimitsView, UploadSessionViewSet
from .views import AssetViewSet, CategoryViewSet, TagViewSet

router = DefaultRouter()
router.register("assets", AssetViewSet, basename="asset")
router.register("categories", CategoryViewSet, basename="category")
router.register("tags", TagViewSet, basename="tag")
router.register("uploads", UploadSessionViewSet, basename="upload-session")
router.register("imports", ImportJobViewSet, basename="media-import")
router.register("folder-import", FolderImportViewSet, basename="folder-import")
urlpatterns = [
    path("library/options/", LibraryOptionsView.as_view(), name="library-options"),
    path("upload-limits/", UploadLimitsView.as_view(), name="upload-limits"),
] + router.urls
