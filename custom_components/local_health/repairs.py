"""The repair that deletes what Braun Health BLE left in custom_components."""

from __future__ import annotations

import logging
import shutil

from homeassistant.components.repairs import ConfirmRepairFlow, RepairsFlow
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResult

from .migrate import LEGACY

_LOGGER = logging.getLogger(__name__)


class LegacyFolderRepairFlow(ConfirmRepairFlow):
    """Delete the old folder here: its Marketplace entry is also the one of Local Health."""

    async def async_step_confirm(self, user_input: dict[str, str] | None = None) -> FlowResult:
        if user_input is not None:
            try:
                await self.hass.async_add_executor_job(
                    shutil.rmtree, self.hass.config.path("custom_components", LEGACY)
                )
            except FileNotFoundError:
                pass
            except OSError as err:
                _LOGGER.error("Could not delete the %s folder: %s", LEGACY, err)
                return self.async_abort(reason="delete_failed")
        return await super().async_step_confirm(user_input)


async def async_create_fix_flow(
    hass: HomeAssistant, issue_id: str, data: dict[str, str | int | float | None] | None
) -> RepairsFlow:
    return LegacyFolderRepairFlow()
