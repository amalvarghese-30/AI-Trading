"""Dynamic MCX contract resolver.

Never hardcodes security IDs or expiries; resolves active contracts from the
configured :class:`MarketDataPort` and validates expiry, lot size, tick size,
and exchange segment before any downstream calculation.
"""

from __future__ import annotations

from datetime import date

from packages.common import timeutil
from packages.common.errors import ContractResolutionError
from packages.integrations.mcx.ports import MarketDataPort
from packages.schemas.market import Contract


class ContractResolver:
    def __init__(self, port: MarketDataPort) -> None:
        self._port = port
        self._cache: dict[str, Contract] = {}

    async def resolve_active(
        self,
        symbol: str,
        *,
        as_of_date: date | None = None,
        refresh: bool = False,
    ) -> Contract:
        key = symbol.upper()
        if not refresh and key in self._cache:
            cached = self._cache[key]
            self.validate_contract(cached, as_of_date=as_of_date)
            return cached

        contract = await self._port.instrument(key)
        self.validate_contract(contract, as_of_date=as_of_date)
        self._cache[key] = contract
        return contract

    @staticmethod
    def validate_contract(contract: Contract, *, as_of_date: date | None = None) -> None:
        today = as_of_date or timeutil.to_ist(timeutil.now_utc()).date()
        if not contract.security_id:
            raise ContractResolutionError("Contract missing security_id")
        if contract.exchange != "MCX" or contract.exchange_segment not in {"MCX", "MCX_COMM"}:
            raise ContractResolutionError(
                f"Unexpected exchange/segment: {contract.exchange}/{contract.exchange_segment}"
            )
        if contract.expiry_date < today:
            raise ContractResolutionError(
                f"Contract {contract.canonical_symbol} expired on {contract.expiry_date.isoformat()}",
                details={"expiry_date": contract.expiry_date.isoformat(), "today": today.isoformat()},
            )
        if contract.contract_size_barrels <= 0:
            raise ContractResolutionError("Invalid contract_size_barrels")
        if contract.tick_size_inr <= 0:
            raise ContractResolutionError("Invalid tick_size_inr")
