from django.contrib import admin
from .models import Attachment, AuditLog, LookupValue, Notification


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('timestamp', 'action', 'entity', 'reference', 'actor')
    list_filter = ('action', 'entity')
    search_fields = ('reference', 'entity_id')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'type', 'is_read', 'created_at')
    list_filter = ('type', 'is_read')


admin.site.register(Attachment)
admin.site.register(LookupValue)
