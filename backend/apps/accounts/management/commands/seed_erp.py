import json
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import (
    Department,
    Employee,
    Permission,
    Role,
    RolePermission,
    User,
    UserLocationAccess,
    UserRole,
)
from apps.approvals.models import ApprovalStep, ApprovalWorkflow
from apps.inventory.models import StockBalance, StockMovement
from apps.procurement.models import (
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseRequisition,
    PurchaseRequisitionItem,
    Supplier,
)
from apps.products.models import Product, ProductCategory, UnitOfMeasure
from apps.reports.models import AuditLog, Notification
from apps.transfers.models import StockTransfer, StockTransferItem, TransferDispatch
from apps.warehouse.models import (
    City,
    Company,
    Region,
    Site,
    Warehouse,
    WarehouseBin,
    WarehouseRack,
    WarehouseZone,
)


class Command(BaseCommand):
    help = 'Seeds the Enterprise ERP PostgreSQL database with organizational, warehouse, RBAC, product, and workflow data.'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help='Clear existing records before seeding')

    @transaction.atomic
    def handle(self, *args, **options):
        if Company.objects.exists() and not options.get('reset'):
            self.stdout.write(self.style.WARNING('ERP database already seeded. Skipping (use --reset to re-seed).'))
            return

        if options.get('reset'):
            self.stdout.write('Cleaning existing ERP records...')
            AuditLog.objects.all().delete()
            Notification.objects.all().delete()
            TransferDispatch.objects.all().delete()
            StockTransferItem.objects.all().delete()
            StockTransfer.objects.all().delete()
            PurchaseOrderItem.objects.all().delete()
            PurchaseOrder.objects.all().delete()
            PurchaseRequisitionItem.objects.all().delete()
            PurchaseRequisition.objects.all().delete()
            Supplier.objects.all().delete()
            StockMovement.objects.all().delete()
            StockBalance.objects.all().delete()
            Product.objects.all().delete()
            UnitOfMeasure.objects.all().delete()
            ProductCategory.objects.all().delete()
            WarehouseBin.objects.all().delete()
            WarehouseRack.objects.all().delete()
            WarehouseZone.objects.all().delete()
            UserLocationAccess.objects.all().delete()
            Warehouse.objects.all().delete()
            Site.objects.all().delete()
            City.objects.all().delete()
            Region.objects.all().delete()
            ApprovalStep.objects.all().delete()
            ApprovalWorkflow.objects.all().delete()
            RolePermission.objects.all().delete()
            Permission.objects.all().delete()
            UserRole.objects.all().delete()
            Role.objects.all().delete()
            User.objects.all().delete()
            Employee.objects.all().delete()
            Department.objects.all().delete()
            Company.objects.all().delete()

        self.stdout.write('Seeding Enterprise ERP Database (Django + PostgreSQL)...')

        # 1. Company & Geography
        company = Company.objects.create(
            code='APEX-CORP',
            name='Apex Global Manufacturing & Logistics Ltd',
            currency='USD',
            address='100 Global Technology Boulevard, Suite 500',
        )
        region_south = Region.objects.create(company=company, code='REG-SOUTH', name='South Region')
        city_chennai = City.objects.create(
            region=region_south, code='CITY-MAA', name='Chennai', state='Tamil Nadu', country='India'
        )
        city_blr = City.objects.create(
            region=region_south, code='CITY-BLR', name='Bengaluru', state='Karnataka', country='India'
        )
        site_ambattur = Site.objects.create(
            city=city_chennai,
            code='SITE-AMB',
            name='Ambattur Industrial Estate Hub',
            address='Plot 45, Ambattur Industrial Estate, Chennai',
            contact_number='+91 44 2652 1000',
        )
        site_whitefield = Site.objects.create(
            city=city_blr,
            code='SITE-WHF',
            name='Whitefield Tech Distribution Park',
            address='Sector 3, Whitefield, Bengaluru',
            contact_number='+91 80 4123 8900',
        )

        # 2. Departments
        dept_sc = Department.objects.create(company=company, code='DEPT-SC', name='Supply Chain & Inventory')
        dept_ops = Department.objects.create(company=company, code='DEPT-OPS', name='Warehouse Operations')
        dept_proc = Department.objects.create(company=company, code='DEPT-PROC', name='Procurement & Sourcing')
        dept_fin = Department.objects.create(company=company, code='DEPT-FIN', name='Corporate Finance')
        dept_audit = Department.objects.create(company=company, code='DEPT-AUD', name='Internal Audit & Risk')

        # 3. Roles & Permissions
        role_defs = [
            ('ADMIN', 'System Administrator', 'Unrestricted access across all warehouses, configs, and security'),
            ('INVENTORY_MANAGER', 'Inventory Manager', 'Manages stock balances, adjustments, counts, and transfers'),
            ('WAREHOUSE_MANAGER', 'Warehouse Manager', 'Manages facility zones, racks, bins, inbound receiving, and transfers'),
            ('WAREHOUSE_STAFF', 'Warehouse Staff', 'Performs GRN receipt, putaway, stock issues, and physical counts'),
            ('PROCUREMENT_OFFICER', 'Procurement Officer', 'Creates and manages suppliers, requisitions, and purchase orders'),
            ('DEPARTMENT_MANAGER', 'Department Manager', 'Reviews and approves departmental requisitions and material issues'),
            ('FINANCE_APPROVER', 'Finance Approver', 'Audits budgets and approves purchase requisitions and purchase orders'),
            ('AUDITOR', 'Auditor', 'Read-only access to all transactions, stock ledgers, and audit logs'),
        ]
        roles_map = {}
        for code, name, desc in role_defs:
            roles_map[code] = Role.objects.create(code=code, name=name, description=desc, is_system=True)

        permissions_list = [
            ('inventory:view', 'View Inventory Balances', 'INVENTORY', 'VIEW', 'View stock balances, product availability, movement ledgers'),
            ('inventory:create', 'Direct Stock Inward', 'INVENTORY', 'CREATE', 'Perform controlled manual or direct inventory receipts'),
            ('inventory:issue', 'Issue Material', 'INVENTORY', 'ISSUE', 'Issue stock for departmental consumption'),
            ('inventory:adjust', 'Adjust Stock Balances', 'INVENTORY', 'ADJUST', 'Reconcile stock balances and post adjustments'),
            ('transfer:view', 'View Transfers', 'TRANSFER', 'VIEW', 'View stock transfer requests and tracking'),
            ('transfer:create', 'Initiate Transfer', 'TRANSFER', 'CREATE', 'Create inter-warehouse or bin-to-bin transfer requests'),
            ('transfer:approve', 'Approve Transfer', 'TRANSFER', 'APPROVE', 'Approve transfer requests'),
            ('transfer:dispatch', 'Dispatch Stock', 'TRANSFER', 'DISPATCH', 'Dispatch stock and move balances to in-transit'),
            ('transfer:receive', 'Receive Transferred Goods', 'TRANSFER', 'RECEIVE', 'Confirm destination receipt and log shortages'),
            ('procurement:view', 'View Procurement', 'PROCUREMENT', 'VIEW', 'View purchase requisitions and purchase orders'),
            ('procurement:create_pr', 'Create Purchase Requisition', 'PROCUREMENT', 'CREATE_PR', 'Submit departmental purchase requisitions'),
            ('procurement:create_po', 'Create Purchase Order', 'PROCUREMENT', 'CREATE_PO', 'Issue purchase orders to suppliers'),
            ('procurement:approve', 'Authorize Requisitions & Orders', 'PROCUREMENT', 'APPROVE', 'Approve procurement documents and budgets'),
            ('receiving:view', 'View Goods Inward', 'RECEIVING', 'VIEW', 'View GRNs and putaway queues'),
            ('receiving:create_grn', 'Generate GRN', 'RECEIVING', 'CREATE_GRN', 'Inspect delivery quantities and generate GRNs'),
            ('receiving:putaway', 'Execute Putaway', 'RECEIVING', 'PUTAWAY', 'Assign goods to storage bins and post receipt'),
            ('stock_count:view', 'View Stock Counts', 'STOCK_COUNT', 'VIEW', 'View cycle count sessions and variance calculations'),
            ('stock_count:conduct', 'Conduct Count', 'STOCK_COUNT', 'CONDUCT', 'Record floor physical count figures'),
            ('stock_count:approve', 'Authorize Variance Adjustments', 'STOCK_COUNT', 'APPROVE', 'Authorize variance reconciliation postings'),
            ('warehouse:view', 'View Hierarchy', 'WAREHOUSE', 'VIEW', 'View sites, warehouses, zones, racks, and bins'),
            ('warehouse:manage', 'Manage Topologies', 'WAREHOUSE', 'MANAGE', 'Create, edit, or deactivate warehouse bins and racks'),
            ('reports:view', 'View Reports & Valuation', 'REPORTS', 'VIEW', 'View inventory valuation and movement analytics'),
            ('reports:export', 'Export Data', 'REPORTS', 'EXPORT', 'Download CSV and audit records'),
            ('audit:view', 'Inspect Audit Logs', 'AUDIT', 'VIEW', 'View immutable system audit logs and change diffs'),
            ('users:view', 'View Organization & Staff', 'ORGANIZATION', 'VIEW', 'View staff directory, roles, and warehouse assignments'),
            ('users:manage', 'Manage Access & Roles', 'ORGANIZATION', 'MANAGE', 'Assign roles, permissions, and location access'),
        ]
        perm_map = {}
        for code, name, mod, act, desc in permissions_list:
            perm_map[code] = Permission.objects.create(code=code, name=name, module=mod, action=act, description=desc)

        matrix = {
            'ADMIN': list(perm_map.keys()),
            'INVENTORY_MANAGER': [
                'inventory:view', 'inventory:create', 'inventory:issue', 'inventory:adjust',
                'transfer:view', 'transfer:create', 'transfer:approve', 'receiving:view',
                'stock_count:view', 'stock_count:conduct', 'stock_count:approve',
                'warehouse:view', 'reports:view', 'reports:export', 'audit:view', 'users:view',
            ],
            'WAREHOUSE_MANAGER': [
                'inventory:view', 'inventory:create', 'inventory:issue',
                'transfer:view', 'transfer:create', 'transfer:approve', 'transfer:dispatch', 'transfer:receive',
                'receiving:view', 'receiving:create_grn', 'receiving:putaway',
                'stock_count:view', 'stock_count:conduct', 'warehouse:view', 'warehouse:manage',
                'reports:view', 'users:view',
            ],
            'WAREHOUSE_STAFF': [
                'inventory:view', 'transfer:view', 'transfer:dispatch', 'transfer:receive',
                'receiving:view', 'receiving:create_grn', 'receiving:putaway',
                'stock_count:view', 'stock_count:conduct', 'warehouse:view',
            ],
            'PROCUREMENT_OFFICER': [
                'inventory:view', 'procurement:view', 'procurement:create_pr', 'procurement:create_po',
                'receiving:view', 'reports:view',
            ],
            'DEPARTMENT_MANAGER': [
                'inventory:view', 'inventory:issue', 'procurement:view', 'procurement:create_pr',
                'procurement:approve', 'reports:view',
            ],
            'FINANCE_APPROVER': [
                'inventory:view', 'procurement:view', 'procurement:approve',
                'reports:view', 'reports:export', 'audit:view',
            ],
            'AUDITOR': [
                'inventory:view', 'transfer:view', 'procurement:view', 'receiving:view',
                'stock_count:view', 'warehouse:view', 'reports:view', 'reports:export',
                'audit:view', 'users:view',
            ],
        }
        for r_code, p_codes in matrix.items():
            role_obj = roles_map[r_code]
            for p_code in p_codes:
                RolePermission.objects.create(role=role_obj, permission=perm_map[p_code])

        # 4. Employees & Users (Default Password: Password123!)
        users_data = [
            ('admin', 'admin@apexerp.com', 'System', 'Administrator', dept_sc, 'ADMIN'),
            ('inv_manager', 'inventory.manager@apexerp.com', 'Suresh', 'Rao', dept_sc, 'INVENTORY_MANAGER'),
            ('wh_manager', 'warehouse.manager@apexerp.com', 'Vikram', 'Sharma', dept_ops, 'WAREHOUSE_MANAGER'),
            ('wh_staff', 'warehouse.staff@apexerp.com', 'Arun', 'Kumar', dept_ops, 'WAREHOUSE_STAFF'),
            ('proc_officer', 'procurement@apexerp.com', 'Meera', 'Nair', dept_proc, 'PROCUREMENT_OFFICER'),
            ('dept_manager', 'dept.head@apexerp.com', 'Rajesh', 'Iyer', dept_ops, 'DEPARTMENT_MANAGER'),
            ('fin_approver', 'finance@apexerp.com', 'Kavita', 'Menon', dept_fin, 'FINANCE_APPROVER'),
            ('auditor', 'auditor@apexerp.com', 'Priya', 'Sundaram', dept_audit, 'AUDITOR'),
        ]
        created_users = {}
        for uname, email, fname, lname, dept, role_code in users_data:
            emp = Employee.objects.create(
                company=company,
                department=dept,
                employee_code=f'EMP-{uname.upper()}',
                first_name=fname,
                last_name=lname,
                email=email,
                phone='+91 98400 12345',
                designation=role_code.replace('_', ' '),
            )
            user = User.objects.create_user(
                username=uname,
                email=email,
                password='Password123!',
                employee=emp,
                is_staff=(role_code == 'ADMIN'),
                is_superuser=(role_code == 'ADMIN'),
            )
            UserRole.objects.create(user=user, role=roles_map[role_code])
            created_users[uname] = user

        # 5. Warehouses, Zones, Racks, Bins
        wh_ambattur = Warehouse.objects.create(
            site=site_ambattur,
            code='WH-AMB-01',
            name='Ambattur Main Logistics Hub',
            warehouse_type='STANDARD',
            manager=created_users['wh_manager'],
            address='Building A, Ambattur Industrial Site',
        )
        wh_whitefield = Warehouse.objects.create(
            site=site_whitefield,
            code='WH-WHF-01',
            name='Whitefield Distribution Warehouse',
            warehouse_type='STANDARD',
            manager=created_users['wh_manager'],
            address='Sector 3, Whitefield Distribution Park',
        )

        for u in created_users.values():
            UserLocationAccess.objects.create(user=u, warehouse=wh_ambattur, site=site_ambattur, access_level='FULL')
            UserLocationAccess.objects.create(user=u, warehouse=wh_whitefield, site=site_whitefield, access_level='FULL')

        zone_raw = WarehouseZone.objects.create(warehouse=wh_ambattur, code='ZONE-A', name='Raw Materials & Parts', zone_type='STORAGE')
        zone_fg = WarehouseZone.objects.create(warehouse=wh_ambattur, code='ZONE-B', name='Finished Assembly Goods', zone_type='STORAGE')
        WarehouseZone.objects.create(warehouse=wh_ambattur, code='ZONE-REC', name='Goods Inward & Inspection', zone_type='RECEIVING')
        WarehouseZone.objects.create(warehouse=wh_ambattur, code='ZONE-DISP', name='Outbound Staging & Dispatch', zone_type='DISPATCH')
        wh2_zone = WarehouseZone.objects.create(warehouse=wh_whitefield, code='ZONE-W1', name='Main Distribution Bay', zone_type='STORAGE')

        rack_a01 = WarehouseRack.objects.create(zone=zone_raw, code='RACK-A01', name='High-Density Storage Rack A01', levels=4)
        WarehouseRack.objects.create(zone=zone_raw, code='RACK-A02', name='Bulk Components Rack A02', levels=4)
        rack_b01 = WarehouseRack.objects.create(zone=zone_fg, code='RACK-B01', name='Finished Assemblies Rack B01', levels=3)
        rack_w01 = WarehouseRack.objects.create(zone=wh2_zone, code='RACK-W01', name='Distribution Rack W01', levels=4)

        bin_a01_001 = WarehouseBin.objects.create(
            warehouse=wh_ambattur, rack=rack_a01, code='BIN-A01-001', name='Bin A01 Level 1 Bay 1', bin_type='STORAGE', max_weight=500, max_volume=2.5
        )
        bin_a01_002 = WarehouseBin.objects.create(
            warehouse=wh_ambattur, rack=rack_a01, code='BIN-A01-002', name='Bin A01 Level 1 Bay 2', bin_type='STORAGE', max_weight=500, max_volume=2.5
        )
        bin_b01_001 = WarehouseBin.objects.create(
            warehouse=wh_ambattur, rack=rack_b01, code='BIN-B01-001', name='Bin B01 Level 1 Pick Face', bin_type='PICKING', max_weight=300, max_volume=1.8
        )
        WarehouseBin.objects.create(
            warehouse=wh_ambattur, code='BIN-REC-001', name='Receiving Dock Bin 1', bin_type='RECEIVING', max_weight=2000, max_volume=10.0
        )
        WarehouseBin.objects.create(
            warehouse=wh_ambattur, code='BIN-DISP-001', name='Outbound Dispatch Bin 1', bin_type='DISPATCH', max_weight=2000, max_volume=10.0
        )
        bin_w01_001 = WarehouseBin.objects.create(
            warehouse=wh_whitefield, rack=rack_w01, code='BIN-W01-001', name='Whitefield Receiving & Storage Bin 01', bin_type='STORAGE', max_weight=1000, max_volume=5.0
        )

        # 6. UOM, Categories, Products, Suppliers
        uom_pcs = UnitOfMeasure.objects.create(code='PCS', name='Pieces', symbol='pcs', precision=0)
        UnitOfMeasure.objects.create(code='KG', name='Kilograms', symbol='kg', precision=2)
        UnitOfMeasure.objects.create(code='BOX', name='Carton Box (10 pcs)', symbol='box', precision=0, conversion_rate=10.0)

        cat_hw = ProductCategory.objects.create(code='CAT-IND-MECH', name='Mechanical & Precision Hardware', description='Bearings, valves, seals and mechanical fittings')
        cat_raw = ProductCategory.objects.create(code='CAT-RAW-MTL', name='Alloys & Raw Metals', description='Extrusions, rods, plates and sheets')
        cat_elec = ProductCategory.objects.create(code='CAT-ELEC', name='Electronics & Controllers', description='PCBs, sensors, MCUs and drivers')

        prod_bearing = Product.objects.create(
            sku='SKU-BRG-608ZZ', barcode='8901234567890', name='High-Precision Ball Bearing 608-ZZ',
            description='Double shielded chrome steel ball bearing 8x22x7mm for industrial motors',
            category=cat_hw, uom=uom_pcs, brand='SKF Dynamics', min_stock=50, max_stock=1000,
            reorder_level=100, is_batch_tracked=True, cost_price=4.5, selling_price=8.5,
        )
        prod_seal = Product.objects.create(
            sku='SKU-SEAL-HYD45', barcode='8901234567891', name='Hydraulic Piston Seal Nitrile 45mm',
            description='High-pressure oil-resistant hydraulic piston seal ring',
            category=cat_hw, uom=uom_pcs, brand='Freudenberg Industrial', min_stock=25, max_stock=500,
            reorder_level=50, cost_price=6.2, selling_price=12.0,
        )
        prod_alloy = Product.objects.create(
            sku='SKU-ALU-6061T6', barcode='8901234567892', name='Aluminium Extrusion Bar 6061-T6 (2m)',
            description='Aerospace-grade structural aluminium alloy round rod',
            category=cat_raw, uom=uom_pcs, brand='Hindalco Apex', min_stock=20, max_stock=300,
            reorder_level=40, is_batch_tracked=True, cost_price=28.0, selling_price=45.0,
        )
        prod_controller = Product.objects.create(
            sku='SKU-MCU-X900', barcode='8901234567893', name='Embedded Industrial Controller Board X900',
            description='ARM Cortex-M7 Industrial PLC Controller Module with CAN & Modbus',
            category=cat_elec, uom=uom_pcs, brand='Apex Electronics', min_stock=15, max_stock=200,
            reorder_level=30, is_serial_tracked=True, cost_price=110.0, selling_price=195.0,
        )

        sup_titan = Supplier.objects.create(
            code='SUP-TITAN-01', name='Titan Precision Bearings Ltd', contact_person='Karan Mehra',
            email='sales@titanbearings.com', phone='+91 22 6789 4000', address='Industrial Zone 4, Thane, Maharashtra',
            payment_terms='Net 30', rating=4.8,
        )
        Supplier.objects.create(
            code='SUP-ALU-CORP', name='Global Metals & Alloys Corp', contact_person='David Chen',
            email='orders@globalalloys.com', phone='+1 415 555 9812', address='Metals Park, Singapore 609912',
            payment_terms='Net 45', rating=4.6,
        )

        # 7. Approval Workflows
        wf_pr = ApprovalWorkflow.objects.create(
            name='Standard Purchase Requisition Workflow',
            document_type='PURCHASE_REQUISITION',
            description='Department Head approval followed by Finance review for requisitions over $1,000',
        )
        ApprovalStep.objects.create(
            workflow=wf_pr, step_order=1, step_name='Departmental Review',
            approver_role='DEPARTMENT_MANAGER', min_amount=0, max_amount=50000, is_final=False,
        )
        ApprovalStep.objects.create(
            workflow=wf_pr, step_order=2, step_name='Finance Budget Authorization',
            approver_role='FINANCE_APPROVER', min_amount=1000, is_final=True,
        )

        wf_trf = ApprovalWorkflow.objects.create(
            name='Inter-Warehouse Stock Transfer Workflow',
            document_type='STOCK_TRANSFER',
            description='Warehouse manager authorization for stock movement between facilities',
        )
        ApprovalStep.objects.create(
            workflow=wf_trf, step_order=1, step_name='Dispatch Warehouse Authorization',
            approver_role='WAREHOUSE_MANAGER', min_amount=0, is_final=True,
        )

        # 8. Initial Stock Balances & Ledger
        inv_mgr = created_users['inv_manager']
        initial_stocks = [
            ('TXN-INIT-0001', prod_bearing, wh_ambattur, bin_a01_001, 350, 'LOT-2026-BRG01', 'Initial verified stock intake into Bin A01-001'),
            ('TXN-INIT-0002', prod_bearing, wh_ambattur, bin_a01_002, 150, 'LOT-2026-BRG02', 'Secondary bin reserve for 608ZZ'),
            ('TXN-INIT-0003', prod_seal, wh_ambattur, bin_b01_001, 120, '', 'Primary picking face stock for seals'),
            ('TXN-INIT-0004', prod_alloy, wh_ambattur, bin_a01_002, 60, 'LOT-ALU-990', 'Aluminium rods in heavy storage rack'),
            ('TXN-INIT-0005', prod_controller, wh_ambattur, bin_b01_001, 8, '', 'Critical low stock for PLC units'),
        ]
        for txn_no, prod, wh, bin_obj, qty, batch, note in initial_stocks:
            StockMovement.objects.create(
                transaction_number=txn_no, product=prod, dest_warehouse=wh, dest_bin=bin_obj,
                quantity=qty, uom=uom_pcs, transaction_type='RECEIPT', reference_type='MANUAL',
                reference_id='INITIAL_STOCK_2026', batch_number=batch or None, performed_by=inv_mgr, notes=note,
            )
            StockBalance.objects.create(
                product=prod, warehouse=wh, bin=bin_obj, batch_number=batch, on_hand_qty=qty,
            )

        # 9. Demo PR, PO, Transfer
        pr_demo = PurchaseRequisition.objects.create(
            pr_number='PR-2026-0001', department=dept_ops, requested_by=created_users['dept_manager'],
            justification='Replenish low stock of industrial controller boards X900 for Assembly Line 2',
            status='APPROVED', total_estimated_cost=5500.0,
        )
        PurchaseRequisitionItem.objects.create(
            requisition=pr_demo, product=prod_controller, quantity=50,
            estimated_unit_cost=110.0, estimated_total_cost=5500.0, notes='Urgent line replenishment',
        )

        po_demo = PurchaseOrder.objects.create(
            po_number='PO-2026-0001', requisition=pr_demo, supplier=sup_titan, status='APPROVED',
            expected_delivery_date=timezone.now() + timedelta(days=7), total_amount=4500.0,
            notes='Regular replenishment purchase order', created_by=created_users['proc_officer'],
            approved_by=created_users['fin_approver'],
        )
        PurchaseOrderItem.objects.create(
            purchase_order=po_demo, product=prod_bearing, ordered_qty=1000, received_qty=200,
            unit_price=4.5, total_price=4500.0,
        )

        trf_demo = StockTransfer.objects.create(
            transfer_number='TRF-2026-0001', source_warehouse=wh_ambattur, dest_warehouse=wh_whitefield,
            status='IN_TRANSIT', requested_by=created_users['wh_manager'], approved_by=created_users['wh_manager'],
            reason='Regional depot replenishment for southern tech hub',
        )
        StockTransferItem.objects.create(
            stock_transfer=trf_demo, product=prod_bearing, source_bin=bin_a01_001, dest_bin=bin_w01_001,
            requested_qty=50, dispatched_qty=50, received_qty=0, status='DISPATCHED',
        )
        TransferDispatch.objects.create(
            stock_transfer=trf_demo, dispatched_by=created_users['wh_staff'],
            tracking_number='TRK-BLR-EXP-909', carrier='Apex Express Freight',
            notes='Scheduled delivery in 24 hours to Whitefield Bay',
        )

        AuditLog.objects.create(
            actor=created_users['admin'], action='SYSTEM_INIT', entity='SystemConfig',
            reference='SEED_DATA_V1',
            after_value=json.dumps({'message': 'Django ERP seeded with complete multi-tier hierarchy and stock ledgers'}),
        )
        Notification.objects.create(
            user=created_users['proc_officer'], title='Low Stock Alert: SKU-MCU-X900',
            message='Product SKU-MCU-X900 has fallen below reorder level (8 units remaining vs threshold 30).',
            type='ALERT', link='/products',
        )
        Notification.objects.create(
            user=created_users['wh_manager'], title='Transfer In-Transit: TRF-2026-0001',
            message='Dispatch completed from Ambattur to Whitefield (50 pcs 608-ZZ). Destination receipt pending.',
            type='INFO', link='/transfers',
        )

        self.stdout.write(self.style.SUCCESS('Enterprise ERP Database Seed successfully completed!'))
