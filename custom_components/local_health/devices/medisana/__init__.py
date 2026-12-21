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
        ble_name_prefixes=("ChoiceMMed_C208S",),
        # Recognised by name only: 1822 is the standard service of any pulse oximeter.
        service_uuid="",
        run_session=plx.async_run_session,
        kind=OXIMETRY,
    ),
)
