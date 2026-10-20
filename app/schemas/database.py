"""Database and Fabric Control schemas for query, introspection, and AI ask endpoints."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from app.schemas.chat import ThinkingStep


class TableColumn(BaseModel):
    """Schema representing a single database table column."""

    name: str = Field(description="Column name")
    data_type: str = Field(description="Data type (e.g., nvarchar, bigint, datetime)")
    is_nullable: bool = Field(default=True, description="Whether column accepts NULL")
    is_primary_key: bool = Field(default=False, description="Whether column is part of primary key")
    max_length: Optional[int] = Field(default=None, description="Max character length if applicable")
    default_value: Optional[str] = Field(default=None, description="Default column constraint value")


class TableSummary(BaseModel):
    """Summary information for a database table."""

    name: str = Field(description="Table name")
    schema_name: str = Field(default="dbo", description="Database schema name")
    row_count: int = Field(default=0, description="Approximate or exact row count")
    column_count: int = Field(default=0, description="Number of columns")
    description: Optional[str] = Field(default=None, description="Business meaning of table")


class TableDetail(BaseModel):
    """Detailed table schema including columns and sample rows."""

    name: str = Field(description="Table name")
    schema_name: str = Field(default="dbo", description="Database schema name")
    row_count: int = Field(default=0, description="Number of rows")
    columns: List[TableColumn] = Field(default_factory=list, description="Columns metadata")
    sample_rows: List[Dict[str, Any]] = Field(default_factory=list, description="Preview of recent rows")


class DatabaseStatus(BaseModel):
    """Operational health and status of Fabric Control database connection."""

    connected: bool = Field(description="Connection success flag")
    engine: str = Field(default="SQL Server", description="Database engine type")
    host: str = Field(description="Host connected to")
    port: int = Field(description="Port connected to")
    database: str = Field(description="Active database catalog name")
    total_tables: int = Field(default=0, description="Total base tables found")
    version: Optional[str] = Field(default=None, description="SQL Server product version")
    response_time_ms: float = Field(default=0.0, description="Ping round-trip latency in ms")
    error: Optional[str] = Field(default=None, description="Connection error message if failed")


class SqlQueryRequest(BaseModel):
    """Direct safe read-only SQL query request."""

    query: str = Field(description="SQL SELECT query to execute")
    max_rows: Optional[int] = Field(default=100, ge=1, le=1000, description="Maximum rows to fetch")


class SqlQueryResponse(BaseModel):
    """Result of direct SQL query execution."""

    query: str = Field(description="Query executed")
    columns: List[str] = Field(default_factory=list, description="Column names returned")
    rows: List[Dict[str, Any]] = Field(default_factory=list, description="Records retrieved")
    row_count: int = Field(default=0, description="Number of rows returned")
    execution_time_ms: float = Field(default=0.0, description="Query execution duration in ms")


class DatabaseAskRequest(BaseModel):
    """Natural language question to ask about Fabric Control tables and data."""

    question: str = Field(
        ...,
        min_length=2,
        description="Natural language question about Fabric Control data, tables, or records",
        examples=["How many purchase orders are there?", "Show me top 5 suppliers and their status"],
    )
    session_id: Optional[str] = Field(
        default=None,
        description="Session ID to retain conversational context across questions",
    )
    include_thinking: Optional[bool] = Field(
        default=True,
        description="Include internal reasoning and thinking trace",
    )
    include_raw_data: bool = Field(
        default=True,
        description="Include raw SQL result records in the response",
    )
    max_rows: Optional[int] = Field(
        default=50,
        ge=1,
        le=500,
        description="Maximum rows to retrieve from the database",
    )


class DatabaseAskResponse(BaseModel):
    """Comprehensive answer to natural language question with SQL and raw data."""

    question: str = Field(description="Original user question")
    answer: str = Field(description="AI synthesized answer backed by real database data")
    sql_query: Optional[str] = Field(default=None, description="Generated SQL query executed")
    thinking: Optional[str] = Field(default=None, description="Raw reasoning process")
    thinking_steps: List[ThinkingStep] = Field(default_factory=list, description="Structured thinking steps")
    columns: List[str] = Field(default_factory=list, description="Result table columns")
    data: List[Dict[str, Any]] = Field(default_factory=list, description="Result rows from database")
    row_count: int = Field(default=0, description="Count of rows retrieved")
    execution_time_ms: float = Field(default=0.0, description="Total execution time in ms")
    model: str = Field(default="gemini", description="Model used for synthesis")
