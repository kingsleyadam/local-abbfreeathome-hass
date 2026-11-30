"""Test the shared entity base of the ABB-free@home integration."""

from datetime import timedelta
from unittest.mock import MagicMock

from abbfreeathome.bin.pairing import Pairing
from abbfreeathome.channels.cover_actuator import BlindActuator
from abbfreeathome.channels.des_door_opener_actuator import DesDoorOpenerActuator
from abbfreeathome.channels.dimming_actuator import DimmingActuator
from abbfreeathome.channels.room_temperature_controller import (
    RadiatorActuator,
    RoomTemperatureController,
)
from abbfreeathome.channels.switch_actuator import SwitchActuator
from abbfreeathome.channels.trigger import Trigger
from abbfreeathome.channels.valve_actuator import HeatingActuator
from abbfreeathome.channels.virtual.virtual_energy_battery import VirtualEnergyBattery
from abbfreeathome.channels.window_door_sensor import WindowDoorSensor
from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.abbfreeathome_ci import PLATFORMS
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .common import (
    MockConfigEntry,
    async_fire_time_changed,
    build_channel,
    build_device,
    setup_with_channels,
)

# Longer than the scan interval of every platform; climate has the longest,
# 60 seconds.
BEYOND_SCAN_INTERVALS = timedelta(minutes=5)


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_entities_do_not_poll(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test Home Assistant polls no entity of any platform.

    The SysAP reports changes over the WebSocket. Home Assistant would write
    the state of a polled entity again at every scan interval, which changes
    its last reported time, and would refresh an entity with an update method
    from the SysAP. The channels give an entity of every class on every
    platform.
    """
    # The device parameters give the parameters sensor.
    device = build_device(parameters={"par0001": "0"})
    channels = [
        # Binary sensor and sensor
        build_channel(
            WindowDoorSensor,
            device,
            "ch0000",
            outputs={
                Pairing.AL_WINDOW_DOOR: "1",
                Pairing.AL_WINDOW_DOOR_POSITION: "100",
            },
        ),
        build_channel(Trigger, device, "ch0001"),
        build_channel(RoomTemperatureController, device, "ch0002"),
        build_channel(RadiatorActuator, device, "ch0003"),
        # Cover, event, and select
        build_channel(BlindActuator, device, "ch0004"),
        build_channel(DimmingActuator, device, "ch0005"),
        build_channel(DesDoorOpenerActuator, device, "ch0006"),
        build_channel(
            VirtualEnergyBattery, device, "ch0007", outputs={Pairing.AL_SOC: "80"}
        ),
        build_channel(
            SwitchActuator,
            device,
            "ch0008",
            inputs={Pairing.AL_SWITCH_ON_OFF: "1"},
            outputs={Pairing.AL_INFO_ON_OFF: "1"},
        ),
        build_channel(
            HeatingActuator,
            device,
            "ch0009",
            inputs={Pairing.AL_ACTUATING_VALUE_HEATING: "0"},
            outputs={Pairing.AL_INFO_VALUE_HEATING: "30"},
        ),
    ]
    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, channels
    )
    entity_entries = er.async_entries_for_config_entry(
        er.async_get(hass), mock_config_entry.entry_id
    )
    assert {entity_entry.domain for entity_entry in entity_entries} == set(PLATFORMS)
    last_reported = {
        entity_entry.entity_id: hass.states.get(entity_entry.entity_id).last_reported
        for entity_entry in entity_entries
    }

    freezer.tick(BEYOND_SCAN_INTERVALS)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert {
        entity_id: hass.states.get(entity_id).last_reported
        for entity_id in last_reported
    } == last_reported
    device.api.get_datapoint.assert_not_awaited()
