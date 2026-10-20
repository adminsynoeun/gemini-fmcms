"""Database endpoints for Fabric Control SQL Server schema exploration and Text-to-SQL inquiries."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.api.deps import get_database_service, get_fabric_control_service
from app.schemas.common import APIResponse
from app.schemas.database import (
    DatabaseAskRequest,
    DatabaseAskResponse,
    DatabaseStatus,
    SqlQueryRequest,
    SqlQueryResponse,
    TableDetail,
    TableSummary,
)
from app.services.database_service import DatabaseService
from app.services.fabric_control_service import FabricControlService

router = APIRouter(prefix="/database", tags=["Fabric Control Database"])


@router.get("/status", response_model=APIResponse[DatabaseStatus], summary="Check database connection status")
async def get_database_status(
    db: DatabaseService = Depends(get_database_service),
) -> APIResponse[DatabaseStatus]:
    """Test SQL Server connectivity, verify active port, and report table metrics."""
    db_status = db.check_status()
    return APIResponse(
        success=db_status.connected,
        message="Database reachable" if db_status.connected else "Database connection failed",
        data=db_status,
    )


@router.get("/tables", response_model=APIResponse[List[TableSummary]], summary="List all database tables")
async def list_tables(
    db: DatabaseService = Depends(get_database_service),
) -> APIResponse[List[TableSummary]]:
    """Retrieve all base tables in the Fabric Control database with row counts and column counts."""
    try:
        tables = db.get_tables()
        return APIResponse(
            success=True,
            message=f"Retrieved {len(tables)} tables from {db.settings.DB_DATABASE}",
            data=tables,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list tables: {str(e)}",
        )


@router.get("/tables/{table_name}", response_model=APIResponse[TableDetail], summary="Inspect table schema & sample data")
async def get_table_details(
    table_name: str,
    samples: int = Query(default=5, ge=0, le=50, description="Number of sample records to preview"),
    db: DatabaseService = Depends(get_database_service),
) -> APIResponse[TableDetail]:
    """Inspect columns, data types, primary keys, and sample records for a specific table."""
    try:
        detail = db.get_table_detail(table_name=table_name, max_samples=samples)
        return APIResponse(
            success=True,
            message=f"Table schema for [{table_name}] retrieved",
            data=detail,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Failed to inspect table '{table_name}': {str(e)}",
        )


@router.post("/query", response_model=APIResponse[SqlQueryResponse], summary="Execute safe read-only SQL query")
async def execute_query(
    request: SqlQueryRequest,
    db: DatabaseService = Depends(get_database_service),
) -> APIResponse[SqlQueryResponse]:
    """
    Execute a direct read-only T-SQL SELECT query against the Fabric Control database.
    Destructive operations (INSERT, UPDATE, DELETE, DROP, etc.) are strictly disallowed.
    """
    try:
        result = db.execute_safe_query(request.query, max_rows=request.max_rows or 100)
        return APIResponse(
            success=True,
            message=f"Query executed successfully, returned {result.row_count} rows in {result.execution_time_ms}ms",
            data=result,
        )
    except ValueError as ve:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Query execution failed: {str(e)}",
        )


@router.post("/ask", response_model=DatabaseAskResponse, summary="Ask natural language question about Fabric Control data")
async def ask_database(
    request: DatabaseAskRequest,
    fc_service: FabricControlService = Depends(get_fabric_control_service),
) -> DatabaseAskResponse:
    """
    Ask any natural language question about Fabric Control tables, records, orders, or suppliers.
    The AI automatically:
    1. Analyzes the schema of 50 Fabric Control tables.
    2. Formulates the necessary T-SQL query.
    3. Safely executes the query against live data in `fc_enterprise`.
    4. Synthesizes an insightful executive answer with markdown tables and key metrics.
    """
    try:
        response = await fc_service.ask(request)
        return response
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to process inquiry: {str(e)}",
        )


@router.post("/ask/stream", summary="Stream natural language inquiry reasoning, SQL, and answer via SSE")
async def stream_ask_database(
    request: DatabaseAskRequest,
    fc_service: FabricControlService = Depends(get_fabric_control_service),
):
    """
    Stream the reasoning steps, generated SQL query, and response tokens in real-time using SSE.
    Events emitted:
    - `init`: session and question metadata
    - `thought`: step-by-step schema analysis and reasoning
    - `sql`: generated T-SQL statement
    - `data`: rows count and columns retrieved
    - `answer`: incremental response token chunks
    - `done`: completion marker with total execution duration
    """
    return StreamingResponse(
        fc_service.stream_ask(request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
