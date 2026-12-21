"""Standard Pulse Oximeter service: PLX continuous measurements, one result per session."""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import UTC, datetime
import logging
from statistics import median_low
from typing import TYPE_CHECKING, Any

from bleak import BleakClient

from ...gatt import BATTERY_LEVEL_UUID, async_read_identity

if TYPE_CHECKING:
    from ...device import Device

_LOGGER = logging.getLogger(__name__)

SERVICE_UUID = "00001822-0000-1000-8000-00805f9b34fb"
CONTINUOUS_UUID = "00002a5f-0000-1000-8000-00805f9b34fb"
SESSION_TIMEOUT = 300
# Nothing notified for this long: the measurement is over.
QUIET_TIMEOUT = 10
# Valid samples (about one a second) needed, and how many of the latest make the result.
MIN_SAMPLES = 5
RESULT_SAMPLES = 10
# Unusable samples in a row (about one a second) that mean the finger is out.
FINGER_OUT_SAMPLES = 3


def _sfloat(raw: bytes) -> float | None:
    """Decode an IEEE-11073 16-bit SFLOAT; None for its special values."""
    value = int.from_bytes(raw, "little")
    mantissa = value & 0x0FFF
    exponent = value >> 12
    if exponent == 0 and mantissa in (0x07FE, 0x07FF, 0x0800, 0x0801, 0x0802):
        return None
    if mantissa >= 0x0800:
        mantissa -= 0x1000
    if exponent >= 0x08:
        exponent -= 0x10
    return mantissa * 10**exponent


def parse_sample(payload: bytes) -> dict[str, Any] | None:
    """Parse a PLX Continuous Measurement (0x2A5F); None unless it is a usable reading."""
    if len(payload) < 5:
        return None
    flags = payload[0]
    spo2, pulse = _sfloat(payload[1:3]), _sfloat(payload[3:5])
    if not spo2 or not pulse or not 0 < spo2 <= 100:
        return None
    offset = 5
    # SpO2PR fast and slow come before the status fields.
    offset += 4 if flags & 0x01 else 0
    offset += 4 if flags & 0x02 else 0
    offset += 2 if flags & 0x04 else 0
    if flags & 0x08:
        # Device and sensor status: anything set means poor signal or no finger.
        if any(payload[offset : offset + 3]):
            return None
        offset += 3
    sample = {"spo2": round(spo2), "pulse": round(pulse), "raw_hex": payload.hex()}
    if flags & 0x10:
        index = _sfloat(payload[offset : offset + 2])
        if not index:
            return None
        sample["perfusion_index"] = round(index, 1)
    return sample


def result(samples: list[dict[str, Any]], now: datetime) -> dict[str, Any] | None:
    """One record from the latest samples: the median, so a last jitter does not decide."""
    if len(samples) < MIN_SAMPLES:
        return None
    recent = samples[-RESULT_SAMPLES:]
    record = {
        key: median_low(s[key] for s in recent)
        for key in ("spo2", "pulse", "perfusion_index")
        if all(key in s for s in recent)
    }
    return record | {"timestamp": now.replace(microsecond=0).isoformat(), "raw_hex": recent[-1]["raw_hex"]}


async def async_run_session(device: Device, client: BleakClient, disconnected: asyncio.Event) -> None:
    """Collect samples while the finger is in, then hand over one measurement."""
    payloads: asyncio.Queue[bytes | None] = asyncio.Queue()
    samples: deque[dict[str, Any]] = deque(maxlen=max(MIN_SAMPLES, RESULT_SAMPLES))
    last_valid = datetime.now(UTC)
    unusable = 0
    handed_over = False

    async def hand_over() -> None:
        nonlocal handed_over
        if not handed_over and (record := result(list(samples), last_valid)):
            handed_over = True
            await device.async_add_record(record)
            await device.async_synced()

    watcher = asyncio.create_task(disconnected.wait())
    watcher.add_done_callback(lambda _task: payloads.put_nowait(None))
    try:
        await client.start_notify(CONTINUOUS_UUID, lambda _char, data: payloads.put_nowait(bytes(data)))
        try:
            await async_read_identity(device, client)
            device.data["battery"] = (await client.read_gatt_char(BATTERY_LEVEL_UUID))[0]
        except Exception as err:  # noqa: BLE001
            # The finger may be gone already; the samples received still count.
            _LOGGER.debug("Could not read details of %s: %s", device.address, err)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + SESSION_TIMEOUT
        while loop.time() < deadline:
            try:
                payload = await asyncio.wait_for(payloads.get(), QUIET_TIMEOUT)
            except TimeoutError:
                break
            if payload is None:
                break
            _LOGGER.debug("%s sample raw: %s", device.address, payload.hex())
            if sample := parse_sample(payload):
                samples.append(sample)
                last_valid = datetime.now(UTC)
                unusable = 0
            else:
                unusable += 1
                # Do not wait for the oximeter to switch off; stay connected so it counts once.
                if unusable >= FINGER_OUT_SAMPLES:
                    await hand_over()
    finally:
        watcher.cancel()
        await hand_over()
