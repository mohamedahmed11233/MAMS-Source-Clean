from django.contrib import admin

from apps.core.admin import CoreInspectionAdmin

from .models import Asset, Category, Tag

admin.site.register([Asset, Category, Tag], CoreInspectionAdmin)
