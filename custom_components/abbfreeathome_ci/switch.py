"""Create ABB-free@home switch entities."""

from typing import Any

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

from homeassistant.components.switch import (
    SwitchDeviceClass,
    SwitchEntity,
    SwitchEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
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

# Switches with "names_channel" tell the channels of a device apart: their
# translated name has the channel_label() in front, and the translation key with
# "_without_channel" appended names only the feature where no label is needed.
SWITCH_DESCRIPTIONS = {
    "DimmingSensorLed": {
        "channel_class": DimmingSensor,
        "value_attribute": "led",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "sensor_led",
        },
        "names_channel": True,
    },
    "SwitchActuator": {
        "channel_class": SwitchActuator,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
        },
    },
    "MWireSwitchActuator": {
        "channel_class": MWireSwitchActuator,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
        },
    },
    "SwitchSensorLed": {
        "channel_class": SwitchSensor,
        "value_attribute": "led",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "sensor_led",
        },
        "names_channel": True,
    },
    "VirtualBrightessSensorAlarm": {
        "channel_class": VirtualBrightnessSensor,
        "value_attribute": "alarm",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "virtual_brightness_sensor",
        },
    },
    "VirtualRainSensorAlarm": {
        "channel_class": VirtualRainSensor,
        "value_attribute": "alarm",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "virtual_rain_sensor",
        },
    },
    "VirtualRoomTemperatureControllerOnOff": {
        "channel_class": VirtualRoomTemperatureController,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "virtual_rtc",
        },
    },
    "VirtualRoomTemperatureControllerECOOnOff": {
        "channel_class": VirtualRoomTemperatureController,
        "value_attribute": "eco_mode",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "virtual_rtc_eco",
        },
    },
    "VirtualSwitchActuatorOnOff": {
        "channel_class": VirtualSwitchActuator,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
        },
    },
    "VirtualWindSensorAlarm": {
        "channel_class": VirtualWindSensor,
        "value_attribute": "alarm",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "virtual_wind_sensor",
        },
    },
    "VirtualWindowDoorSensorOnOff": {
        "channel_class": VirtualWindowDoorSensor,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
        },
    },
    "VirtualTemperatureSensorAlarm": {
        "channel_class": VirtualTemperatureSensor,
        "value_attribute": "alarm",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "virtual_temperature_sensor",
        },
    },
    "WelcomeIPMuteActuator": {
        "channel_class": WelcomeIPMuteActuator,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "welcome_ip_mute_actuator",
        },
    },
    "BlockableMovementDetector": {
        "channel_class": BlockableMovementDetector,
        "value_attribute": "blocked",
        "entity_description_kwargs": {
            "device_class": SwitchDeviceClass.SWITCH,
            "translation_key": "movement_detector_block",
        },
    },
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switches."""

    def build_entities(get_channels: ChannelGetter) -> list[FreeAtHomeSwitchEntity]:
        return [
            FreeAtHomeSwitchEntity(
                channel,
                value_attribute=description.get("value_attribute"),
                entity_description_kwargs={"key": key}
                | description.get("entity_description_kwargs"),
                sysap_serial_number=entry.data[CONF_SERIAL],
                create_subdevices=entry.data[CONF_CREATE_SUBDEVICES],
                names_channel=description.get("names_channel", False),
            )
            for key, description in SWITCH_DESCRIPTIONS.items()
            for channel in get_channels(description.get("channel_class"))
            if getattr(channel, description.get("value_attribute")) is not None
        ]

    async_setup_platform_entities(hass, entry, async_add_entities, build_entities)


class FreeAtHomeSwitchEntity(FreeAtHomeEntity, SwitchEntity):
    """Defines a free@home switch entity."""

    def __init__(
        self,
        channel: BlockableMovementDetector
        | DimmingSensor
        | MWireSwitchActuator
        | SwitchActuator
        | SwitchSensor
        | VirtualBrightnessSensor
        | VirtualRainSensor
        | VirtualRoomTemperatureController
        | VirtualSwitchActuator
        | VirtualTemperatureSensor
        | VirtualWindSensor
        | VirtualWindowDoorSensor
        | WelcomeIPMuteActuator,
        value_attribute: str,
        entity_description_kwargs: dict[str, Any],
        sysap_serial_number: str,
        create_subdevices: bool,
        names_channel: bool = False,
    ) -> None:
        """Initialize the switch."""
        super().__init__()
        self._channel = channel
        self._value_attribute = value_attribute
        self._sysap_serial_number = sysap_serial_number
        self._create_subdevices = create_subdevices

        label = channel_label(channel, create_subdevices)
        if names_channel and label is None:
            entity_description_kwargs = {
                **entity_description_kwargs,
                "translation_key": (
                    f"{entity_description_kwargs['translation_key']}_without_channel"
                ),
            }

        self.entity_description = SwitchEntityDescription(
            has_entity_name=True,
            name=channel_entity_name(channel, create_subdevices),
            translation_placeholders={
                "channel_id": channel.channel_id,
                "channel_name": label or "",
            },
            **entity_description_kwargs,
        )

    async def async_added_to_hass(self) -> None:
        """Run when this Entity has been added to HA."""
        await super().async_added_to_hass()
        self._channel.register_callback(
            callback_attribute=self._value_attribute, callback=self.async_write_ha_state
        )

    async def async_will_remove_from_hass(self) -> None:
        """Entity being removed from hass."""
        self._channel.remove_callback(
            callback_attribute=self._value_attribute, callback=self.async_write_ha_state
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
    def translation_key(self):
        """Return the translation key to translate the entity's name and states.

        if the device_name and channel_name are the same, then this sensor is not the
        main feature of the device and should have it's name translated.
        """
        _translation_key = None
        if hasattr(self, "_attr_translation_key"):
            _translation_key = self._attr_translation_key
        if hasattr(self, "entity_description"):
            _translation_key = self.entity_description.translation_key

        return _translation_key

    @property
    def is_on(self) -> bool | None:
        """Return state of the switch."""
        return getattr(self._channel, self._value_attribute)

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID.

        This is for backward-compatibility, so that existing switch-unique_ids will not change.
        """
        if (
            hasattr(self.entity_description, "translation_key")
            and self.entity_description.translation_key is not None
        ):
            return f"{self._channel.device_serial}_{self._channel.channel_id}_{self.entity_description.key}"

        return f"{self._channel.device_serial}_{self._channel.channel_id}_switch"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the switch on."""
        _method = getattr(self._channel, f"turn_on_{self._value_attribute}", None)

        if callable(_method):
            await _method()
        else:
            await self._channel.turn_on()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the switch off."""
        _method = getattr(self._channel, f"turn_off_{self._value_attribute}", None)

        if callable(_method):
            await _method()
        else:
            await self._channel.turn_off()

    async def async_update(self) -> None:
        """Refresh the channel's values from the SysAP.

        The entity does not poll, so this runs only when the entity is updated
        on request, such as with the homeassistant.update_entity action.
        """
        await self._async_refresh_channel()
