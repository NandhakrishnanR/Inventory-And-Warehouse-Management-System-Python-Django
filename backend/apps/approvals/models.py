import uuid
from django.conf import settings
from django.db import models


class ApprovalWorkflow(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    document_type = models.CharField(max_length=80, unique=True)
    description = models.TextField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'approval_workflows'


class ApprovalStep(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workflow = models.ForeignKey(ApprovalWorkflow, on_delete=models.CASCADE, related_name='steps')
    step_order = models.IntegerField()
    step_name = models.CharField(max_length=150)
    approver_role = models.CharField(max_length=80)
    min_amount = models.FloatField(default=0.0)
    max_amount = models.FloatField(null=True, blank=True)
    is_final = models.BooleanField(default=False)

    class Meta:
        db_table = 'approval_steps'
        unique_together = ('workflow', 'step_order')
        ordering = ['step_order']


class ApprovalInstance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workflow = models.ForeignKey(ApprovalWorkflow, on_delete=models.CASCADE, related_name='instances')
    document_type = models.CharField(max_length=80)
    document_id = models.UUIDField()
    current_step = models.ForeignKey(ApprovalStep, on_delete=models.SET_NULL, null=True, blank=True, related_name='instances')
    status = models.CharField(max_length=30, default='PENDING')
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='initiated_approvals')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'approval_instances'
        indexes = [models.Index(fields=['document_type', 'document_id'])]
        ordering = ['-created_at']


class ApprovalAction(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    instance = models.ForeignKey(ApprovalInstance, on_delete=models.CASCADE, related_name='actions')
    step = models.ForeignKey(ApprovalStep, on_delete=models.SET_NULL, null=True, blank=True, related_name='actions')
    action = models.CharField(max_length=30)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='approval_actions')
    comments = models.TextField(null=True, blank=True)
    action_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'approval_actions'
        ordering = ['-action_date']
