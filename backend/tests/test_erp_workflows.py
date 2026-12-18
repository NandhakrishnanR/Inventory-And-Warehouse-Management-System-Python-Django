import os
import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

os.environ.setdefault('CELERY_TASK_ALWAYS_EAGER', 'True')


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def seeded_db(db):
    call_command('seed_erp')


def _login(client, username, password='Password123!'):
    res = client.post('/api/auth/login', {'usernameOrEmail': username, 'password': password}, format='json')
    assert res.status_code == 200, res.data
    return res.data['data']['token']


@pytest.mark.django_db
def test_health_and_auth_rbac(api_client, seeded_db):
    res = api_client.get('/api/health')
    assert res.status_code == 200
    assert res.data['status'] == 'UP'

    # Unauthenticated blocked
    res = api_client.get('/api/inventory/balances')
    assert res.status_code == 401

    # Invalid password rejected
    bad = api_client.post('/api/auth/login', {'usernameOrEmail': 'admin', 'password': 'WrongPassword'}, format='json')
    assert bad.status_code == 401

    # RBAC: wh_staff cannot create PO or toggle users
    staff_token = _login(api_client, 'wh_staff')
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {staff_token}')
    res = api_client.post('/api/procurement/orders', {}, format='json')
    assert res.status_code == 403


@pytest.mark.django_db
def test_end_to_end_p2p_receiving_putaway_and_ledger(api_client, seeded_db):
    proc_token = _login(api_client, 'proc_officer')
    dept_token = _login(api_client, 'dept_manager')
    fin_token = _login(api_client, 'fin_approver')
    staff_token = _login(api_client, 'wh_staff')

    # Fetch department, product, supplier, warehouse, bin
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {proc_token}')
    depts = api_client.get('/api/procurement/departments').data['data']
    suppliers = api_client.get('/api/procurement/suppliers').data['data']
    products = api_client.get('/api/products').data['data']
    warehouses = api_client.get('/api/warehouses').data['data']
    wh_amb = next(w for w in warehouses if w['code'] == 'WH-AMB-01')
    bins = api_client.get(f"/api/warehouses/{wh_amb['id']}/bins").data['data']
    target_bin = next(b for b in bins if b['code'] == 'BIN-A01-001')
    bearing = next(p for p in products if p['sku'] == 'SKU-BRG-608ZZ')
    initial_on_hand = bearing['totalOnHand']

    # 1. Create & Submit PR ($2,000 -> requires Dept Manager + Finance Approver)
    pr_res = api_client.post(
        '/api/procurement/requisitions',
        {
            'departmentId': depts[0]['id'],
            'justification': 'Replenish 608-ZZ bearings for Q4 assembly',
            'items': [{'productId': bearing['id'], 'quantity': 200, 'estimatedUnitCost': 10.0}],
        },
        format='json',
    )
    assert pr_res.status_code == 201
    pr_id = pr_res.data['data']['id']

    sub_res = api_client.post(f'/api/procurement/requisitions/{pr_id}/submit', {}, format='json')
    assert sub_res.status_code == 200
    assert sub_res.data['data']['status'] == 'SUBMITTED'

    # 2. Tier 1 Approval: Department Manager
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {dept_token}')
    inbox = api_client.get('/api/approvals/inbox').data['data']
    inst = next(i for i in inbox if i['documentId'] == pr_id)
    app1 = api_client.post(f"/api/approvals/{inst['id']}/approve", {'comments': 'Dept OK'}, format='json')
    assert app1.status_code == 200
    assert app1.data['data']['status'] == 'PENDING'

    # 3. Tier 2 Approval: Finance Approver
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {fin_token}')
    fin_inbox = api_client.get('/api/approvals/inbox').data['data']
    inst2 = next(i for i in fin_inbox if i['documentId'] == pr_id)
    app2 = api_client.post(f"/api/approvals/{inst2['id']}/approve", {'comments': 'Budget OK'}, format='json')
    assert app2.status_code == 200
    assert app2.data['data']['status'] == 'APPROVED'

    # 4. Issue PO from Approved PR
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {proc_token}')
    po_res = api_client.post(
        '/api/procurement/orders',
        {
            'requisitionId': pr_id,
            'supplierId': suppliers[0]['id'],
            'items': [{'productId': bearing['id'], 'orderedQty': 200, 'unitPrice': 10.0}],
        },
        format='json',
    )
    assert po_res.status_code == 201
    po_id = po_res.data['data']['id']

    # 5. Goods Receipt (GRN) at dock -> updates PO & PR to RECEIVED/FULFILLED
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {staff_token}')
    grn_res = api_client.post(
        '/api/receiving/goods-receipts',
        {
            'purchaseOrderId': po_id,
            'supplierId': suppliers[0]['id'],
            'warehouseId': wh_amb['id'],
            'remarks': 'Delivered intact',
            'items': [
                {
                    'productId': bearing['id'],
                    'deliveredQty': 200,
                    'acceptedQty': 200,
                    'damagedQty': 0,
                    'batchNumber': 'LOT-2026-BRG01',
                }
            ],
        },
        format='json',
    )
    assert grn_res.status_code == 201

    prs_after_grn = api_client.get('/api/procurement/requisitions').data['data']
    pr_obj = next(p for p in prs_after_grn if p['id'] == pr_id)
    assert pr_obj['status'] == 'FULFILLED'

    # 6. Confirm Putaway Task -> increments StockBalance & posts StockMovement
    tasks = api_client.get('/api/receiving/putaway-tasks').data['data']
    pending_task = next(t for t in tasks if t['status'] == 'PENDING' and t['goodsReceiptItem']['goodsReceipt']['id'] == grn_res.data['data']['id'])
    put_res = api_client.post(
        f"/api/receiving/putaway-tasks/{pending_task['id']}/confirm",
        {'targetBinId': target_bin['id'], 'quantity': 200},
        format='json',
    )
    assert put_res.status_code == 200

    # Verify inventory balance incremented by 200
    products_after = api_client.get('/api/products').data['data']
    bearing_after = next(p for p in products_after if p['sku'] == 'SKU-BRG-608ZZ')
    assert bearing_after['totalOnHand'] == initial_on_hand + 200


@pytest.mark.django_db
def test_transfer_and_stock_count_workflows(api_client, seeded_db):
    whm_token = _login(api_client, 'wh_manager')
    inv_token = _login(api_client, 'inv_manager')
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {whm_token}')

    warehouses = api_client.get('/api/warehouses').data['data']
    wh_amb = next(w for w in warehouses if w['code'] == 'WH-AMB-01')
    wh_whf = next(w for w in warehouses if w['code'] == 'WH-WHF-01')
    whf_bins = api_client.get(f"/api/warehouses/{wh_whf['id']}/bins").data['data']
    products = api_client.get('/api/products').data['data']
    bearing = next(p for p in products if p['sku'] == 'SKU-BRG-608ZZ')

    # Create Transfer
    trf = api_client.post(
        '/api/transfers',
        {
            'sourceWarehouseId': wh_amb['id'],
            'destWarehouseId': wh_whf['id'],
            'reason': 'Rebalance stock to Whitefield',
            'items': [{'productId': bearing['id'], 'requestedQty': 25}],
        },
        format='json',
    )
    assert trf.status_code == 201
    trf_id = trf.data['data']['id']
    item_id = trf.data['data']['items'][0]['id']

    # Dispatch -> IN_TRANSIT
    disp = api_client.post(
        f'/api/transfers/{trf_id}/dispatch',
        {'carrier': 'BlueDart', 'trackingNumber': 'BD-1001'},
        format='json',
    )
    assert disp.status_code == 200
    assert disp.data['data']['status'] == 'IN_TRANSIT'

    # Receive at destination
    recv = api_client.post(
        f'/api/transfers/{trf_id}/receive',
        {'items': [{'itemId': item_id, 'receivedQty': 25, 'destBinId': whf_bins[0]['id']}]},
        format='json',
    )
    assert recv.status_code == 200
    assert recv.data['data']['status'] == 'RECEIVED'

    # Stock Count & Reconciliation (inv_manager creates & approves, wh_staff records floor quantities)
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {inv_token}')
    cnt = api_client.post('/api/stock-counts', {'warehouseId': wh_amb['id'], 'countType': 'CYCLE'}, format='json')
    assert cnt.status_code == 201
    cnt_id = cnt.data['data']['id']
    cnt_item = cnt.data['data']['items'][0]

    staff_token = _login(api_client, 'wh_staff')
    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {staff_token}')
    rec = api_client.post(
        f'/api/stock-counts/{cnt_id}/record-quantities',
        {'items': [{'itemId': cnt_item['id'], 'countedQty': cnt_item['systemQty'] - 1, 'reasonCode': 'LOSS'}]},
        format='json',
    )
    assert rec.status_code == 200
    assert rec.data['data']['status'] == 'COMPLETED'

    api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {inv_token}')
    post_adj = api_client.post(f'/api/stock-counts/{cnt_id}/post-adjustments', {}, format='json')
    assert post_adj.status_code == 200
    assert post_adj.data['data']['status'] == 'APPROVED'

    # Verify Reports, Valuation, Audit Logs, Warehouse Tree & Celery Low-Stock Task trigger
    tree = api_client.get('/api/warehouses/tree')
    assert tree.status_code == 200
    assert len(tree.data['data']) >= 1

    rep = api_client.get('/api/reports/stock-summary')
    assert rep.status_code == 200
    assert rep.data['data']['metrics']['totalProducts'] >= 4

    val = api_client.get('/api/reports/valuation')
    assert val.status_code == 200
    assert len(val.data['data']) >= 4

    aud = api_client.get('/api/audit-logs')
    assert aud.status_code == 200
    assert len(aud.data['data']) >= 1

    scan = api_client.post('/api/reports/trigger-low-stock-scan', {}, format='json')
    assert scan.status_code == 200
