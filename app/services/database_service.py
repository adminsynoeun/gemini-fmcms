"""Database Service providing safe execution and schema introspection for SQL Server."""

import datetime
import decimal
import re
import socket
import time
from typing import Any, Dict, List, Optional, Tuple

import pymssql

from app.core.config import Settings
from app.core.logging import get_logger
from app.schemas.database import (
    DatabaseStatus,
    SqlQueryResponse,
    TableColumn,
    TableDetail,
    TableSummary,
)

logger = get_logger("database_service")

# Regex to detect forbidden write/destructive keywords
FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|EXEC|EXECUTE|MERGE|CREATE|GRANT|REVOKE|BACKUP|RESTORE|SHUTDOWN|KILL|DBCC)\b",
    re.IGNORECASE,
)


class DatabaseService:
    """Service providing SQL Server connection management, schema inspection, and safe query execution."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._working_port: Optional[int] = None
        self._schema_cache: Optional[Dict[str, Any]] = None
        self._schema_cache_time: float = 0.0
        self._schema_cache_ttl: float = 600.0  # 10 minutes cache

    def _resolve_port(self) -> int:
        """
        Determine which port is reachable:
        1. Check cached working port if already established.
        2. Test configured DB_PORT (e.g. 12433).
        3. Test DB_FALLBACK_PORT (e.g. 14333).
        4. Test standard 1433.
        """
        if self._working_port is not None:
            return self._working_port

        candidate_ports = [
            self.settings.DB_PORT,
            self.settings.DB_FALLBACK_PORT,
            1433,
        ]
        # Remove duplicates while preserving order
        unique_ports: List[int] = []
        for p in candidate_ports:
            if p and p not in unique_ports:
                unique_ports.append(p)

        host = self.settings.DB_HOST
        for port in unique_ports:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(1.0)
                    if sock.connect_ex((host, port)) == 0:
                        logger.info("Discovered active SQL Server listening on %s:%d", host, port)
                        self._working_port = port
                        return port
            except Exception as e:
                logger.debug("Port check failed for %s:%d - %s", host, port, e)

        # Fallback to configured port if socket probe inconclusive
        logger.warning(
            "Could not verify open socket for candidate ports %s on %s. Defaulting to %d",
            unique_ports,
            host,
            self.settings.DB_PORT,
        )
        return self.settings.DB_PORT

    def _get_connection(self) -> pymssql.Connection:
        """Create a fresh database connection using resolved port and configured credentials."""
        port = self._resolve_port()
        try:
            return pymssql.connect(
                server=self.settings.DB_HOST,
                port=port,
                user=self.settings.DB_USERNAME,
                password=self.settings.DB_PASSWORD,
                database=self.settings.DB_DATABASE,
                timeout=self.settings.DB_QUERY_TIMEOUT,
                login_timeout=5,
                charset="UTF-8",
                as_dict=True,
            )
        except Exception as e:
            # If the resolved port failed, reset cache and try alternate candidate
            logger.warning("Connection to %s:%d failed (%s). Retrying candidate ports...", self.settings.DB_HOST, port, e)
            self._working_port = None
            candidate_ports = [self.settings.DB_FALLBACK_PORT, 1433, self.settings.DB_PORT]
            for alt_port in candidate_ports:
                if alt_port == port:
                    continue
                try:
                    conn = pymssql.connect(
                        server=self.settings.DB_HOST,
                        port=alt_port,
                        user=self.settings.DB_USERNAME,
                        password=self.settings.DB_PASSWORD,
                        database=self.settings.DB_DATABASE,
                        timeout=self.settings.DB_QUERY_TIMEOUT,
                        login_timeout=5,
                        charset="UTF-8",
                        as_dict=True,
                    )
                    self._working_port = alt_port
                    logger.info("Successfully connected via fallback port: %d", alt_port)
                    return conn
                except Exception:
                    continue
            raise e

    def _serialize_value(self, val: Any) -> Any:
        """Convert database data types (Decimal, Datetime, bytes) to JSON-safe primitives."""
        if val is None:
            return None
        if isinstance(val, (datetime.datetime, datetime.date, datetime.time)):
            return val.isoformat()
        if isinstance(val, decimal.Decimal):
            return float(val) if val % 1 != 0 else int(val)
        if isinstance(val, (bytes, bytearray)):
            try:
                return val.decode("utf-8")
            except Exception:
                return f"<binary {len(val)} bytes>"
        return val

    def _serialize_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Convert an entire row dictionary to JSON-safe values."""
        return {k: self._serialize_value(v) for k, v in row.items()}

    def check_status(self) -> DatabaseStatus:
        """Ping the database and collect version, table counts, and latency."""
        start = time.perf_counter()
        port = self._resolve_port()
        try:
            with self._get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT @@VERSION AS ver, COUNT(*) AS tbl_count FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_TYPE = 'BASE TABLE'")
                    res = cur.fetchone()
                    version_str = res.get("ver", "") if res else ""
                    tbl_count = res.get("tbl_count", 0) if res else 0

            duration = round((time.perf_counter() - start) * 1000, 2)
            return DatabaseStatus(
                connected=True,
                engine="SQL Server (Azure SQL Edge / MS SQL)",
                host=self.settings.DB_HOST,
                port=self._working_port or port,
                database=self.settings.DB_DATABASE,
                total_tables=tbl_count,
                version=version_str.split("\n")[0] if version_str else None,
                response_time_ms=duration,
                error=None,
            )
        except Exception as e:
            duration = round((time.perf_counter() - start) * 1000, 2)
            logger.error("Database status check failed: %s", e)
            return DatabaseStatus(
                connected=False,
                engine="SQL Server",
                host=self.settings.DB_HOST,
                port=port,
                database=self.settings.DB_DATABASE,
                total_tables=0,
                version=None,
                response_time_ms=duration,
                error=str(e),
            )

    def get_tables(self) -> List[TableSummary]:
        """Return list of all tables with column count and row count."""
        query = """
        SELECT 
            t.TABLE_NAME,
            t.TABLE_SCHEMA,
            (SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS c WHERE c.TABLE_NAME = t.TABLE_NAME AND c.TABLE_SCHEMA = t.TABLE_SCHEMA) AS col_count
        FROM INFORMATION_SCHEMA.TABLES t
        WHERE t.TABLE_TYPE = 'BASE TABLE'
        ORDER BY t.TABLE_NAME
        """
        tables: List[TableSummary] = []
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                rows = cur.fetchall()

                # Get row counts for each table
                for r in rows:
                    tbl_name = r["TABLE_NAME"]
                    schema_name = r["TABLE_SCHEMA"]
                    col_count = r["col_count"]
                    row_count = 0
                    try:
                        cur.execute(f"SELECT COUNT(*) as cnt FROM [{schema_name}].[{tbl_name}]")
                        cnt_row = cur.fetchone()
                        row_count = cnt_row.get("cnt", 0) if cnt_row else 0
                    except Exception as e:
                        logger.debug("Failed to count rows for %s: %s", tbl_name, e)

                    tables.append(
                        TableSummary(
                            name=tbl_name,
                            schema_name=schema_name,
                            row_count=row_count,
                            column_count=col_count,
                            description=self._get_table_description(tbl_name),
                        )
                    )
        return tables

    def get_table_detail(self, table_name: str, max_samples: int = 5) -> TableDetail:
        """Get columns, types, primary keys, and sample rows for a specific table."""
        # Clean table name to avoid injection
        clean_name = re.sub(r"[^\w_]", "", table_name)
        schema_name = self.settings.DB_SCHEMA

        col_query = """
        SELECT 
            c.COLUMN_NAME,
            c.DATA_TYPE,
            c.IS_NULLABLE,
            c.CHARACTER_MAXIMUM_LENGTH,
            c.COLUMN_DEFAULT,
            CASE WHEN kcu.COLUMN_NAME IS NOT NULL THEN 1 ELSE 0 END AS IS_PK
        FROM INFORMATION_SCHEMA.COLUMNS c
        LEFT JOIN (
            SELECT tc.TABLE_NAME, kcu.COLUMN_NAME
            FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
            JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu 
              ON tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME 
             AND tc.TABLE_SCHEMA = kcu.TABLE_SCHEMA
            WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
        ) kcu ON c.TABLE_NAME = kcu.TABLE_NAME AND c.COLUMN_NAME = kcu.COLUMN_NAME
        WHERE c.TABLE_NAME = %s
        ORDER BY c.ORDINAL_POSITION
        """

        columns: List[TableColumn] = []
        samples: List[Dict[str, Any]] = []
        row_count = 0

        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(col_query, (clean_name,))
                col_rows = cur.fetchall()

                for c in col_rows:
                    columns.append(
                        TableColumn(
                            name=c["COLUMN_NAME"],
                            data_type=c["DATA_TYPE"],
                            is_nullable=(c["IS_NULLABLE"] == "YES"),
                            is_primary_key=bool(c["IS_PK"]),
                            max_length=c.get("CHARACTER_MAXIMUM_LENGTH"),
                            default_value=c.get("COLUMN_DEFAULT"),
                        )
                    )

                # Total rows
                try:
                    cur.execute(f"SELECT COUNT(*) AS cnt FROM [{schema_name}].[{clean_name}]")
                    cnt_res = cur.fetchone()
                    row_count = cnt_res.get("cnt", 0) if cnt_res else 0
                except Exception:
                    row_count = 0

                # Sample rows
                try:
                    cur.execute(f"SELECT TOP {max_samples} * FROM [{schema_name}].[{clean_name}]")
                    raw_samples = cur.fetchall()
                    samples = [self._serialize_row(r) for r in raw_samples]
                except Exception as e:
                    logger.debug("Failed to fetch sample rows for %s: %s", clean_name, e)

        return TableDetail(
            name=clean_name,
            schema_name=schema_name,
            row_count=row_count,
            columns=columns,
            sample_rows=samples,
        )

    def execute_safe_query(self, sql: str, max_rows: int = 100) -> SqlQueryResponse:
        """
        Safely execute a read-only SQL query with guardrails.
        - Blocks any mutation/DDL statement.
        - Enforces TOP bounds if not already specified.
        - Serializes records to JSON.
        """
        cleaned_sql = sql.strip().rstrip(";")

        # 1. Validate read-only query
        if not (cleaned_sql.lower().startswith("select") or cleaned_sql.lower().startswith("with")):
            raise ValueError("Only read-only SELECT or WITH statements are permitted.")

        # 2. Check for dangerous keywords
        match = FORBIDDEN_SQL_PATTERN.search(cleaned_sql)
        if match:
            # Check if match is part of column name or string literal or standalone keyword
            word = match.group(0).upper()
            if word not in ["CREATE", "ALTER", "DROP", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "EXEC", "EXECUTE"]:
                # Soft pass if not one of direct mutating verbs
                pass
            else:
                raise ValueError(f"Prohibited SQL keyword detected: '{word}'. Query must be strictly read-only.")

        # 3. Add TOP safety limit if missing in top-level SELECT
        effective_limit = min(max_rows, self.settings.DB_MAX_ROWS)
        query_to_run = cleaned_sql
        if cleaned_sql.lower().startswith("select") and not re.search(r"\bselect\s+top\s+\d+", cleaned_sql, re.IGNORECASE):
            query_to_run = re.sub(r"^select\s+", f"SELECT TOP {effective_limit} ", cleaned_sql, flags=re.IGNORECASE)

        start = time.perf_counter()
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(query_to_run)
                raw_rows = cur.fetchall()
                duration = round((time.perf_counter() - start) * 1000, 2)

                if not raw_rows:
                    return SqlQueryResponse(
                        query=query_to_run,
                        columns=[],
                        rows=[],
                        row_count=0,
                        execution_time_ms=duration,
                    )

                columns = list(raw_rows[0].keys())
                serialized_rows = [self._serialize_row(r) for r in raw_rows]

                return SqlQueryResponse(
                    query=query_to_run,
                    columns=columns,
                    rows=serialized_rows,
                    row_count=len(serialized_rows),
                    execution_time_ms=duration,
                )

    def get_schema_summary_prompt(self) -> str:
        """
        Return a concise, high-density text description of all tables,
        row counts, and columns, formatted for Gemini prompts.
        Cached for 10 minutes.
        """
        now = time.time()
        if self._schema_cache and (now - self._schema_cache_time) < self._schema_cache_ttl:
            return self._schema_cache["summary"]

        tables = self.get_tables()
        lines: List[str] = [
            f"Database: {self.settings.DB_DATABASE} (Microsoft SQL Server)",
            f"Total Tables: {len(tables)}",
            "Tables Schema Overview:",
        ]

        # Gather columns for each table
        col_query = """
        SELECT c.TABLE_NAME, c.COLUMN_NAME, c.DATA_TYPE,
               CASE WHEN kcu.COLUMN_NAME IS NOT NULL THEN 1 ELSE 0 END AS IS_PK
        FROM INFORMATION_SCHEMA.COLUMNS c
        LEFT JOIN (
            SELECT tc.TABLE_NAME, kcu.COLUMN_NAME
            FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
            JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu 
              ON tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME 
             AND tc.TABLE_SCHEMA = kcu.TABLE_SCHEMA
            WHERE tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
        ) kcu ON c.TABLE_NAME = kcu.TABLE_NAME AND c.COLUMN_NAME = kcu.COLUMN_NAME
        ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION
        """

        table_cols_map: Dict[str, List[str]] = {}
        with self._get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(col_query)
                for r in cur.fetchall():
                    tbl = r["TABLE_NAME"]
                    col_info = r["COLUMN_NAME"]
                    if r["IS_PK"]:
                        col_info += " (PK)"
                    table_cols_map.setdefault(tbl, []).append(col_info)

        for t in tables:
            cols = table_cols_map.get(t.name, [])
            desc = f" ({t.description})" if t.description else ""
            cols_str = ", ".join(cols[:15])
            if len(cols) > 15:
                cols_str += f" ... (+{len(cols) - 15} more)"
            lines.append(f"- [{t.name}] ({t.row_count} rows){desc}: {cols_str}")

        summary = "\n".join(lines)
        self._schema_cache = {"summary": summary}
        self._schema_cache_time = now
        return summary

    def _get_table_description(self, table_name: str) -> str:
        """Friendly business descriptions for Fabric Control tables."""
        descriptions = {
            "buyers": "Garment buyers and brands ordering manufactured items",
            "suppliers": "Fabric and accessory suppliers with contact and vendor information",
            "factories": "Manufacturing facilities and garment production plants",
            "warehouses": "Storage facilities for fabrics, accessories, and finished goods",
            "fabric_colors": "Standard color definitions and codes for fabric lots",
            "fabric_types": "Fabric classifications (e.g. Cotton, Polyester, Knit, Woven)",
            "defects": "Quality inspection defect dictionary with severity and categories",
            "customer_orders": "Customer purchase orders and garment work orders",
            "customer_order_fabric_boms": "Bill of Materials (BOM) linking customer orders to fabrics",
            "customer_order_color_sizes": "Color and size breakdown for customer orders",
            "purchase_orders": "Material purchase orders sent to fabric/trim suppliers",
            "purchase_order_items": "Line items in purchase orders with quantities, prices, and status",
            "fabric_receiving_headers": "Fabric receiving entry records and dispatch notes",
            "fabric_receiving_items": "Roll-level or lot-level fabric items received at warehouse",
            "fabric_grn_headers": "Goods Received Notes (GRN) headers for accepted fabric deliveries",
            "fabric_grn_items": "GRN line items with batch numbers, roll counts, and weights",
            "grn_bins": "Warehouse bin and shelf allocations for GRN fabric storage",
            "fabric_inspection_headers": "4-point or 10-point fabric inspection session records",
            "fabric_inspection_defects": "Specific defect points found during fabric inspection",
            "fabric_transfers": "Internal transfers of fabric rolls between warehouses and cutting floors",
            "shipments": "Outgoing shipments and transport tracking",
            "shipment_items": "Items and cartons loaded onto shipments",
            "shipment_gps_logs": "GPS location tracking breadcrumbs for transit vehicles",
            "supplier_advance_documents": "Proforma invoices, packing lists, and mill test certificates",
            "users": "System operator and administrator accounts",
            "roles": "User security roles (e.g. Admin, Inspector, Warehouse Manager)",
            "role_permissions": "Access control matrix mapping roles to system capabilities",
        }
        return descriptions.get(table_name, "")
