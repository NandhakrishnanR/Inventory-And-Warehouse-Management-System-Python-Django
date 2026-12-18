import json
import logging
from celery import shared_task
from django.db.models import Sum
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(name='apps.reports.tasks.write_audit_log_task')
def write_audit_log_task(
    actor_id=None,
    action='UPDATE',
    entity='System',
    entity_id=None,
    reference=None,
    before_value=None,
    after_value=None,
    ip_address=None,
    user_agent=None,
):
    from apps.reports.models import AuditLog

    try:
        AuditLog.objects.create(
            actor_id=actor_id or None,
            action=action,
            entity=entity,
            entity_id=str(entity_id) if entity_id else None,
            reference=reference,
            before_value=json.dumps(before_value, default=str) if before_value is not None else None,
            after_value=json.dumps(after_value, default=str) if after_value is not None else None,
            ip_address=ip_address,
            user_agent=user_agent,
        )
    except Exception as exc:
        logger.error('Failed to write audit log: %s', exc)


@shared_task(name='apps.reports.tasks.create_notification_task')
def create_notification_task(user_id, title, message, notif_type='INFO', link=None):
    from apps.reports.models import Notification

    try:
        Notification.objects.create(
            user_id=user_id,
            title=title,
            message=message,
            type=notif_type,
            link=link,
        )
    except Exception as exc:
        logger.error('Failed to create notification: %s', exc)


@shared_task(name='apps.reports.tasks.notify_users_by_role_task')
def notify_users_by_role_task(role_code, title, message, link=None, notif_type='INFO'):
    from apps.accounts.models import UserRole
    from apps.reports.models import Notification

    try:
        user_ids = list(UserRole.objects.filter(role__code=role_code).values_list('user_id', flat=True))
        Notification.objects.bulk_create([
            Notification(
                user_id=uid,
                title=title,
                message=message,
                type=notif_type,
                link=link,
            )
            for uid in user_ids
        ])
    except Exception as exc:
        logger.error('Failed to broadcast notification by role: %s', exc)


@shared_task(name='apps.reports.tasks.check_low_stock_alerts')
def check_low_stock_alerts():
    """
    Periodic Celery Beat task: scans product stock balances against reorder_level
    and notifies PROCUREMENT_OFFICER / INVENTORY_MANAGER users for low-stock SKUs.
    """
    from apps.products.models import Product
    from apps.reports.models import Notification

    products = Product.objects.filter(product_status='ACTIVE').annotate(
        total_on_hand=Sum('stock_balances__on_hand_qty')
    )
    flagged = 0
    for p in products:
        total = p.total_on_hand or 0.0
        if total <= p.reorder_level:
            flagged += 1
            title = f'Low Stock Alert: {p.sku}'
            already_unread = Notification.objects.filter(title=title, is_read=False).exists()
            if not already_unread:
                notify_users_by_role_task(
                    'PROCUREMENT_OFFICER',
                    title,
                    f'Product {p.sku} ({p.name}) has {total} units on hand (reorder level: {p.reorder_level}).',
                    '/products',
                    'ALERT',
                )
    return {'checked': products.count(), 'low_stock_count': flagged}


@shared_task(name='apps.reports.tasks.expire_stale_reservations')
def expire_stale_reservations():
    """
    Periodic Celery Beat task: releases expired StockReservation entries.
    """
    from apps.inventory.models import StockReservation

    now = timezone.now()
    expired = StockReservation.objects.filter(status='ACTIVE', expires_at__lt=now)
    count = expired.update(status='EXPIRED')
    return {'expired_reservations': count}


@shared_task(name='apps.reports.tasks.generate_daily_valuation_snapshot')
def generate_daily_valuation_snapshot():
    """
    Periodic Celery Beat task: writes a daily valuation summary into AuditLog.
    """
    from apps.inventory.models import StockBalance
    from apps.reports.models import AuditLog

    balances = StockBalance.objects.select_related('product').all()
    total_qty = sum(b.on_hand_qty for b in balances)
    total_val = round(sum(b.on_hand_qty * (b.product.cost_price or 0.0) for b in balances), 2)
    AuditLog.objects.create(
        action='VALUATION_SNAPSHOT',
        entity='InventoryValuation',
        reference=timezone.now().strftime('%Y-%m-%d'),
        after_value=json.dumps({'totalQuantity': total_qty, 'totalValuation': total_val}),
    )
    return {'total_quantity': total_qty, 'total_valuation': total_val}


def log_audit(**kwargs):
    """Helper that dispatches to Celery when broker is active, or falls back inline."""
    try:
        write_audit_log_task.delay(**kwargs)
    except Exception:
        write_audit_log_task(**kwargs)


def create_notification(user_id, title, message, notif_type='INFO', link=None):
    try:
        create_notification_task.delay(str(user_id), title, message, notif_type, link)
    except Exception:
        create_notification_task(str(user_id), title, message, notif_type, link)


def notify_users_by_role(role_code, title, message, link=None, notif_type='INFO'):
    try:
        notify_users_by_role_task.delay(role_code, title, message, link, notif_type)
    except Exception:
        notify_users_by_role_task(role_code, title, message, link, notif_type)
