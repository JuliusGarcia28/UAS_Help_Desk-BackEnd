from django.contrib import admin

from .models import Asset


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = (
        "hostname", "serial_number", "asset_type",
        "model", "status", "responsible", "created_at",
    )
    list_filter = ("status", "asset_type")
    search_fields = ("hostname", "serial_number", "responsible__email")
    list_select_related = ("responsible",)
    raw_id_fields = ("responsible",)
    list_per_page = 20
