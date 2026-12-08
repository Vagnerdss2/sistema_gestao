from django.contrib import admin

from supportdesk.models import ServiceOrder, ServiceOrderItemUsage


class ServiceOrderItemUsageInline(admin.TabularInline):
    model = ServiceOrderItemUsage
    extra = 0


@admin.register(ServiceOrder)
class ServiceOrderAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "service_type",
        "equipment",
        "supplier",
        "department",
        "branch",
        "service_datetime",
        "status",
    )
    list_filter = ("service_type", "branch", "department", "status", "has_warranty")
    search_fields = (
        "title",
        "short_description",
        "solution_description",
        "attended_user__full_name",
        "technician__full_name",
        "supplier__legal_name",
        "equipment__name",
        "equipment__serial_number",
    )
    inlines = [ServiceOrderItemUsageInline]
