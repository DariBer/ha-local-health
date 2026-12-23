import sys
from types import SimpleNamespace

import pytest

# conftest stubs the package, whose real __init__ gathers the profiles.
sys.modules["local_health.devices"].PROFILES = {}

from local_health.core.store import Store  # noqa: E402
from local_health.devices import device as module  # noqa: E402
from local_health.devices.kinds import BODY  # noqa: E402


class Hass:
    async def async_add_executor_job(self, function, *args):
        return function(*args)


@pytest.fixture
def scale(tmp_path, monkeypatch):
    """A scale used by three people, always asking who was on it."""
    store = Store(tmp_path / "health.db")
    adult, child, guest = (store.add_person(name) for name in ("Adult", "Child", "Guest"))
    device = module.Device.__new__(module.Device)
    device.hass = Hass()
    device.store = store
    device.address = "AA:BB:CC:DD:EE:FF"
    device.title = "Scale"
    device.config = {"always_ask": True}
    device.entry = SimpleNamespace(options={})
    device.subentry = SimpleNamespace(subentry_id="sub")
    device.profile = SimpleNamespace(
        kind=BODY, manufacturer="Terraillon", name="Scale", user_slots=8, device_users=()
    )
    device.people = [
        {"person_id": adult, "name": "Adult", "device_user": "1"},
        {"person_id": child, "name": "Child", "device_user": "2"},
        {"person_id": guest, "name": "Guest", "device_user": "3"},
    ]
    device._records_received = 0  # counted by the session retry
    device.pending = []
    device.data = {}
    device.sent = []

    async def nothing(*_args):
        pass

    async def send(payload):
        device.sent.append(payload)

    device._async_save = nothing
    device._async_send_to_phones = send
    device._async_fire = lambda *_args: None
    device._async_update_pending_notification = lambda: None
    monkeypatch.setattr(
        module, "text", lambda _hass, key, _record=None, **values: " ".join([key, *values.values()])
    )
    yield device
    store.close()


def weighing(**fields):
    return {"timestamp": "2026-12-16T15:00:00+00:00", "weight": 31.5, "user": "1", **fields}


async def test_the_notification_keeps_its_buttons_and_names_the_suggestion(scale):
    await scale.async_add_record(weighing(user="2"))
    payload = scale.sent[0]
    assert payload["message"] == "notify_message suggestion Child"
    assert [a["title"] for a in payload["data"]["actions"]] == ["Child", "Adult", "Guest", "ignore"]
    assert payload["data"]["url"] == payload["data"]["clickAction"] == "/local-health"


async def test_the_notification_does_not_open_a_panel_turned_off(scale):
    scale.entry.options = {"panel": False}
    await scale.async_add_record(weighing(user="2"))
    data = scale.sent[0]["data"]
    assert "url" not in data and "clickAction" not in data and len(data["actions"]) == 4


async def test_no_suggestion_when_the_scale_recognised_nobody(scale):
    record = weighing()
    del record["user"]
    await scale.async_add_record(record)
    assert scale.sent[0]["message"] == "notify_message"
    assert [a["title"] for a in scale.sent[0]["data"]["actions"]] == ["Adult", "Child", "Guest", "ignore"]
