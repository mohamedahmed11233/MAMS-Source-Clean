from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import LoginView, LogoutView, PasswordChangeView, ProfileView, SessionView, UserViewSet

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
urlpatterns = [
    path("auth/session/", SessionView.as_view(), name="auth-session"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/logout/", LogoutView.as_view(), name="auth-logout"),
    path("auth/profile/", ProfileView.as_view(), name="auth-profile"),
    path("auth/password/", PasswordChangeView.as_view(), name="auth-password"),
] + router.urls
