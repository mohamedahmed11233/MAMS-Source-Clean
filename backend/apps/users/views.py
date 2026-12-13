from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.middleware.csrf import get_token
from django.utils.cache import patch_cache_control
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .models import User
from .permissions import IsAdministrator
from .serializers import (
    LoginSerializer,
    PasswordChangeSerializer,
    PasswordSerializer,
    ProfileSerializer,
    UserSerializer,
    UserWriteSerializer,
)


class PrivateResponseMixin:
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        patch_cache_control(response, no_store=True, private=True)
        return response


class SessionView(PrivateResponseMixin, APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(
            {
                "user": UserSerializer(request.user).data
                if request.user.is_authenticated
                else None,
                "csrfToken": get_token(request),
            }
        )


@method_decorator(csrf_protect, name="dispatch")
class LoginView(PrivateResponseMixin, APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = authenticate(request=request, **serializer.validated_data)
        if user is None:
            return Response({"detail": "Invalid username or password."}, status=400)
        login(request, user)
        return Response({"user": UserSerializer(user).data, "csrfToken": get_token(request)})


class LogoutView(PrivateResponseMixin, APIView):
    def post(self, request):
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProfileView(PrivateResponseMixin, APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = ProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(UserSerializer(request.user).data)


class PasswordChangeView(PrivateResponseMixin, APIView):
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = services.change_password(
            user_id=request.user.pk,
            new_password=data["new_password"],
            old_password=data["old_password"],
        )
        update_session_auth_hash(request, user)
        return Response({"detail": "Password changed.", "csrfToken": get_token(request)})


class UserViewSet(PrivateResponseMixin, viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, IsAdministrator]
    queryset = User.objects.all().order_by("username", "pk")
    serializer_class = UserSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def create(self, request, *args, **kwargs):
        serializer = UserWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.create_user(serializer.validated_data)
        return Response(UserSerializer(user).data, status=201)

    def partial_update(self, request, *args, **kwargs):
        target = self.get_object()
        serializer = UserWriteSerializer(target, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = services.update_user(
            actor=request.user, target_id=target.pk, data=serializer.validated_data
        )
        return Response(UserSerializer(user).data)

    @action(detail=True, methods=["post"], url_path="password")
    def reset_password(self, request, pk=None):
        user = self.get_object()
        if user.pk == request.user.pk:
            raise ValidationError({"detail": "Use your own change-password endpoint."})
        serializer = PasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_password(
            user_id=user.pk, new_password=serializer.validated_data["new_password"]
        )
        return Response({"detail": "Password reset."})
