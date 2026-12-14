"""Typed exception hierarchy.

Every service raises these instead of bare ``Exception`` so the API gateway can
map failures to stable error codes and so nothing silently degrades into a
tradeable state. Any failure in the decision path ends in ``NO_TRADE``.
"""

from __future__ import annotations


class StillWorksError(Exception):
    """Base class for platform errors."""

    code = "INTERNAL_ERROR"
    http_status = 500

    def __init__(self, message: str, *, details: dict | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "details": self.details}


class ConfigError(StillWorksError):
    code = "CONFIG_ERROR"
    http_status = 500


class ValidationFailure(StillWorksError):
    code = "VALIDATION_FAILED"
    http_status = 422


class NotFound(StillWorksError):
    code = "NOT_FOUND"
    http_status = 404


class Conflict(StillWorksError):
    code = "CONFLICT"
    http_status = 409


class AuthenticationError(StillWorksError):
    code = "UNAUTHORIZED"
    http_status = 401


class PermissionDenied(StillWorksError):
    code = "FORBIDDEN"
    http_status = 403


class RateLimited(StillWorksError):
    code = "RATE_LIMITED"
    http_status = 429


class UpstreamUnavailable(StillWorksError):
    code = "UPSTREAM_UNAVAILABLE"
    http_status = 503


class UpstreamAuthRequired(StillWorksError):
    """The upstream provider rejected our credentials or none are configured."""

    code = "UPSTREAM_AUTH_REQUIRED"
    http_status = 503


class NotSupported(StillWorksError):
    """Documented as unsupported upstream (e.g. historical tick archive)."""

    code = "NOT_SUPPORTED"
    http_status = 501


class DataUnavailable(StillWorksError):
    """Missing data must stay missing -- never fabricated."""

    code = "DATA_UNAVAILABLE"
    http_status = 503


class DataQualityFailure(StillWorksError):
    code = "DATA_QUALITY_FAILURE"
    http_status = 422


class ContractResolutionError(StillWorksError):
    code = "CONTRACT_RESOLUTION_FAILED"
    http_status = 422


class RiskBlocked(StillWorksError):
    code = "RISK_BLOCKED"
    http_status = 409


class ExecutionDisabled(StillWorksError):
    """Raised when any code path attempts live execution while disabled."""

    code = "LIVE_EXECUTION_DISABLED"
    http_status = 403


class KillSwitchActive(StillWorksError):
    code = "KILL_SWITCH_ACTIVE"
    http_status = 409


class LLMUnavailable(StillWorksError):
    code = "LLM_UNAVAILABLE"
    http_status = 503


class LLMOutputInvalid(StillWorksError):
    code = "LLM_OUTPUT_INVALID"
    http_status = 422


class PromptInjectionDetected(StillWorksError):
    code = "PROMPT_INJECTION_DETECTED"
    http_status = 422


class BudgetExceeded(StillWorksError):
    code = "BUDGET_EXCEEDED"
    http_status = 429
