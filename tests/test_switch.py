"""Test ABB-free@home switch."""

from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
from unittest.mock import MagicMock, call

from abbfreeathome.bin.pairing import Pairing
from abbfreeathome.bin.parameter import Parameter
from abbfreeathome.channels.base import Base
from abbfreeathome.channels.movement_detector import BlockableMovementDetector
from abbfreeathome.channels.switch_actuator import (
    MWireSwitchActuator,
    SwitchActuator,
    WelcomeIPMuteActuator,
)
from abbfreeathome.channels.switch_sensor import DimmingSensor, SwitchSensor
from abbfreeathome.channels.virtual.virtual_brightness_sensor import (
    VirtualBrightnessSensor,
)
from abbfreeathome.channels.virtual.virtual_rain_sensor import VirtualRainSensor
from abbfreeathome.channels.virtual.virtual_room_temperature_controller import (
    VirtualRoomTemperatureController,
)
from abbfreeathome.channels.virtual.virtual_switch_actuator import VirtualSwitchActuator
from abbfreeathome.channels.virtual.virtual_temperature_sensor import (
    VirtualTemperatureSensor,
)
from abbfreeathome.channels.virtual.virtual_wind_sensor import VirtualWindSensor
from abbfreeathome.channels.virtual.virtual_window_door_sensor import (
    VirtualWindowDoorSensor,
)
from abbfreeathome.device import Device
from abbfreeathome.exceptions import ClientConnectionError
import pytest
from syrupy.assertion import SnapshotAssertion

from custom_components.abbfreeathome_ci.const import CONF_CREATE_SUBDEVICES, DOMAIN
from custom_components.abbfreeathome_ci.switch import (
    SWITCH_DESCRIPTIONS,
    FreeAtHomeSwitchEntity,
)
from homeassistant.components.homeassistant import (
    DOMAIN as HOMEASSISTANT_DOMAIN,
    SERVICE_UPDATE_ENTITY,
)
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component

from .common import (
    MockConfigEntry,
    build_channel,
    build_device,
    setup_with_channels,
    snapshot_entities,
)

SERIAL = "ABB700000001"
LED_MODE = {Parameter.PID_LED_OPERATION_MODE: "2"}


@dataclass(frozen=True)
class SwitchCase:
    """A switch description with a real channel that is on.

    Turning the switch on and off sets command_datapoint to on and off. The
    SysAP reports the state on state_datapoint with on_state and off_state.
    """

    channel_class: type[Base]
    channel_id: str
    unique_id_suffix: str
    command_datapoint: str
    state_datapoint: str
    inputs: dict[Pairing, str] = field(default_factory=dict)
    outputs: dict[Pairing, str] = field(default_factory=dict)
    parameters: dict[Parameter, str] = field(default_factory=dict)
    on: str = "1"
    off: str = "0"
    on_state: str = "1"
    off_state: str = "0"


# Unique IDs must never change. Switches without a translation key keep the
# legacy "switch" suffix for backward compatibility.
SWITCH_CASES = {
    "DimmingSensorLed": SwitchCase(
        DimmingSensor,
        "ch0000",
        "DimmingSensorLed",
        command_datapoint="idp0000",
        state_datapoint="idp0000",
        inputs={Pairing.AL_INFO_ON_OFF: "1"},
        outputs={
            Pairing.AL_SWITCH_ON_OFF: "0",
            Pairing.AL_RELATIVE_SET_VALUE_CONTROL: "0",
        },
        parameters=LED_MODE,
    ),
    "SwitchActuator": SwitchCase(
        SwitchActuator,
        "ch0001",
        "switch",
        command_datapoint="idp0000",
        state_datapoint="odp0000",
        inputs={Pairing.AL_SWITCH_ON_OFF: "1", Pairing.AL_FORCED: "0"},
        outputs={Pairing.AL_INFO_ON_OFF: "1", Pairing.AL_INFO_FORCE: "0"},
    ),
    "MWireSwitchActuator": SwitchCase(
        MWireSwitchActuator,
        "ch0002",
        "switch",
        command_datapoint="idp0000",
        state_datapoint="odp0000",
        inputs={Pairing.AL_MWIRE_SWITCH_ON_OFF: "1"},
        outputs={Pairing.AL_MWIRE_SWITCH_ON_OFF: "1"},
    ),
    "SwitchSensorLed": SwitchCase(
        SwitchSensor,
        "ch0003",
        "SwitchSensorLed",
        command_datapoint="idp0000",
        state_datapoint="idp0000",
        inputs={Pairing.AL_INFO_ON_OFF: "1"},
        outputs={Pairing.AL_SWITCH_ON_OFF: "0"},
        parameters=LED_MODE,
    ),
    "VirtualBrightessSensorAlarm": SwitchCase(
        VirtualBrightnessSensor,
        "ch0004",
        "VirtualBrightessSensorAlarm",
        command_datapoint="odp0001",
        state_datapoint="odp0001",
        outputs={Pairing.AL_BRIGHTNESS_LEVEL: "100", Pairing.AL_BRIGHTNESS_ALARM: "1"},
    ),
    "VirtualRainSensorAlarm": SwitchCase(
        VirtualRainSensor,
        "ch0005",
        "VirtualRainSensorAlarm",
        command_datapoint="odp0000",
        state_datapoint="odp0000",
        outputs={Pairing.AL_RAIN_ALARM: "1"},
    ),
    # The on/off and eco switches share one virtual room temperature controller.
    "VirtualRoomTemperatureControllerOnOff": SwitchCase(
        VirtualRoomTemperatureController,
        "ch0006",
        "VirtualRoomTemperatureControllerOnOff",
        command_datapoint="odp0001",
        state_datapoint="odp0001",
        outputs={
            Pairing.AL_SET_POINT_TEMPERATURE: "21",
            Pairing.AL_CONTROLLER_ON_OFF: "1",
            Pairing.AL_STATE_INDICATION: "68",
            Pairing.AL_MEASURED_TEMPERATURE: "20",
        },
    ),
    "VirtualRoomTemperatureControllerECOOnOff": SwitchCase(
        VirtualRoomTemperatureController,
        "ch0006",
        "VirtualRoomTemperatureControllerECOOnOff",
        command_datapoint="odp0002",
        state_datapoint="odp0002",
        on="68",
        off="65",
        on_state="68",
        off_state="65",
    ),
    "VirtualSwitchActuatorOnOff": SwitchCase(
        VirtualSwitchActuator,
        "ch0007",
        "switch",
        command_datapoint="odp0000",
        state_datapoint="odp0000",
        outputs={Pairing.AL_INFO_ON_OFF: "1"},
    ),
    "VirtualWindSensorAlarm": SwitchCase(
        VirtualWindSensor,
        "ch0008",
        "VirtualWindSensorAlarm",
        command_datapoint="odp0001",
        state_datapoint="odp0001",
        outputs={
            Pairing.AL_WIND_SPEED: "5",
            Pairing.AL_WIND_ALARM: "1",
            Pairing.AL_WIND_FORCE: "3",
        },
    ),
    "VirtualWindowDoorSensorOnOff": SwitchCase(
        VirtualWindowDoorSensor,
        "ch0009",
        "switch",
        command_datapoint="odp0000",
        state_datapoint="odp0000",
        outputs={Pairing.AL_WINDOW_DOOR: "1"},
    ),
    "VirtualTemperatureSensorAlarm": SwitchCase(
        VirtualTemperatureSensor,
        "ch000a",
        "VirtualTemperatureSensorAlarm",
        command_datapoint="odp0001",
        state_datapoint="odp0001",
        outputs={Pairing.AL_OUTDOOR_TEMPERATURE: "5", Pairing.AL_FROST_ALARM: "1"},
    ),
    "WelcomeIPMuteActuator": SwitchCase(
        WelcomeIPMuteActuator,
        "ch000b",
        "WelcomeIPMuteActuator",
        command_datapoint="idp0000",
        state_datapoint="odp0000",
        inputs={Pairing.AL_SWITCH_ON_OFF: "1"},
        outputs={Pairing.AL_INFO_ON_OFF: "1"},
    ),
    "BlockableMovementDetector": SwitchCase(
        BlockableMovementDetector,
        "ch000c",
        "BlockableMovementDetector",
        command_datapoint="idp0000",
        state_datapoint="odp0002",
        inputs={Pairing.AL_LOCK_SENSOR: "1"},
        outputs={
            Pairing.AL_TIMED_MOVEMENT: "0",
            Pairing.AL_BRIGHTNESS_LEVEL: "100",
            Pairing.AL_INFO_LOCKED_SENSOR: "1",
        },
    ),
}


@pytest.fixture(autouse=True)
def switch_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    """Load only the switch platform."""
    monkeypatch.setattr(
        "custom_components.abbfreeathome_ci.PLATFORMS", [Platform.SWITCH]
    )


def test_cases_cover_all_descriptions() -> None:
    """Test every switch description has a case with its channel class."""
    assert list(SWITCH_CASES) == list(SWITCH_DESCRIPTIONS)
    for key, case in SWITCH_CASES.items():
        assert case.channel_class is SWITCH_DESCRIPTIONS[key]["channel_class"]


def _build_channels(device: Device) -> dict[str, Base]:
    """Build one real channel per switch case; cases may share a channel."""
    channels: dict[str, Base] = {}
    for case in SWITCH_CASES.values():
        if case.channel_id not in channels:
            channels[case.channel_id] = build_channel(
                case.channel_class,
                device,
                case.channel_id,
                inputs=case.inputs,
                outputs=case.outputs,
                parameters=case.parameters,
            )
    return channels


def _entity_id(entity_registry: er.EntityRegistry, key: str) -> str:
    """Return the entity ID of a switch case by its unique ID."""
    case = SWITCH_CASES[key]
    entity_id = entity_registry.async_get_entity_id(
        SWITCH_DOMAIN,
        DOMAIN,
        f"{SERIAL}_{case.channel_id}_{case.unique_id_suffix}",
    )
    assert entity_id is not None
    return entity_id


async def test_switch_entities(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the switch entities of all descriptions and their states."""
    device = build_device(SERIAL)
    channels = _build_channels(device)

    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, list(channels.values())
    )

    snapshot_entities(hass, snapshot, mock_config_entry.entry_id)
    for key in SWITCH_CASES:
        assert hass.states.get(_entity_id(entity_registry, key)).state == STATE_ON


@pytest.mark.parametrize("key", SWITCH_CASES)
async def test_switch_follows_sysap(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
    key: str,
) -> None:
    """Test a switch shows the state the SysAP reports without a command."""
    case = SWITCH_CASES[key]
    device = build_device(SERIAL)
    channel = _build_channels(device)[case.channel_id]
    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, [channel]
    )
    entity_id = _entity_id(entity_registry, key)
    datapoint_key = f"{SERIAL}/{case.channel_id}/{case.state_datapoint}"

    channel.update_channel(datapoint_key, case.off_state)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_OFF

    channel.update_channel(datapoint_key, case.on_state)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_ON
    device.api.set_datapoint.assert_not_awaited()


@pytest.mark.parametrize("key", SWITCH_CASES)
async def test_switch_turn_off_on(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
    key: str,
) -> None:
    """Test turning a switch off and on sets its datapoint on the SysAP."""
    case = SWITCH_CASES[key]
    device = build_device(SERIAL)
    channel = _build_channels(device)[case.channel_id]
    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, [channel]
    )
    entity_id = _entity_id(entity_registry, key)

    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )
    await hass.services.async_call(
        SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: entity_id}, blocking=True
    )

    datapoint = {
        "device_serial": SERIAL,
        "channel_id": case.channel_id,
        "datapoint": case.command_datapoint,
    }
    assert device.api.set_datapoint.await_args_list == [
        call(**datapoint, value=case.off),
        call(**datapoint, value=case.on),
    ]


async def test_switch_skips_none_values(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test no switch is created for a channel attribute without a value."""
    device = build_device(SERIAL)
    # Without the state indication output, the eco mode is unknown.
    controller = build_channel(
        VirtualRoomTemperatureController,
        device,
        outputs={Pairing.AL_CONTROLLER_ON_OFF: "1"},
    )
    # Without the LED operation mode parameter, the LED state is unknown.
    sensor = build_channel(
        SwitchSensor, device, "ch0001", inputs={Pairing.AL_INFO_ON_OFF: "1"}
    )

    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, [controller, sensor]
    )

    entries = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    assert [entry.unique_id for entry in entries] == [
        f"{SERIAL}_ch0000_VirtualRoomTemperatureControllerOnOff"
    ]


async def test_switch_update_entity(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test updating a switch refreshes its state from the SysAP."""
    assert await async_setup_component(hass, HOMEASSISTANT_DOMAIN, {})
    device = build_device(SERIAL)
    channel = _build_channels(device)["ch0001"]
    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, [channel]
    )
    entity_id = _entity_id(entity_registry, "SwitchActuator")
    device.api.get_datapoint.return_value = ["0"]

    await hass.services.async_call(
        HOMEASSISTANT_DOMAIN,
        SERVICE_UPDATE_ENTITY,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )

    assert hass.states.get(entity_id).state == STATE_OFF
    device.api.get_datapoint.assert_any_await(
        device_serial=SERIAL, channel_id="ch0001", datapoint="odp0000"
    )


async def test_switch_update_entity_error(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test a failed refresh logs one warning without a traceback."""
    assert await async_setup_component(hass, HOMEASSISTANT_DOMAIN, {})
    device = build_device(SERIAL)
    await setup_with_channels(
        hass,
        mock_config_entry,
        mock_free_at_home_settings,
        [_build_channels(device)["ch0001"]],
    )
    entity_id = _entity_id(entity_registry, "SwitchActuator")
    before = hass.states.get(entity_id)
    error = ClientConnectionError("http://sysap")
    device.api.get_datapoint.side_effect = error
    caplog.clear()

    await hass.services.async_call(
        HOMEASSISTANT_DOMAIN,
        SERVICE_UPDATE_ENTITY,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )

    after = hass.states.get(entity_id)
    assert (after.state, after.attributes) == (before.state, before.attributes)
    assert [
        (record.levelno, record.exc_info, record.getMessage())
        for record in caplog.records
        if record.levelno >= logging.WARNING
    ] == [
        (
            logging.WARNING,
            None,
            f"Could not refresh {entity_id} from the SysAP: {error}",
        )
    ]


async def test_switch_removes_callback_on_unload(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test an unloaded switch no longer follows its channel."""
    device = build_device(SERIAL)
    channel = _build_channels(device)["ch0001"]
    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, [channel]
    )
    entity_id = _entity_id(entity_registry, "SwitchActuator")

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)

    channel.update_channel(f"{SERIAL}/ch0001/odp0000", "0")
    await hass.async_block_till_done()
    assert hass.states.get(entity_id) == state
    assert not channel._callbacks["state"]


@pytest.mark.parametrize(
    ("create_subdevices", "multi_device_identifier"),
    [
        (False, (DOMAIN, SERIAL)),
        (True, (DOMAIN, f"{SERIAL}_ch0001")),
    ],
)
async def test_switch_device(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    create_subdevices: bool,
    multi_device_identifier: tuple[str, str],
) -> None:
    """Test a switch of a multi-channel device belongs to a subdevice if enabled."""
    entry = MockConfigEntry(
        version=mock_config_entry.version,
        minor_version=mock_config_entry.minor_version,
        domain=DOMAIN,
        title=mock_config_entry.title,
        data={**mock_config_entry.data, CONF_CREATE_SUBDEVICES: create_subdevices},
        source=mock_config_entry.source,
        unique_id=mock_config_entry.unique_id,
    )
    # A device without a room and with several channels is a multi-device.
    multi_device = build_device(SERIAL)
    channels = _build_channels(multi_device)
    assert multi_device.is_multi_device
    single_device = build_device("ABB700000002")
    single_channel = build_channel(
        SwitchActuator,
        single_device,
        inputs={Pairing.AL_SWITCH_ON_OFF: "1"},
        outputs={Pairing.AL_INFO_ON_OFF: "1"},
    )
    assert not single_device.is_multi_device

    await setup_with_channels(
        hass,
        entry,
        mock_free_at_home_settings,
        [channels["ch0001"], single_channel],
    )

    def device_identifiers(unique_id: str) -> set[tuple[str, str]]:
        """Return the identifiers of the device of a switch."""
        entity_id = entity_registry.async_get_entity_id(
            SWITCH_DOMAIN, DOMAIN, unique_id
        )
        entity_entry = entity_registry.async_get(entity_id)
        return device_registry.async_get(entity_entry.device_id).identifiers

    assert device_identifiers(f"{SERIAL}_ch0001_switch") == {multi_device_identifier}
    assert device_identifiers("ABB700000002_ch0000_switch") == {
        (DOMAIN, "ABB700000002")
    }


@pytest.mark.parametrize(
    ("channel_name", "name", "friendly_name"),
    [
        # The device's main feature has no name of its own.
        ("Test light", None, "Test light"),
        # The SysAP may repeat the device name in front of the channel name.
        ("Test light Test light Left", "Left", "Test light Left"),
        # Case-insensitive, with a separator; a lowercase rest is capitalized.
        ("test light: left", "Left", "Test light Left"),
        # Without a separator, the device name is part of a longer word.
        ("Test lighting", "Test lighting", "Test light Test lighting"),
        ("Hall", "Hall", "Test light Hall"),
    ],
)
async def test_switch_name_without_device_name(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
    channel_name: str,
    name: str | None,
    friendly_name: str,
) -> None:
    """Test a switch named after its channel does not repeat the device name."""
    device = build_device(SERIAL, display_name="Test light")
    channel = build_channel(
        SwitchActuator,
        device,
        channel_name=channel_name,
        inputs={Pairing.AL_SWITCH_ON_OFF: "1"},
        outputs={Pairing.AL_INFO_ON_OFF: "1"},
    )

    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, [channel]
    )

    entity_id = entity_registry.async_get_entity_id(
        SWITCH_DOMAIN, DOMAIN, f"{SERIAL}_ch0000_switch"
    )
    assert entity_registry.async_get(entity_id).original_name == name
    assert hass.states.get(entity_id).name == friendly_name


async def test_switch_name_with_empty_device_name(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test an empty device name is not removed from the channel name."""
    device = build_device(SERIAL, display_name="")
    channel = build_channel(
        SwitchActuator,
        device,
        channel_name=": Left",
        inputs={Pairing.AL_SWITCH_ON_OFF: "1"},
        outputs={Pairing.AL_INFO_ON_OFF: "1"},
    )

    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, [channel]
    )

    entity_id = entity_registry.async_get_entity_id(
        SWITCH_DOMAIN, DOMAIN, f"{SERIAL}_ch0000_switch"
    )
    assert entity_registry.async_get(entity_id).original_name == ": Left"


async def test_switch_name_on_subdevice(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test a switch on a subdevice takes the name of its subdevice.

    A channel named like its device names the subdevice after the device and
    channel ID.
    """
    entry = MockConfigEntry(
        version=mock_config_entry.version,
        minor_version=mock_config_entry.minor_version,
        domain=DOMAIN,
        title=mock_config_entry.title,
        data={**mock_config_entry.data, CONF_CREATE_SUBDEVICES: True},
        source=mock_config_entry.source,
        unique_id=mock_config_entry.unique_id,
    )
    device = build_device(SERIAL, display_name="Test light", room_name=None)
    channels = [
        build_channel(
            SwitchActuator,
            device,
            channel_id,
            channel_name="Test light",
            inputs={Pairing.AL_SWITCH_ON_OFF: "1"},
            outputs={Pairing.AL_INFO_ON_OFF: "1"},
        )
        for channel_id in ("ch0000", "ch0001")
    ]
    assert device.is_multi_device

    await setup_with_channels(hass, entry, mock_free_at_home_settings, channels)

    entity_id = entity_registry.async_get_entity_id(
        SWITCH_DOMAIN, DOMAIN, f"{SERIAL}_ch0000_switch"
    )
    assert entity_registry.async_get(entity_id).original_name is None
    assert hass.states.get(entity_id).name == "Test light (ch0000)"


@pytest.mark.parametrize(
    ("channel_names", "names"),
    [
        # A single channel, such as the SysAP default "Rocker", tells nothing
        # apart.
        (["Switch Rocker"], ["Switch LED"]),
        (["Switch Switch Left", "Right"], ["Switch Left LED", "Switch Right LED"]),
    ],
)
async def test_switch_led_names_tell_channels_apart(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_free_at_home_settings: MagicMock,
    entity_registry: er.EntityRegistry,
    channel_names: list[str],
    names: list[str],
) -> None:
    """Test LED switches name their channel only on a device with several."""
    case = SWITCH_CASES["SwitchSensorLed"]
    device = build_device(SERIAL, display_name="Switch")
    channels = [
        build_channel(
            case.channel_class,
            device,
            f"ch000{index}",
            channel_name=channel_name,
            inputs=case.inputs,
            outputs=case.outputs,
            parameters=case.parameters,
        )
        for index, channel_name in enumerate(channel_names)
    ]

    await setup_with_channels(
        hass, mock_config_entry, mock_free_at_home_settings, channels
    )

    entity_ids = [
        entity_registry.async_get_entity_id(
            SWITCH_DOMAIN, DOMAIN, f"{SERIAL}_{channel.channel_id}_SwitchSensorLed"
        )
        for channel in channels
    ]
    assert [hass.states.get(entity_id).name for entity_id in entity_ids] == names


@pytest.mark.parametrize("key", SWITCH_DESCRIPTIONS)
def test_switch_names_channel_by_placeholder(key: str) -> None:
    """Test a switch names its channel exactly if its name has the placeholder.

    Only switches with "names_channel" fill {channel_name} or switch to the
    "_without_channel" translation key.
    """
    description = SWITCH_DESCRIPTIONS[key]
    translation_key = description["entity_description_kwargs"].get("translation_key")
    strings = json.loads(
        Path("custom_components/abbfreeathome_ci/strings.json").read_text(
            encoding="utf-8"
        )
    )["entity"]["switch"]

    assert (
        "{channel_name}" in strings.get(translation_key, {}).get("name", "")
    ) == description.get("names_channel", False)


def test_switch_translation_key_fallback() -> None:
    """Test translation_key falls back to _attr_translation_key.

    Every switch has an entity description, so Home Assistant cannot reach the
    fallback.
    """
    channel = build_channel(
        SwitchActuator,
        build_device(SERIAL),
        inputs={Pairing.AL_SWITCH_ON_OFF: "1"},
        outputs={Pairing.AL_INFO_ON_OFF: "1"},
    )
    entity = FreeAtHomeSwitchEntity(
        channel,
        value_attribute="state",
        entity_description_kwargs={"key": "SwitchActuator"},
        sysap_serial_number="TEST123456",
        create_subdevices=False,
    )
    entity._attr_translation_key = "custom_translation"

    # The entity description takes precedence over _attr_translation_key.
    assert entity.translation_key is None

    del entity.entity_description
    assert entity.translation_key == "custom_translation"
