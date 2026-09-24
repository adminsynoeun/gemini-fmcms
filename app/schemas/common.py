"""Common shared schemas and response wrappers."""

from typing import Any, Generic, Optional, TypeVar
from pydantic import BaseModel, Field

DataT = TypeVar("DataT")


class APIResponse(BaseModel, Generic[DataT]):
    """Standardized API response wrapper."""

    success: bool = Field(default=True, description="Indicates if operation succeeded")
    message: str = Field(default="Operation completed successfully", description="Status message")
    data: Optional[DataT] = Field(default=None, description="Response payload")


class ErrorResponse(BaseModel):
    """Standard error response."""

    success: bool = Field(default=False, description="Failure flag")
    error: str = Field(description="Error code or title")
    detail: Optional[str] = Field(default=None, description="Detailed error description")
