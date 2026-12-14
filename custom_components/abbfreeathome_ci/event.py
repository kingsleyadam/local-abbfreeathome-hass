"""Create ABB-free@home event entities."""

from collections.abc import Callable
from typing import Any

from abbfreeathome.channels.blind_sensor import BlindSensor, BlindSensorState
from abbfreeathome.channels.cover_actuator import (
    AtticWindowActuator,
    AwningActuator,
    BlindActuator,
    ShutterActuator,
)
from abbfreeathome.channels.des_door_ringing_sensor import DesDoorRingingSensor
from abbfreeathome.channels.force_on_off_sensor import (
    ForceOnOffSensor,
    ForceOnOffSensorState,
)
from abbfreeathome.channels.switch_sensor import (
    DimmingSensor,
    DimmingSensorState,
    StaircaseLightSensor,
    SwitchSensor,
    SwitchSensorState,
)
from abbfreeathome.channels.virtual.virtual_dimming_actuator import (
    VirtualDimmingActuator,
    VirtualDimmingRequestState,
)
from abbfreeathome.channels.virtual.virtual_room_temperature_controller import (
    VirtualRoomTemperatureController,
)
from abbfreeathome.channels.virtual.virtual_switch_actuator import VirtualSwitchActuator

from homeassistant.components.event import (
    EventDeviceClass,
    EventEntity,
    EventEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_CREATE_SUBDEVICES, CONF_SERIAL, DOMAIN
from .entity import (
    ChannelGetter,
    FreeAtHomeEntity,
    async_setup_platform_entities,
    channel_entity_name,
    channel_label,
)
from .helpers import AnyDeviceInfo, async_get_sub_device_info

# Events with "names_channel" tell the channels of a device apart: their
# translated name has the channel_label() in front, and the translation key with
# "_without_channel" appended names only the feature where no label is needed.
EVENT_DESCRIPTIONS = {
    "EventVirtualDimmingActuatorOnOff": {
        "channel_class": VirtualDimmingActuator,
        "event_type_callback": lambda state: (
            ("on" if state else "off") if state is not None else None
        ),
        "state_attribute": "requested_state",
        "entity_description_kwargs": {
            # compat: homeassistant<2026.8 - repeated events get distinct timestamps
            "force_update": True,
            "device_class": EventDeviceClass.BUTTON,
            "event_types": ["on", "off"],
            "translation_key": "virtual_dimming_actuator_onoff",
        },
        "names_channel": True,
    },
    "EventVirtualDimmingActuatorDimming": {
        "channel_class": VirtualDimmingActuator,
        "event_type_callback": lambda state: (
            state if state != VirtualDimmingRequestState.unknown.name else None
        ),
        "state_attribute": "requested_dimming_state",
        "entity_description_kwargs": {
            # compat: homeassistant<2026.8 - repeated events get distinct timestamps
            "force_update": True,
            "device_class": EventDeviceClass.BUTTON,
            "event_types": [
                state.name
                for state in VirtualDimmingRequestState
                if state is not VirtualDimmingRequestState.unknown
            ],
            "translation_key": "virtual_dimming_actuator_dimming",
        },
        "names_channel": True,
    },
    "EventVirtualDimmingActuatorBrightness": {
        "channel_class": VirtualDimmingActuator,
        "event_type_callback": lambda brightness: (
            "requested_brightness" if brightness is not None else None
        ),
        "state_attribute": "requested_brightness",
        "entity_description_kwargs": {
            # compat: homeassistant<2026.8 - repeated events get distinct timestamps
            "force_update": True,
            "event_types": ["requested_brightness"],
            "translation_key": "virtual_dimming_actuator_brightness",
        },
        "names_channel": True,
        "extra_data": "requested_brightness",
    },
    **{
        f"Event{channel_class.__name__}RequestedPosition": {
            "channel_class": channel_class,
            "event_type_callback": lambda position: (
                "requested_position" if position is not None else None
            ),
            "state_attribute": "target_position",
            "entity_description_kwargs": {
                # compat: homeassistant<2026.8 - repeated events get distinct timestamps
                "force_update": True,
                "event_types": ["requested_position"],
                "translation_key": "cover_actuator_requested_position",
            },
            "names_channel": True,
            "extra_data": "target_position",
            # The library uses 0 = open; Home Assistant uses 0 = closed.
            "extra_data_callback": lambda position: 100 - position,
        }
        for channel_class in (
            AtticWindowActuator,
            AwningActuator,
            BlindActuator,
            ShutterActuator,
        )
    },
    "EventBlindSensorState": {
        "channel_class": BlindSensor,
        "event_type_callback": lambda state: state,
        "state_attribute": "state",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            "event_types": [state.name for state in BlindSensorState],
            "translation_key": "blind_sensor",
        },
        "names_channel": True,
    },
    "EventDesDoorRingingSensorActivated": {
        "channel_class": DesDoorRingingSensor,
        # Fire the standard doorbell "ring" event type alongside the legacy
        # "activated" type. "ring" matches
        # homeassistant.components.event.DoorbellEventType.RING ("ring"), which
        # doorbell event entities must expose; "activated" is retained for
        # backwards compatibility with existing automations. The string literals
        # are used so the integration keeps working on Home Assistant versions
        # predating the DoorbellEventType enum.
        # https://developers.home-assistant.io/blog/2026/04/15/doorbell-standard-event-type
        # Event type "activated" will be removed in a future release of this integration.
        "event_type_callback": lambda: ["ring", "activated"],
        "state_attribute": "",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.DOORBELL,
            "event_types": ["ring", "activated"],
            "translation_key": "des_door_ringing_sensor",
        },
    },
    "EventDimmingSensorState": {
        "channel_class": DimmingSensor,
        "event_type_callback": lambda state: state,
        "state_attribute": "state",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            # Drop the shared names in order; a set would order them
            # differently on every start.
            "event_types": list(
                dict.fromkeys(
                    [state.name for state in SwitchSensorState]
                    + [state.name for state in DimmingSensorState]
                )
            ),
            "translation_key": "dimming_sensor",
        },
        "names_channel": True,
    },
    "EventForceOnOffSensorOnOff": {
        "channel_class": ForceOnOffSensor,
        "event_type_callback": lambda state: state,
        "state_attribute": "state",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            "event_types": [state.name for state in ForceOnOffSensorState],
            "translation_key": "force_on_off_sensor",
        },
        "names_channel": True,
    },
    "EventStaircaseLightSensorOnOff": {
        "channel_class": StaircaseLightSensor,
        "event_type_callback": lambda state: state,
        "state_attribute": "state",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            "event_types": [state.name for state in SwitchSensorState],
            "translation_key": "staircase_light_sensor",
        },
        "names_channel": True,
    },
    "EventSwitchSensorOnOff": {
        "channel_class": SwitchSensor,
        "event_type_callback": lambda state: state,
        "state_attribute": "state",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            "event_types": [state.name for state in SwitchSensorState],
            "translation_key": "switch_sensor",
        },
        "names_channel": True,
    },
    "EventVirtualRoomTemperatureControllerOnOff": {
        "channel_class": VirtualRoomTemperatureController,
        "event_type_callback": lambda requested_state: (
            "on" if requested_state else "off"
        ),
        "state_attribute": "requested_state",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            "event_types": ["on", "off"],
            "translation_key": "virtual_room_temperature_controller_onoff",
        },
        "names_channel": True,
    },
    "EventVirtualRoomTemperatureControllerEcoOnOff": {
        "channel_class": VirtualRoomTemperatureController,
        "event_type_callback": lambda requested_eco_mode: (
            "on" if requested_eco_mode else "off"
        ),
        "state_attribute": "requested_eco_mode",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            "event_types": ["on", "off"],
            "translation_key": "virtual_room_temperature_controller_ecoonoff",
        },
        "names_channel": True,
    },
    "EventVirtualRoomTemperatureControllerTargetTemperature": {
        "channel_class": VirtualRoomTemperatureController,
        "event_type_callback": lambda requested_target_temperature: (
            "requested_target_temperature"
        ),
        "state_attribute": "requested_target_temperature",
        "entity_description_kwargs": {
            "event_types": ["requested_target_temperature"],
            "translation_key": "virtual_room_temperature_controller_target_temperature",
        },
        "names_channel": True,
        "extra_data": "requested_target_temperature",
    },
    "EventVirtualSwitchActuatorOnOff": {
        "channel_class": VirtualSwitchActuator,
        "event_type_callback": lambda requested_state: (
            "on" if requested_state else "off"
        ),
        "state_attribute": "requested_state",
        "entity_description_kwargs": {
            "device_class": EventDeviceClass.BUTTON,
            "event_types": ["on", "off"],
            "translation_key": "virtual_switch_actuator_onoff",
        },
        "names_channel": True,
    },
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up event entities."""

    def build_entities(get_channels: ChannelGetter) -> list[FreeAtHomeEventEntity]:
        return [
            FreeAtHomeEventEntity(
                channel,
                state_attribute=description.get("state_attribute"),
                entity_description_kwargs={"key": key}
                | description.get("entity_description_kwargs"),
                sysap_serial_number=entry.data[CONF_SERIAL],
                create_subdevices=entry.data[CONF_CREATE_SUBDEVICES],
                event_type_callback=description.get("event_type_callback"),
                extra_data=description.get("extra_data")
                if "extra_data" in description
                else None,
                extra_data_callback=description.get("extra_data_callback"),
                names_channel=description.get("names_channel", False),
            )
            for key, description in EVENT_DESCRIPTIONS.items()
            for channel in get_channels(description.get("channel_class"))
        ]

    async_setup_platform_entities(hass, entry, async_add_entities, build_entities)


class FreeAtHomeEventEntity(FreeAtHomeEntity, EventEntity):
    """free@home Event Entity."""

    def __init__(
        self,
        channel: AtticWindowActuator
        | AwningActuator
        | BlindActuator
        | BlindSensor
        | DesDoorRingingSensor
        | DimmingSensor
        | ForceOnOffSensor
        | ShutterActuator
        | StaircaseLightSensor
        | SwitchSensor
        | VirtualDimmingActuator
        | VirtualSwitchActuator,
        state_attribute: str,
        entity_description_kwargs: dict[str, Any],
        sysap_serial_number: str,
        create_subdevices: bool,
        event_type_callback: callback,
        extra_data: str | None = None,
        extra_data_callback: Callable[[Any], Any] | None = None,
        names_channel: bool = False,
    ) -> None:
        """Initialize the event entity."""
        super().__init__()
        self._channel = channel
        self._state_attribute = state_attribute
        self._sysap_serial_number = sysap_serial_number
        self._create_subdevices = create_subdevices
        self._event_type_callback = event_type_callback
        self._extra_data = extra_data
        self._extra_data_callback = extra_data_callback

        label = channel_label(channel, create_subdevices)
        if names_channel and label is None:
            entity_description_kwargs = {
                **entity_description_kwargs,
                "translation_key": (
                    f"{entity_description_kwargs['translation_key']}_without_channel"
                ),
            }

        self.entity_description = EventEntityDescription(
            has_entity_name=True,
            name=channel_entity_name(channel, create_subdevices),
            translation_placeholders={
                "channel_id": channel.channel_id,
                "channel_name": label or "",
            },
            **entity_description_kwargs,
        )

    @callback
    def _async_handle_event(self) -> None:
        """Handle the event."""

        if hasattr(self._channel, self._state_attribute):
            event_type = self._event_type_callback(
                getattr(self._channel, self._state_attribute)
            )
        else:
            event_type = self._event_type_callback()

        if event_type is None:
            return

        _extra_data = None

        if self._extra_data and hasattr(self._channel, self._extra_data):
            _extra_data = getattr(self._channel, self._extra_data)
            if self._extra_data_callback is not None:
                _extra_data = self._extra_data_callback(_extra_data)

        # A callback may return a single event type or a list of them (e.g. a
        # standard type fired alongside a legacy one for backwards
        # compatibility). Normalize to a list and fire each one.
        event_types = event_type if isinstance(event_type, list) else [event_type]
        for _event_type in event_types:
            self._trigger_event(_event_type, {"extra_data": _extra_data})
            self.async_write_ha_state()

    async def async_added_to_hass(self) -> None:
        """Entity being added to hass."""
        await super().async_added_to_hass()
        if len(self._state_attribute) > 0:
            self._channel.register_callback(
                callback_attribute=self._state_attribute,
                callback=self._async_handle_event,
            )
        else:
            self._channel.register_callback(
                callback_attribute="state", callback=self._async_handle_event
            )

    async def async_will_remove_from_hass(self) -> None:
        """Entity being removed from hass."""
        if len(self._state_attribute) > 0:
            self._channel.remove_callback(
                callback_attribute=self._state_attribute,
                callback=self._async_handle_event,
            )
        else:
            self._channel.remove_callback(
                callback_attribute="state", callback=self._async_handle_event
            )

    @property
    def device_info(self) -> AnyDeviceInfo:
        """Information about this entity/device."""
        if self._create_subdevices and self._channel.device.is_multi_device:
            return async_get_sub_device_info(
                self.hass, self.platform.config_entry.entry_id, self._channel
            )

        return DeviceInfo(identifiers={(DOMAIN, self._channel.device_serial)})

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self._channel.device_serial}_{self._channel.channel_id}_{self.entity_description.key}"
