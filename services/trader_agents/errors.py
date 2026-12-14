"""Exception types owned by the trader-agent bounded context.

These are intentionally narrow and *not* reused from other bounded contexts: a
persona must never be able to reach the execution layer, so its failure modes
are expressed locally.
"""

from __future__ import annotations


class TraderAgentError(Exception):
    """Base class for every trader-agent error."""


class RegistryError(TraderAgentError):
    """A persona declaration is invalid (bad feature name, duplicate id, ...)."""


class OrderInstructionViolation(TraderAgentError):
    """A persona attempted to attach an order-shaped field to its output.

    Personas are advisory only. Only ``Signal.signal_id`` may be consumed as an
    executable surface; anything that looks like a broker instruction is treated
    as a hard contract violation and is refused (never silently stripped for a
    *signal* -- the runner turns it into an ``ERROR`` output).
    """


class PersistenceError(TraderAgentError):
    """The runner was asked to persist without a usable database session."""


class EnsembleConfigError(TraderAgentError):
    """The ensemble was supplied an unusable configuration."""


class CalibrationError(TraderAgentError):
    """A calibration/fitting request was invalid."""
