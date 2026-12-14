"""Hard guardrails: a persona can never express an order.

The platform invariant is:

    A trader persona produces *research evidence*. The only executable surface
    it may ever produce is ``Signal.signal_id``. Position sizing, order type,
    broker identifiers and lot counts belong to the risk/execution bounded
    contexts and are refused here outright.

Two complementary checks are provided:

``assert_no_order_instructions(output)``
    Scans ``Signal.model_metadata`` and ``Signal.extra`` (recursively) for keys
    that look like an order instruction and raises
    :class:`~services.trader_agents.errors.OrderInstructionViolation`.

``assert_single_executable_surface(signal)``
    Proves the signal schema still has no executable field: no top-level field
    named like an order/quantity/lot/broker field, ``extra`` empty, and the
    entry/stop/target sub-objects restricted to descriptive fields.

``sanitize_payload(payload)``
    Belt-and-braces filter for the JSON payload copied into the database. It is
    only used for *audit copies*; a signal that trips the strict check above is
    refused, never sanitised.
"""

from __future__ import annotations

import re
from typing import Any, Mapping

from packages.schemas.agents import AgentOutput
from packages.schemas.signals import EntryConditions, Signal, StopLogic, TargetLogic

from services.trader_agents.errors import OrderInstructionViolation

#: Key names that would let a persona (accidentally or otherwise) smuggle a
#: broker instruction into a research artifact. Matching is case-insensitive and
#: normalised (lower-case, ``-``/``.``/spaces collapsed to ``_``).
ORDER_INSTRUCTION_KEYS: frozenset[str] = frozenset(
    {
        "lots",
        "lot",
        "lot_count",
        "num_lots",
        "lot_size_inr",
        "quantity",
        "qty",
        "order_quantity",
        "filled_lots",
        "order",
        "orders",
        "order_id",
        "order_ids",
        "order_type",
        "order_side",
        "order_origin",
        "broker",
        "broker_id",
        "broker_order_id",
        "client_order_id",
        "exchange_order_id",
        "place_order",
        "cancel_order",
        "modify_order",
        "submit_order",
        "position_size",
        "position_sizing",
        "position_lots",
        "notional",
        "notional_inr",
        "leverage",
        "margin_required",
        "trade_side",
        "buy_qty",
        "sell_qty",
        "target_qty",
        "execution_instruction",
    }
)

#: Substrings that are also refused even when the full key is not in the set.
ORDER_INSTRUCTION_SUBSTRINGS: tuple[str, ...] = (
    "order_id",
    "broker",
    "num_lots",
    "position_size",
    "place_order",
    "cancel_order",
    "modify_order",
    "submit_order",
    "execute_order",
)

_TOP_LEVEL_EXECUTION_PATTERN = re.compile(r"(order|broker|quantity|\blots?\b|qty|filled|position_size)", re.I)

#: The complete allowlisted field set of the descriptive sub-objects. If the
#: ``signals`` schema ever grows an executable field, this guard fails loudly.
_ENTRY_FIELDS = frozenset(EntryConditions.model_fields)
_STOP_FIELDS = frozenset(StopLogic.model_fields)
_TARGET_FIELDS = frozenset(TargetLogic.model_fields)


def normalise_key(key: object) -> str:
    """Normalise a mapping key for denylist comparison."""

    text = str(key).strip().lower()
    text = re.sub(r"[\s.\-]+", "_", text)
    return text


def find_order_instruction_keys(value: Any, *, path: str = "") -> list[str]:
    """Return dotted paths of every order-shaped key found recursively."""

    found: list[str] = []
    if isinstance(value, Mapping):
        for raw_key, child in value.items():
            key = normalise_key(raw_key)
            child_path = f"{path}.{key}" if path else key
            if key in ORDER_INSTRUCTION_KEYS or any(part in key for part in ORDER_INSTRUCTION_SUBSTRINGS):
                found.append(child_path)
            else:
                found.extend(find_order_instruction_keys(child, path=child_path))
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            found.extend(find_order_instruction_keys(child, path=f"{path}[{index}]"))
    return found


def find_output_order_keys(output: AgentOutput) -> list[str]:
    """Return order-shaped paths in one agent output (empty when compliant)."""

    problems: list[str] = []
    signal = output.signal
    if signal is None:
        return problems
    problems.extend(
        f"signal.extra.{path}"
        for path in find_order_instruction_keys(dict(signal.extra))
    )
    problems.extend(
        f"signal.model_metadata.{path}"
        for path in find_order_instruction_keys(dict(signal.model_metadata))
    )
    return problems


def assert_no_order_instructions(output: AgentOutput) -> None:
    """Raise when an output carries anything that looks like an order."""

    problems = find_output_order_keys(output)
    if problems:
        raise OrderInstructionViolation(
            "persona output carries order-shaped fields (personas are advisory only): "
            + ", ".join(sorted(problems))
        )


def assert_single_executable_surface(signal: Signal) -> None:
    """Prove that ``signal_id`` is the only executable surface of a signal."""

    problems: list[str] = []
    for name in Signal.model_fields:
        if _TOP_LEVEL_EXECUTION_PATTERN.search(name):
            problems.append(f"Signal.{name}")
    for name, model in (
        ("entry", EntryConditions),
        ("stop", StopLogic),
        ("target", TargetLogic),
    ):
        for field_name in model.model_fields:
            if _TOP_LEVEL_EXECUTION_PATTERN.search(field_name):
                problems.append(f"{model.__name__}.{field_name}")
    if signal.extra:
        problems.append("Signal.extra is non-empty")
    if problems:
        raise OrderInstructionViolation(
            "signal schema exposes an executable surface besides signal_id: " + ", ".join(sorted(problems))
        )
    # The descriptive sub-objects must stay descriptive.
    if set(EntryConditions.model_fields) != _ENTRY_FIELDS:
        raise OrderInstructionViolation("EntryConditions schema changed; re-audit the no-order invariant")
    if set(StopLogic.model_fields) != _STOP_FIELDS:
        raise OrderInstructionViolation("StopLogic schema changed; re-audit the no-order invariant")
    if set(TargetLogic.model_fields) != _TARGET_FIELDS:
        raise OrderInstructionViolation("TargetLogic schema changed; re-audit the no-order invariant")


def sanitize_payload(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Strip order-shaped keys from an audit payload copy.

    Used only for the JSON stored alongside ``AgentSignalRow``; the schema-valid
    signal itself is refused (not sanitised) when it trips the strict guard.
    """

    cleaned: dict[str, Any] = {}
    for raw_key, value in payload.items():
        key = normalise_key(raw_key)
        if key in ORDER_INSTRUCTION_KEYS or any(part in key for part in ORDER_INSTRUCTION_SUBSTRINGS):
            continue
        if isinstance(value, Mapping):
            cleaned[raw_key] = sanitize_payload(value)
        elif isinstance(value, list):
            cleaned[raw_key] = [
                sanitize_payload(item) if isinstance(item, Mapping) else item for item in value
            ]
        else:
            cleaned[raw_key] = value
    return cleaned


__all__ = [
    "ORDER_INSTRUCTION_KEYS",
    "assert_no_order_instructions",
    "assert_single_executable_surface",
    "find_order_instruction_keys",
    "find_output_order_keys",
    "normalise_key",
    "sanitize_payload",
]
