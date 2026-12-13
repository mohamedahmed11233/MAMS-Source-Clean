from django.contrib import admin
from django.urls import include, path

from apps.core.dashboard import DashboardLayoutView
from apps.core.login_media import AdminLoginMediaView, PublicLoginMediaView

urlpatterns = [
    path('api/login-media/', PublicLoginMediaView.as_view()),
    path('api/login-media/<uuid:pk>/content/', PublicLoginMediaView.as_view()),
    path('api/admin/login-media/', AdminLoginMediaView.as_view()),
    path('api/admin/login-media/<uuid:pk>/', AdminLoginMediaView.as_view()),
    path("api/dashboard-layout/", DashboardLayoutView.as_view(), name="dashboard-layout"),
    path("api/security/", include("apps.security.urls")),
    path("api/health/", include("apps.core.urls")),
    path("api/", include("apps.assets.urls")),
    path("api/", include("apps.projects.urls")),
    path("api/", include("apps.users.urls")),
    path("admin/", admin.site.urls),
]
