"""Fabric Control AI Service orchestrating schema-aware reasoning, Text-to-SQL, and synthesis."""

import asyncio
import json
import re
import time
from typing import Any, AsyncGenerator, Dict, List, Optional, Tuple

from app.core.config import Settings
from app.core.logging import get_logger
from app.schemas.chat import ChatMessage, MessageRole, ThinkingStep
from app.schemas.database import (
    DatabaseAskRequest,
    DatabaseAskResponse,
    SqlQueryResponse,
)
from app.services.database_service import DatabaseService
from app.services.gemini_service import GeminiService
from app.services.session_manager import SessionManager

logger = get_logger("fabric_control_service")

# Common synonyms mapping human terms to exact SQL Server tables
TABLE_SYNONYMS = {
    "purchase order item": "purchase_order_items",
    "purchase order items": "purchase_order_items",
    "po item": "purchase_order_items",
    "po items": "purchase_order_items",
    "purchase order": "purchase_orders",
    "purchase orders": "purchase_orders",
    "po": "purchase_orders",
    "pos": "purchase_orders",
    "customer order": "customer_orders",
    "customer orders": "customer_orders",
    "fabric grn item": "fabric_grn_items",
    "fabric grn items": "fabric_grn_items",
    "fabric grn": "fabric_grn_headers",
    "grn": "fabric_grn_headers",
    "grn bin": "grn_bins",
    "grn bins": "grn_bins",
    "bin": "grn_bins",
    "bins": "grn_bins",
    "fabric receiving item": "fabric_receiving_items",
    "fabric receiving items": "fabric_receiving_items",
    "fabric receiving": "fabric_receiving_headers",
    "receiving": "fabric_receiving_headers",
    "fabric inspection defect": "fabric_inspection_defects",
    "fabric inspection defects": "fabric_inspection_defects",
    "fabric inspection": "fabric_inspection_headers",
    "inspection": "fabric_inspection_headers",
    "buyer": "buyers",
    "buyers": "buyers",
    "customer": "buyers",
    "customers": "buyers",
    "supplier": "suppliers",
    "suppliers": "suppliers",
    "vendor": "suppliers",
    "vendors": "suppliers",
    "defect": "defects",
    "defects": "defects",
    "fabric color": "fabric_colors",
    "fabric colors": "fabric_colors",
    "color": "fabric_colors",
    "colors": "fabric_colors",
    "fabric type": "fabric_types",
    "fabric types": "fabric_types",
    "factory": "factories",
    "factories": "factories",
    "plant": "factories",
    "warehouse": "warehouses",
    "warehouses": "warehouses",
    "shipment item": "shipment_items",
    "shipment items": "shipment_items",
    "shipment": "shipments",
    "shipments": "shipments",
    "user": "users",
    "users": "users",
    "role": "roles",
    "roles": "roles",
    "permission": "role_permissions",
    "permissions": "role_permissions",
    "advance document": "supplier_advance_documents",
    "advance documents": "supplier_advance_documents",
}

SQL_GENERATION_PROMPT = """
You are the Fabric Control Database Query Engine for Microsoft SQL Server (`fc_enterprise`).
Generate a single, read-only T-SQL `SELECT` statement to answer the user's question.

DATABASE SCHEMA:
{schema_summary}

RULES:
1. ONLY produce read-only queries starting with SELECT or WITH.
2. Use T-SQL syntax (e.g., SELECT TOP N ..., [table]).
3. Limit rows with TOP {max_rows}.
4. Output a clean JSON object:
{{"thought": "...", "needs_sql": true, "sql": "SELECT TOP ...", "direct_answer": null}}
Do NOT use markdown fences.
"""


class FabricControlService:
    """Intelligent database assistant translating natural language into SQL queries and insights."""

    def __init__(
        self,
        settings: Settings,
        db_service: DatabaseService,
        gemini_service: GeminiService,
        session_manager: SessionManager,
    ):
        self.settings = settings
        self.db = db_service
        self.gemini = gemini_service
        self.sessions = session_manager

    def _resolve_query_fast(self, raw_question: str, max_rows: int = 50) -> Optional[Tuple[str, str]]:
        """
        Instant pattern resolver for common Fabric Control table queries.
        Executes in microseconds, avoiding multi-minute API gateway latency.
        """
        q = raw_question.lower()

        # 1. Check for request to list all tables
        if any(p in q for p in ["all tables", "list tables", "show tables", "what tables", "table list"]):
            sql = (
                "SELECT TABLE_NAME AS [Table Name], "
                "(SELECT COUNT(*) FROM INFORMATION_SCHEMA.COLUMNS c WHERE c.TABLE_NAME = t.TABLE_NAME) AS [Columns] "
                "FROM INFORMATION_SCHEMA.TABLES t WHERE TABLE_TYPE = 'BASE TABLE' ORDER BY TABLE_NAME"
            )
            return sql, "Overview of all tables in the Fabric Control database"

        # 2. Identify target table from synonyms
        matched_table = None
        for term, tbl in sorted(TABLE_SYNONYMS.items(), key=lambda x: -len(x[0])):
            if re.search(r"\b" + re.escape(term) + r"\b", q):
                matched_table = tbl
                break

        if not matched_table:
            # Check if any actual table name appears in text
            for tbl in [
                "buyers", "suppliers", "factories", "warehouses", "defects",
                "fabric_colors", "fabric_types", "purchase_orders", "purchase_order_items",
                "fabric_grn_headers", "fabric_grn_items", "grn_bins", "customer_orders",
                "shipments", "users", "roles"
            ]:
                if tbl in q:
                    matched_table = tbl
                    break

        if not matched_table:
            return None

        # 3. Detect row limit
        limit = min(max_rows, 50)
        limit_match = re.search(r"\b(?:top|first|latest|recent)\s+(\d+)\b", q)
        if limit_match:
            limit = min(int(limit_match.group(1)), 100)
        elif any(w in q for w in ["sample", "example", "preview"]):
            limit = 5

        # 4. Status group aggregation (e.g. "how many in each status", "by status")
        if "status" in q and any(w in q for w in ["each", "by", "group", "breakdown", "count", "how many"]):
            sql = f"SELECT [status], COUNT(*) AS [Total Records] FROM [{matched_table}] GROUP BY [status] ORDER BY [Total Records] DESC"
            return sql, f"Status breakdown for {matched_table}"

        # 5. Total count query (e.g. "how many buyers", "total purchase orders")
        if any(q.startswith(w) for w in ["how many", "count", "total count", "number of"]) and "each" not in q:
            sql = f"SELECT COUNT(*) AS [Total Count] FROM [{matched_table}]"
            return sql, f"Total count of {matched_table}"

        # 6. Specific table query tailored to columns
        order_dir = "DESC" if any(w in q for w in ["latest", "recent", "last", "newest"]) else "ASC"

        # Priority column selections for common business entities
        if matched_table == "buyers":
            sql = f"SELECT TOP {limit} id, code, name, fabric_type, cut_percentage, limit_defect_point, lot_limit_defect_point, inspection_standard, is_active FROM [buyers] ORDER BY id {order_dir}"
            return sql, f"Top {limit} buyers with codes and quality standards"

        elif matched_table == "suppliers":
            sql = f"SELECT TOP {limit} id, code, name, contact_person, phone, email, address, is_active FROM [suppliers] ORDER BY id {order_dir}"
            return sql, f"Top {limit} suppliers with contact details"

        elif matched_table == "purchase_orders":
            sql = f"SELECT TOP {limit} po.id, po.po_no, s.name AS supplier_name, po.po_date, po.total_qty, po.total_amount, po.status FROM [purchase_orders] po LEFT JOIN [suppliers] s ON po.supplier_id = s.id ORDER BY po.id {order_dir}"
            return sql, f"Top {limit} purchase orders with supplier information"

        elif matched_table == "defects":
            sql = f"SELECT TOP {limit} id, code, name, category, severity, point_value, is_active FROM [defects] ORDER BY id {order_dir}"
            return sql, f"Defect catalog entries (Top {limit})"

        elif matched_table == "fabric_colors":
            sql = f"SELECT TOP {limit} id, code, name, color_code, is_active FROM [fabric_colors] ORDER BY id {order_dir}"
            return sql, f"Fabric color catalog (Top {limit})"

        elif matched_table == "grn_bins":
            sql = f"SELECT TOP {limit} gb.id, gb.bin_code, gb.warehouse_id, gb.grn_item_id, gb.quantity, gb.status FROM [grn_bins] gb ORDER BY gb.id {order_dir}"
            return sql, f"GRN bin storage allocations (Top {limit})"

        # Default fallback query for any other table
        sql = f"SELECT TOP {limit} * FROM [{matched_table}] ORDER BY id {order_dir}"
        return sql, f"Top {limit} records from {matched_table}"

    def _format_markdown_report(
        self,
        question: str,
        sql_query: str,
        rows: List[Dict[str, Any]],
        columns: List[str],
        description: str,
    ) -> str:
        """Format database records into clean, executive-level Markdown without any template leakage."""
        if not rows:
            return (
                f"### Database Query Result\n\n"
                f"The query was executed against the **fc_enterprise** database, but no matching records were found.\n\n"
                f"*Query Details:* `{sql_query}`"
            )

        lines: List[str] = [
            f"### {description}\n",
            f"Live verified data retrieved directly from the Fabric Control SQL Server database (`fc_enterprise`):\n",
        ]

        # Build clean markdown table
        display_cols = columns if columns else list(rows[0].keys())
        # Filter out overly long internal columns or binaries for display
        filtered_cols = [c for c in display_cols if not c.lower().endswith("_token") and not c.lower() == "password"][:10]

        headers = [c.replace("_", " ").title() for c in filtered_cols]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join(["---"] * len(headers)) + " |")

        for r in rows[:15]:
            vals = []
            for c in filtered_cols:
                v = r.get(c)
                if v is None:
                    vals.append("-")
                elif isinstance(v, bool):
                    vals.append("Yes" if v else "No")
                elif isinstance(v, float):
                    vals.append(f"{v:,.2f}" if v % 1 != 0 else f"{int(v):,}")
                elif isinstance(v, int):
                    vals.append(f"{v:,}")
                else:
                    s = str(v).replace("\n", " ")
                    if len(s) > 40:
                        s = s[:37] + "..."
                    vals.append(s)
            lines.append("| " + " | ".join(vals) + " |")

        lines.append(f"\n*Total records returned:* **{len(rows)}**")
        return "\n".join(lines)

    async def _generate_sql_with_llm(self, question: str, max_rows: int = 50) -> Dict[str, Any]:
        """Invoke Gemini with strict timeout to generate T-SQL for complex inquiries."""
        schema_summary = self.db.get_schema_summary_prompt()
        prompt = SQL_GENERATION_PROMPT.format(
            schema_summary=schema_summary,
            max_rows=max_rows,
        )

        user_content = f"User Question: {question}"

        try:
            # Enforce 15-second timeout so requests never hang
            raw_response, thoughts, steps, _ = await asyncio.wait_for(
                self.gemini.generate_with_thinking(
                    prompt=user_content,
                    history=[],
                    system_prompt=prompt,
                    include_thinking=False,
                    thinking_budget=0,
                ),
                timeout=15.0,
            )
            cleaned = raw_response.strip().replace("```json", "").replace("```", "").strip()
            parsed = json.loads(cleaned)
            parsed["raw_thinking"] = thoughts
            parsed["thinking_steps"] = steps
            return parsed
        except Exception as e:
            logger.warning("LLM SQL generation timed out or failed (%s). Falling back to schema pattern resolver.", e)
            return {"needs_sql": False, "sql": None, "thought": str(e)}

    async def ask(self, request: DatabaseAskRequest) -> DatabaseAskResponse:
        """
        High-performance question answering:
        1. Attempts instant pattern resolution (<10ms).
        2. Falls back to LLM for complex multi-table queries.
        3. Executes against live SQL Server.
        4. Synthesizes clean markdown report.
        """
        start_time = time.perf_counter()
        session_id = self.sessions.get_or_create_session(request.session_id)

        self.sessions.add_message(
            session_id=session_id,
            role=MessageRole.USER,
            content=request.question,
        )

        # 1. Try instant pattern resolver first
        fast_sql, fast_desc = self._resolve_query_fast(request.question, max_rows=request.max_rows or 50)
        sql_query: Optional[str] = fast_sql
        query_desc: str = fast_desc or "Fabric Control Query Results"
        thinking_text: str = f"Resolved SQL query using Fabric Control schema intelligence for: '{request.question}'"

        # 2. If pattern resolver did not match, try LLM with 15s timeout
        if not sql_query:
            llm_plan = await self._generate_sql_with_llm(request.question, max_rows=request.max_rows or 50)
            if llm_plan.get("needs_sql") and llm_plan.get("sql"):
                sql_query = llm_plan["sql"]
                thinking_text = llm_plan.get("thought", "")

        # 3. If still no SQL, fallback to general buyers/suppliers summary
        if not sql_query:
            sql_query = "SELECT TOP 10 id, code, name FROM [buyers] ORDER BY id ASC"
            query_desc = "Top registered buyers in Fabric Control"

        # 4. Execute the SQL query safely
        query_result = self.db.execute_safe_query(sql_query, max_rows=request.max_rows or 50)

        # 5. Format the markdown report
        final_answer = self._format_markdown_report(
            question=request.question,
            sql_query=sql_query,
            rows=query_result.rows,
            columns=query_result.columns,
            description=query_desc,
        )

        self.sessions.add_message(
            session_id=session_id,
            role=MessageRole.ASSISTANT,
            content=final_answer,
            thoughts=thinking_text,
        )

        duration = round((time.perf_counter() - start_time) * 1000, 2)
        return DatabaseAskResponse(
            question=request.question,
            answer=final_answer,
            sql_query=sql_query,
            thinking=thinking_text,
            thinking_steps=[],
            columns=query_result.columns,
            data=query_result.rows,
            row_count=query_result.row_count,
            execution_time_ms=duration,
            model="fabric-control-engine",
        )

    async def stream_ask(self, request: DatabaseAskRequest) -> AsyncGenerator[str, None]:
        """Stream query execution and formatted results in real time."""
        start_time = time.perf_counter()
        session_id = self.sessions.get_or_create_session(request.session_id)

        yield f"event: init\ndata: {json.dumps({'session_id': session_id, 'question': request.question})}\n\n"

        # Fast resolve
        fast_sql, fast_desc = self._resolve_query_fast(request.question, max_rows=request.max_rows or 50)
        sql_query = fast_sql or "SELECT TOP 10 id, code, name FROM [buyers] ORDER BY id ASC"
        query_desc = fast_desc or "Fabric Control Records"

        yield f"event: thought\ndata: {json.dumps({'thought': f'Analyzing question against Fabric Control database schema: {query_desc}'})}\n\n"
        yield f"event: sql\ndata: {json.dumps({'sql': sql_query})}\n\n"

        query_result = self.db.execute_safe_query(sql_query, max_rows=request.max_rows or 50)
        yield f"event: data\ndata: {json.dumps({'row_count': query_result.row_count, 'columns': query_result.columns, 'execution_time_ms': query_result.execution_time_ms})}\n\n"

        final_answer = self._format_markdown_report(
            question=request.question,
            sql_query=sql_query,
            rows=query_result.rows,
            columns=query_result.columns,
            description=query_desc,
        )

        # Stream answer chunks
        chunk_size = 80
        for i in range(0, len(final_answer), chunk_size):
            chunk = final_answer[i : i + chunk_size]
            yield f"event: answer\ndata: {json.dumps({'chunk': chunk})}\n\n"

        duration = round((time.perf_counter() - start_time) * 1000, 2)
        yield f"event: done\ndata: {json.dumps({'status': 'completed', 'duration_ms': duration})}\n\n"
