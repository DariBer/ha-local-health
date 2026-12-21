"""PLX samples captured from a Medisana PM 100 connect."""

import asyncio
from datetime import UTC, datetime

from local_health.devices.medisana.protocols import plx

GOOD = bytes.fromhex("1c5e004b00200000000052f0")
NO_SIGNAL = bytes.fromhex("1c5e004700200020000000f0")


def test_parse_captured_sample():
    sample = plx.parse_sample(GOOD)
    assert (sample["spo2"], sample["pulse"], sample["perfusion_index"]) == (94, 75, 8.2)


def test_bad_signal_and_short_payloads_are_dropped():
    assert plx.parse_sample(NO_SIGNAL) is None
    assert plx.parse_sample(b"\x1c\x5e") is None
    assert plx.parse_sample(bytes.fromhex("00ff074b00")) is None


def test_result_needs_enough_samples():
    now = datetime(2026, 12, 21, 7, 40, tzinfo=UTC)
    sample = plx.parse_sample(GOOD)
    assert plx.result([sample] * 4, now) is None
    record = plx.result([sample] * 12, now)
    assert (record["spo2"], record["pulse"], record["timestamp"]) == (94, 75, now.isoformat())


def test_session_hands_over_one_measurement():
    records = []

    class Device:
        address = "AA"
        data: dict = {}

        async def async_add_record(self, record):
            records.append(record)

        async def async_synced(self):
            pass

    async def run():
        gone = asyncio.Event()

        class Client:
            async def start_notify(self, _uuid, callback):
                for payload in [NO_SIGNAL, *[GOOD] * 6, NO_SIGNAL]:
                    callback(None, bytearray(payload))
                asyncio.get_running_loop().call_later(0.05, gone.set)

            async def read_gatt_char(self, _uuid):
                return b"d"

        await plx.async_run_session(Device(), Client(), gone)

    asyncio.run(run())
    assert [(r["spo2"], r["pulse"]) for r in records] == [(94, 75)]


def test_finger_out_hands_over_before_disconnect_and_only_once():
    records = []

    class Device:
        address = "AA"
        data: dict = {}

        async def async_add_record(self, record):
            records.append(record)

        async def async_synced(self):
            pass

    async def run():
        gone = asyncio.Event()

        class Client:
            async def start_notify(self, _uuid, callback):
                for payload in [*[GOOD] * 6, *[NO_SIGNAL] * 3]:
                    callback(None, bytearray(payload))
                self.callback = callback

            async def read_gatt_char(self, _uuid):
                return b"d"

        client = Client()
        session = asyncio.create_task(plx.async_run_session(Device(), client, gone))
        await asyncio.sleep(0.05)
        assert len(records) == 1 and not gone.is_set()
        for payload in [GOOD] * 6 + [NO_SIGNAL] * 3:
            client.callback(None, bytearray(payload))
        gone.set()
        await session

    asyncio.run(run())
    assert len(records) == 1
