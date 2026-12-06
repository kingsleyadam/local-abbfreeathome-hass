"""Create ABB-free@home binary sensor entities."""

from typing import Any

from abbfreeathome.channels.air_quality_sensor import AirQualitySensor
from abbfreeathome.channels.brightness_sensor import BrightnessSensor
from abbfreeathome.channels.carbon_monoxide_sensor import CarbonMonoxideSensor
from abbfreeathome.channels.movement_detector import (
    BlockableMovementDetector,
    MovementDetector,
)
from abbfreeathome.channels.rain_sensor import RainSensor
from abbfreeathome.channels.smoke_detector import SmokeDetector
from abbfreeathome.channels.temperature_sensor import TemperatureSensor
from abbfreeathome.channels.wind_sensor import WindSensor
from abbfreeathome.channels.window_door_sensor import WindowDoorSensor

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import UNDEFINED

from .const import CONF_CREATE_SUBDEVICES, CONF_SERIAL, DOMAIN
from .entity import (
    ChannelGetter,
    FreeAtHomeEntity,
    async_setup_platform_entities,
    channel_entity_name,
    main_feature_name,
)
from .helpers import AnyDeviceInfo, async_get_sub_device_info

BINARY_SENSOR_DESCRIPTIONS = {
    "AirQualitySensorCO2Alert": {
        "channel_class": AirQualitySensor,
        "value_attribute": "co2_alert",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.GAS,
            "translation_key": "air_quality_sensor_co2_alert",
        },
    },
    "AirQualitySensorVOCAlert": {
        "channel_class": AirQualitySensor,
        "value_attribute": "voc_alert",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.GAS,
            "translation_key": "air_quality_sensor_voc_alert",
        },
    },
    "CarbonMonoxideSensorOnOff": {
        "channel_class": CarbonMonoxideSensor,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.CO,
            "translation_key": "carbon_monoxide_sensor",
        },
    },
    "MovementDetectorMotion": {
        "channel_class": MovementDetector,
        "value_attribute": "state",
        "main_feature": True,
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.MOTION,
            "translation_key": "movement_detector_motion",
        },
    },
    "BlockableMovementDetectorMotion": {
        "channel_class": BlockableMovementDetector,
        "value_attribute": "state",
        "main_feature": True,
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.MOTION,
            "translation_key": "movement_detector_motion",
        },
    },
    "SmokeDetectorOnOff": {
        "channel_class": SmokeDetector,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.SMOKE,
            "translation_key": "smoke_detector",
        },
    },
    "WindowDoorSensorOnOff": {
        "channel_class": WindowDoorSensor,
        "value_attribute": "state",
        "main_feature": True,
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.WINDOW,
            "translation_key": "window_door",
        },
    },
    "RainSensorOnOff": {
        "channel_class": RainSensor,
        "value_attribute": "state",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.MOISTURE,
            "translation_key": "rain_sensor",
        },
    },
    "BrightnessSensorOnOff": {
        "channel_class": BrightnessSensor,
        "value_attribute": "alarm",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.LIGHT,
            "translation_key": "brightness_sensor",
        },
    },
    "TemperatureSensorOnOff": {
        "channel_class": TemperatureSensor,
        "value_attribute": "alarm",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.COLD,
            "translation_key": "temperature_sensor",
        },
    },
    "WindSensorOnOff": {
        "channel_class": WindSensor,
        "value_attribute": "alarm",
        "entity_description_kwargs": {
            "device_class": BinarySensorDeviceClass.MOVING,
            "translation_key": "wind_sensor",
        },
    },
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensor entities."""

    def build_entities(
        get_channels: ChannelGetter,
    ) -> list[FreeAtHomeBinarySensorEntity]:
        return [
            FreeAtHomeBinarySensorEntity(
                channel,
                value_attribute=description.get("value_attribute"),
                main_feature=description.get("main_feature", False),
                entity_description_kwargs={"key": key}
                | description.get("entity_description_kwargs"),
                sysap_serial_number=entry.data[CONF_SERIAL],
                create_subdevices=entry.data[CONF_CREATE_SUBDEVICES],
            )
            for key, description in BINARY_SENSOR_DESCRIPTIONS.items()
            for channel in get_channels(description.get("channel_class"))
            if getattr(channel, description.get("value_attribute")) is not None
        ]

    async_setup_platform_entities(hass, entry, async_add_entities, build_entities)


class FreeAtHomeBinarySensorEntity(FreeAtHomeEntity, BinarySensorEntity):
    """Defines a free@home binary sensor entity."""

    def __init__(
        self,
        channel: AirQualitySensor
        | BrightnessSensor
        | CarbonMonoxideSensor
        | MovementDetector
        | RainSensor
        | SmokeDetector
        | TemperatureSensor
        | WindowDoorSensor
        | WindSensor,
        value_attribute: str,
        entity_description_kwargs: dict[str, Any],
        sysap_serial_number: str,
        create_subdevices: bool,
        main_feature: bool = False,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__()
        self._channel = channel
        self._value_attribute = value_attribute
        self._sysap_serial_number = sysap_serial_number
        self._create_subdevices = create_subdevices

        self.entity_description = BinarySensorEntityDescription(
            has_entity_name=True,
            name=channel_entity_name(channel, create_subdevices),
            translation_placeholders={"channel_id": channel.channel_id},
            **entity_description_kwargs,
        )
        # Set _attr_name, because a translated name would override the
        # description's name.
        if (
            main_feature
            and (name := main_feature_name(channel, create_subdevices)) is not UNDEFINED
        ):
            self._attr_name = name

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

    async def async_update(self) -> None:
        """Refresh the value from the SysAP.

        The entity does not poll, so this runs only when the entity is updated
        on request, such as with the homeassistant.update_entity action.
        """
        await self._async_refresh_channel(self._value_attribute)

    @property
    def device_info(self) -> AnyDeviceInfo:
        """Information about this entity/device."""
        if self._create_subdevices and self._channel.device.is_multi_device:
            return async_get_sub_device_info(
                self.hass, self.platform.config_entry.entry_id, self._channel
            )

        return DeviceInfo(identifiers={(DOMAIN, self._channel.device_serial)})

    @property
    def is_on(self) -> bool | None:
        """Return state of the binary sensor."""
        return getattr(self._channel, self._value_attribute)

    @property
    def translation_key(self):
        """Return the translation key to translate the entity's name and states.

        If the device_name and channel_name are the same, then this sensor is not the
        main feature of the device and should have it's name translated.
        """
        _translation_key = None
        if hasattr(self, "_attr_translation_key"):
            _translation_key = self._attr_translation_key
        if hasattr(self, "entity_description"):
            _translation_key = self.entity_description.translation_key

        return _translation_key

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self._channel.device_serial}_{self._channel.channel_id}_{self.entity_description.key}"
