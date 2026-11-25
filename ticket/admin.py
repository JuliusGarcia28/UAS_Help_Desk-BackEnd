from django.contrib import admin

from .models import Ticket, TicketHistory


class TicketHistoryInline(admin.TabularInline):
    model = TicketHistory
    extra = 0
    can_delete = False
    readonly_fields = (
        "status", "priority", "changed_by_email",
        "change_reason", "change_date",
    )
    fields = readonly_fields


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = (
        "code", "category", "priority", "status",
        "source", "cliente", "technician", "created_at",
    )
    list_filter = ("status", "priority", "category", "source")
    search_fields = ("code", "description", "cliente__email", "technician__email")
    list_select_related = ("cliente", "technician")
    readonly_fields = ("code", "created_at", "updated_at", "finished_at", "resolution_time")
    raw_id_fields = ("cliente", "technician", "asset")
    inlines = [TicketHistoryInline]
    list_per_page = 20
