from typing import Any


class WorkshopError(Exception):
    """An expected, user-actionable pipeline failure."""

    def __init__(
        self,
        message: str,
        *,
        code: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "error": {
                "code": self.code,
                "message": str(self),
            }
        }
        if self.details:
            result["error"]["details"] = self.details
        return result
