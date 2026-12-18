# Enterprise Inventory & Warehouse Management ERP (Python / Django + DRF + Celery + PostgreSQL + Docker + React.js)

A complete enterprise multi-location warehouse & inventory ERP system built with **Django 5**, **Django REST Framework**, **PostgreSQL 15**, **Celery + Redis**, **Docker Compose**, and **React 18 (Vite + Tailwind CSS + TanStack Query)**.

---

## Architecture Overview

| Service | Technology | Port | Purpose |
| :--- | :--- | :---: | :--- |
| **`frontend`** | React 18, TypeScript, Vite, Tailwind, Nginx | `5174` | 14-page interactive ERP UI & `/api/` reverse proxy |
| **`backend`** | Python 3.12, Django 5, DRF, SimpleJWT, Gunicorn | `8000` | Modular REST APIs, ACID ledger (`transaction.atomic`), RBAC |
| **`celery_worker`** | Celery 5.4 Worker | — | Async audit logs, role-based notifications, low-stock scans |
| **`celery_beat`** | Celery Beat Scheduler | — | Periodic low-stock alerts, stale reservation expiry, daily valuation snapshots |
| **`postgres`** | PostgreSQL 15 Alpine | `5435` | Persistent relational store (56 normalized ERP tables) |
| **`redis`** | Redis 7 Alpine | `6380` | Celery message broker & result backend |

---

## Quick Start with Docker Compose

1. Navigate into the project directory:
   ```bash
   cd c:\Nandhu\Learning\projects\enterprise-erp-django
   ```
2. Copy environment configuration:
   ```bash
   cp .env.example .env
   ```
3. Build and start all 6 containers (`postgres`, `redis`, `backend`, `celery_worker`, `celery_beat`, `frontend`):
   ```bash
   docker compose up -d --build
   ```
   *(On startup, `backend` automatically runs `python manage.py migrate` and `python manage.py seed_erp`.)*

4. Access the application:
   - **Frontend UI:** `http://localhost:5174`
   - **Backend Healthcheck:** `http://localhost:8000/api/health`
   - **Swagger OpenAPI Docs:** `http://localhost:8000/api/docs`

---

## Demo User Accounts (Default Password: `Password123!`)

| Username | Role | Primary Responsibilities |
| :--- | :--- | :--- |
| `admin` | `ADMIN` | Full access across organization, topology, RBAC & security |
| `inv_manager` | `INVENTORY_MANAGER` | Stock balances, direct receipts, cycle counts & adjustments |
| `wh_manager` | `WAREHOUSE_MANAGER` | Zones, racks, bins, inbound receiving & transfers |
| `wh_staff` | `WAREHOUSE_STAFF` | GRN generation, bin putaway, floor cycle counts & issues |
| `proc_officer` | `PROCUREMENT_OFFICER` | Purchase requisitions, suppliers & purchase orders |
| `dept_manager` | `DEPARTMENT_MANAGER` | Tier-1 departmental requisition review & approvals |
| `fin_approver` | `FINANCE_APPROVER` | Tier-2 finance budget approvals & valuation reports |
| `auditor` | `AUDITOR` | Read-only ledger, audit trail & financial oversight |

---

## Running Backend Tests (`pytest-django`)

```bash
cd backend
pytest
```
Or inside Docker:
```bash
docker compose exec backend pytest
```
