from django.contrib import admin

from .models import SupportSessionAI, SupportMessage


class SupportMessageInline(admin.TabularInline):
    model = SupportMessage
    extra = 0
    can_delete = False
    readonly_fields = ("role", "content", "created_at")


@admin.register(SupportSessionAI)
class SupportSessionAIAdmin(admin.ModelAdmin):
    list_display = ("cliente", "category", "detected_priority", "status", "created_at")
    list_filter = ("status", "category", "detected_priority")
    search_fields = ("cliente__email", "problem_description")
    list_select_related = ("cliente",)
    raw_id_fields = ("cliente", "asset", "ticket")
    inlines = [SupportMessageInline]
    list_per_page = 20
