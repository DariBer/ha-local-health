"""Medisana models: the PM 100 connect pulse oximeter, made by ChoiceMMed."""

from __future__ import annotations

from ..kinds import OXIMETRY
from ..profile import DeviceProfile
from .protocols import plx

PROFILES = (
    DeviceProfile(
        model_id="PM100",
        manufacturer="Medisana",
        name="Medisana PM 100 connect",
        ble_name_prefixes=("ChoiceMMed_C208S", "e-Oximeter"),
        service_uuid=plx.SERVICE_UUID,
        run_session=plx.async_run_session,
        kind=OXIMETRY,
    ),
)
