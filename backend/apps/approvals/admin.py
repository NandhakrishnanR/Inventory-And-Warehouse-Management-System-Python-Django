from django.contrib import admin
from .models import ApprovalAction, ApprovalInstance, ApprovalStep, ApprovalWorkflow


@admin.register(ApprovalWorkflow)
class ApprovalWorkflowAdmin(admin.ModelAdmin):
    list_display = ('name', 'document_type', 'is_active')


@admin.register(ApprovalStep)
class ApprovalStepAdmin(admin.ModelAdmin):
    list_display = ('workflow', 'step_order', 'step_name', 'approver_role', 'min_amount', 'max_amount', 'is_final')


@admin.register(ApprovalInstance)
class ApprovalInstanceAdmin(admin.ModelAdmin):
    list_display = ('document_type', 'document_id', 'status', 'current_step', 'initiated_by', 'created_at')
    list_filter = ('status', 'document_type')


admin.site.register(ApprovalAction)
