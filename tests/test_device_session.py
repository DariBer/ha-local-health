import sys
from collections import deque
from types import SimpleNamespace

import pytest
from bleak.exc import BleakError

# conftest stubs the package, whose real __init__ gathers the profiles.
sys.modules["local_health.devices"].PROFILES = {}

from local_health.devices import device as module  # noqa: E402


class Client:
    is_connected = True

    async def disconnect(self):
        pass


@pytest.fixture
def scale(monkeypatch):
    """A device whose session runs the outcomes in `script`, one per connection."""
    device = module.Device.__new__(module.Device)
    device.hass = None
    device.address = "AA:BB:CC:DD:EE:FF"
    device.title = "Scale"
    device._adverts = {"proxy": deque([1.0])}
    device._session_ended = 0.0
    device._records_received = 0
    device.script = []
    device.connections = 0

    async def run_session(dev, _client, _disconnected):
        records, error = dev.script.pop(0)
        dev._records_received += records
        if error:
            raise error

    async def connect(*_args, **_kwargs):
        device.connections += 1
        return Client()

    device.profile = SimpleNamespace(run_session=run_session, wake_adverts=10)
    monkeypatch.setattr(module, "establish_connection", connect)
    monkeypatch.setattr(
        module.bluetooth,
        "async_ble_device_from_address",
        lambda *_args, **_kwargs: SimpleNamespace(details={}),
    )
    return device


async def test_a_session_that_fails_before_any_record_is_retried(scale):
    scale.script = [(0, BleakError("GATT error 133")), (1, None)]
    await scale._async_run_session()
    assert scale.connections == 2
    assert scale._session_ended > 0


async def test_a_session_that_delivered_is_not_retried(scale):
    scale.script = [(1, BleakError("gone"))]
    await scale._async_run_session()
    assert scale.connections == 1
    assert scale._session_ended > 0


async def test_retries_stop_and_the_cooldown_starts(scale):
    scale.script = [(0, BleakError("GATT error 133"))] * 5
    await scale._async_run_session()
    assert scale.connections == 1 + module.SESSION_RETRIES
    assert scale._session_ended > 0


async def test_the_cooldown_starts_when_a_retry_cannot_connect(scale, monkeypatch):
    async def connect(*_args, **_kwargs):
        scale.connections += 1
        if scale.connections > 1:
            raise BleakError("out of range")
        return Client()

    monkeypatch.setattr(module, "establish_connection", connect)
    scale.script = [(0, BleakError("GATT error 133"))]
    await scale._async_run_session()
    assert scale.connections == 2
    assert scale._session_ended > 0
