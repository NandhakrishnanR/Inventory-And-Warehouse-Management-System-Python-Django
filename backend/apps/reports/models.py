import uuid
from django.conf import settings
from django.db import models


class Attachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    entity_type = models.CharField(max_length=80)
    entity_id = models.UUIDField()
    file_name = models.CharField(max_length=255)
    file_url = models.TextField()
    file_size = models.IntegerField(null=True, blank=True)
    mime_type = models.CharField(max_length=120, null=True, blank=True)
    uploaded_by_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'attachments'
        indexes = [models.Index(fields=['entity_type', 'entity_id'])]


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    title = models.CharField(max_length=255)
    message = models.TextField()
    type = models.CharField(max_length=30, default='INFO')
    link = models.CharField(max_length=255, null=True, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'notifications'
        indexes = [models.Index(fields=['user', 'is_read'])]
        ordering = ['-created_at']


class AuditLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='audit_logs')
    action = models.CharField(max_length=60)
    entity = models.CharField(max_length=80)
    entity_id = models.CharField(max_length=100, null=True, blank=True)
    reference = models.CharField(max_length=150, null=True, blank=True)
    before_value = models.TextField(null=True, blank=True)
    after_value = models.TextField(null=True, blank=True)
    ip_address = models.CharField(max_length=80, null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'audit_logs'
        indexes = [models.Index(fields=['entity', 'timestamp'])]
        ordering = ['-timestamp']


class LookupValue(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    category = models.CharField(max_length=60)
    code = models.CharField(max_length=60)
    label = models.CharField(max_length=150)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = 'lookup_values'
        unique_together = ('category', 'code')
