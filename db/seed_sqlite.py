"""Deterministic SQLite schema initialization and seed data generator."""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path
from typing import Any

PRODUCTS_SEED: list[tuple[int, str, str, str, float, float]] = [
    (1, "SKU-SAAS-001", "Gestor Core Cloud", "SaaS", 450.00, 90.00),
    (2, "SKU-SAAS-002", "Gestor Enterprise Suite", "SaaS", 1200.00, 210.00),
    (3, "SKU-SAAS-003", "DataSync API Connector", "SaaS", 280.00, 55.00),
    (4, "SKU-HW-001", "Edge Gateway Pro", "Hardware", 890.00, 520.00),
    (5, "SKU-HW-002", "Smart POS Terminal", "Hardware", 640.00, 380.00),
    (6, "SKU-HW-003", "IoT Telemetry Hub", "Hardware", 520.00, 295.00),
    (7, "SKU-SVC-001", "Onboarding & Migration", "Services", 1500.00, 750.00),
    (8, "SKU-SVC-002", "Dedicated TAM Retainer", "Services", 2200.00, 1150.00),
    (9, "SKU-SVC-003", "Custom BI Workshop", "Services", 950.00, 420.00),
    (10, "SKU-AN-001", "Predictive Churn Module", "Analytics", 780.00, 160.00),
    (11, "SKU-AN-002", "AI Revenue Copilot", "Analytics", 990.00, 195.00),
    (12, "SKU-AN-003", "Executive KPI Pack", "Analytics", 560.00, 110.00),
]

CUSTOMERS_SEED: list[tuple[int, str, str, str, str, int]] = [
    # Sudeste
    (1, "Vanguarda Varejo Ltda", "Enterprise", "Sudeste", "2024-03-10", 0),
    (2, "Paulista Logística SA", "Enterprise", "Sudeste", "2024-06-15", 0),
    (3, "Carioca Tech Solutions", "Mid-Market", "Sudeste", "2025-01-20", 0),
    (4, "Minas Industrial Corp", "Mid-Market", "Sudeste", "2025-04-08", 0),
    (5, "Belo Horizonte Digital", "SMB", "Sudeste", "2025-09-12", 1),
    # Sul
    (6, "Araucária Agritech SA", "Enterprise", "Sul", "2024-05-11", 0),
    (7, "Porto Alegre Finanças", "Mid-Market", "Sul", "2024-11-03", 0),
    (8, "Curitiba Sistemas Ltda", "Mid-Market", "Sul", "2025-02-18", 0),
    (9, "Floripa Cloud Studio", "SMB", "Sul", "2025-07-25", 0),
    (10, "Serra Gaúcha Alimentos", "SMB", "Sul", "2025-10-04", 1),
    # Nordeste
    (11, "Recife Porto Digital", "Enterprise", "Nordeste", "2024-07-19", 0),
    (12, "Salvador Energia SA", "Enterprise", "Nordeste", "2024-12-01", 0),
    (13, "Fortaleza Commerce", "Mid-Market", "Nordeste", "2025-03-14", 0),
    (14, "Natal Turismo Tech", "SMB", "Nordeste", "2025-08-09", 0),
    (15, "Maceió Distribuidora", "SMB", "Nordeste", "2025-11-22", 1),
    # North America
    (16, "Apex Retail Group", "Enterprise", "North America", "2024-02-14", 0),
    (17, "Hudson Valley Logistics", "Enterprise", "North America", "2024-09-28", 0),
    (18, "Austin Cloud Works", "Mid-Market", "North America", "2025-01-11", 0),
    (19, "Pacific Coast Foods", "Mid-Market", "North America", "2025-05-16", 0),
    (20, "Maple Leaf Ventures", "SMB", "North America", "2025-10-30", 1),
    # Europe
    (21, "Nordic Maritime AS", "Enterprise", "Europe", "2024-04-05", 0),
    (22, "Rheinland Industrie GmbH", "Enterprise", "Europe", "2024-08-22", 0),
    (23, "Iberia Mobility SL", "Mid-Market", "Europe", "2025-03-03", 0),
    (24, "Alpine Health Systems", "Mid-Market", "Europe", "2025-06-19", 0),
    (25, "Thames Boutique Retail", "SMB", "Europe", "2025-11-05", 0),
]

REGIONS = ["Sudeste", "Sul", "Nordeste", "North America", "Europe"]
_REGION_VOLUME_MULTIPLIER = {
    "Sudeste": 1.35,
    "North America": 1.25,
    "Europe": 1.10,
    "Sul": 0.95,
    "Nordeste": 0.85,
}
_REGION_BASE_CUSTOMERS = {
    "Sudeste": 140,
    "North America": 125,
    "Europe": 110,
    "Sul": 95,
    "Nordeste": 80,
}
_REGION_BASE_CHURN = {
    "Sudeste": 0.024,
    "North America": 0.021,
    "Europe": 0.019,
    "Sul": 0.028,
    "Nordeste": 0.034,
}


def build_seed_dataset() -> dict[str, list[tuple[Any, ...]]]:
    """Generate deterministic 12-month (2026) analytics seed data."""
    rng = random.Random(20260101)
    product_map = {p[0]: p for p in PRODUCTS_SEED}
    customers_by_region: dict[str, list[tuple[int, str, str, str, str, int]]] = {
        r: [] for r in REGIONS
    }
    for cust in CUSTOMERS_SEED:
        customers_by_region[cust[3]].append(cust)

    sales_rows: list[tuple[int, str, int, int, str, int, float, float, float]] = []
    kpi_rows: list[tuple[str, str, float, float, float, int, float]] = []

    sale_id = 1
    discounts = (0.0, 0.0, 5.0, 10.0, 15.0)
    seasonal_factors = [
        0.92, 0.95, 1.00, 1.04, 1.08, 1.12,
        1.05, 1.07, 1.14, 1.18, 1.26, 1.32,
    ]

    for month_idx in range(1, 13):
        month_str = f"2026-{month_idx:02d}"
        season = seasonal_factors[month_idx - 1]

        for region in REGIONS:
            region_customers = customers_by_region[region]
            region_mult = _REGION_VOLUME_MULTIPLIER[region]
            region_rev = 0.0
            region_cost = 0.0

            # 5 transactions per region per month = 25/month = 300/year
            for tx_idx in range(5):
                customer = region_customers[(month_idx + tx_idx) % len(region_customers)]
                product_id = ((month_idx * 3 + tx_idx * 5 + REGIONS.index(region)) % 12) + 1
                _, _, _, _, unit_price, unit_cost = product_map[product_id]

                day = min(28, 3 + tx_idx * 5 + rng.randint(0, 2))
                sale_date = f"{month_str}-{day:02d}"

                base_qty = rng.randint(4, 18)
                if customer[2] == "Enterprise":
                    base_qty += 8
                elif customer[2] == "Mid-Market":
                    base_qty += 3

                quantity = max(1, round(base_qty * season * region_mult))
                discount_pct = rng.choice(discounts)
                revenue = round(quantity * unit_price * (1.0 - discount_pct / 100.0), 2)
                cost = round(quantity * unit_cost, 2)

                sales_rows.append(
                    (
                        sale_id,
                        sale_date,
                        customer[0],
                        product_id,
                        region,
                        quantity,
                        revenue,
                        cost,
                        discount_pct,
                    )
                )
                sale_id += 1
                region_rev += revenue
                region_cost += cost

            region_rev = round(region_rev, 2)
            region_cost = round(region_cost, 2)
            gross_margin = (
                round((region_rev - region_cost) / region_rev, 4)
                if region_rev > 0
                else 0.0
            )
            active_customers = round(
                _REGION_BASE_CUSTOMERS[region] * (1.0 + 0.018 * (month_idx - 1))
            )
            churn_jitter = rng.uniform(-0.003, 0.003)
            churn_rate = round(max(0.005, _REGION_BASE_CHURN[region] + churn_jitter), 4)

            kpi_rows.append(
                (
                    month_str,
                    region,
                    region_rev,
                    region_cost,
                    gross_margin,
                    active_customers,
                    churn_rate,
                )
            )

    return {
        "products": list(PRODUCTS_SEED),
        "customers": list(CUSTOMERS_SEED),
        "sales": sales_rows,
        "monthly_kpis": kpi_rows,
    }


SQLITE_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS products (
    product_id INTEGER PRIMARY KEY,
    sku TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_price REAL NOT NULL,
    unit_cost REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    segment TEXT NOT NULL,
    region TEXT NOT NULL,
    created_at TEXT NOT NULL,
    is_churned INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sales (
    sale_id INTEGER PRIMARY KEY,
    sale_date TEXT NOT NULL,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    region TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    revenue REAL NOT NULL,
    cost REAL NOT NULL,
    discount_pct REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS monthly_kpis (
    month TEXT NOT NULL,
    region TEXT NOT NULL,
    revenue REAL NOT NULL,
    cost REAL NOT NULL,
    gross_margin REAL NOT NULL,
    active_customers INTEGER NOT NULL,
    churn_rate REAL NOT NULL,
    PRIMARY KEY (month, region)
);

CREATE INDEX IF NOT EXISTS idx_sales_date ON sales(sale_date);
CREATE INDEX IF NOT EXISTS idx_sales_region ON sales(region);
CREATE INDEX IF NOT EXISTS idx_sales_product ON sales(product_id);
CREATE INDEX IF NOT EXISTS idx_sales_customer ON sales(customer_id);
"""


def ensure_sqlite_db(db_path: str) -> str:
    """Create and populate the SQLite analytics database if not already populated."""
    path = Path(db_path)
    if path.parent and str(path.parent) != ".":
        path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(SQLITE_SCHEMA_SQL)

        cur = conn.cursor()
        counts = {
            table: cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("products", "customers", "sales", "monthly_kpis")
        }
        if all(count > 0 for count in counts.values()):
            return str(path)

        dataset = build_seed_dataset()
        with conn:
            conn.execute("DELETE FROM sales")
            conn.execute("DELETE FROM monthly_kpis")
            conn.execute("DELETE FROM customers")
            conn.execute("DELETE FROM products")

            conn.executemany(
                "INSERT INTO products (product_id, sku, name, category, unit_price, unit_cost) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                dataset["products"],
            )
            conn.executemany(
                "INSERT INTO customers (customer_id, name, segment, region, created_at, is_churned) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                dataset["customers"],
            )
            conn.executemany(
                "INSERT INTO sales (sale_id, sale_date, customer_id, product_id, region, "
                "quantity, revenue, cost, discount_pct) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                dataset["sales"],
            )
            conn.executemany(
                "INSERT INTO monthly_kpis (month, region, revenue, cost, gross_margin, "
                "active_customers, churn_rate) VALUES (?, ?, ?, ?, ?, ?, ?)",
                dataset["monthly_kpis"],
            )
    finally:
        conn.close()

    return str(path)
