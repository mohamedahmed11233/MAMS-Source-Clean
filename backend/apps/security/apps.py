from django.apps import AppConfig


class SecurityConfig(AppConfig):
    name = "apps.security"

    def ready(self):
        from importlib import import_module

        import_module("apps.security.signals")
