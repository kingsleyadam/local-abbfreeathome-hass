"""Create ABB-free@home valve entities."""

from typing import Any

from abbfreeathome.channels.valve_actuator import (
    CoolingActuator,
    HeatingActuator,
    HeatingCoolingActuator,
)

from homeassistant.components.valve import (
    ValveDeviceClass,
    ValveEntity,
    ValveEntityDescription,
    ValveEntityFeature,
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

VALVE_DESCRIPTIONS = {
    "HeatingActuatorValve": {
        "channel_class": HeatingActuator,
        "position_attribute": "position",
        "set_position_method": "set_position",
        "callback_attributes": ["position"],
        "main_feature": True,
        "entity_description_kwargs": {
            "device_class": ValveDeviceClass.WATER,
            "translation_key": "heating_actuator",
        },
    },
    "CoolingActuatorValve": {
        "channel_class": CoolingActuator,
        "position_attribute": "position",
        "set_position_method": "set_position",
        "callback_attributes": ["position"],
        "main_feature": True,
        "entity_description_kwargs": {
            "device_class": ValveDeviceClass.WATER,
            "translation_key": "cooling_actuator",
        },
    },
    "HeatingCoolingActuatorHeatingValve": {
        "channel_class": HeatingCoolingActuator,
        "position_attribute": "heating_position",
        "set_position_method": "set_heating_position",
        "callback_attributes": ["heating_position"],
        "entity_description_kwargs": {
            "device_class": ValveDeviceClass.WATER,
            "translation_key": "heating_actuator",
        },
    },
    "HeatingCoolingActuatorCoolingValve": {
        "channel_class": HeatingCoolingActuator,
        "position_attribute": "cooling_position",
        "set_position_method": "set_cooling_position",
        "callback_attributes": ["cooling_position"],
        "entity_description_kwargs": {
            "device_class": ValveDeviceClass.WATER,
            "translation_key": "cooling_actuator",
        },
    },
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up valves."""

    def build_entities(get_channels: ChannelGetter) -> list[FreeAtHomeValveEntity]:
        return [
            FreeAtHomeValveEntity(
                channel,
                position_attribute=description.get("position_attribute"),
                set_position_method=description.get("set_position_method"),
                callback_attributes=description.get("callback_attributes"),
                main_feature=description.get("main_feature", False),
                entity_description_kwargs={"key": key}
                | description.get("entity_description_kwargs"),
                sysap_serial_number=entry.data[CONF_SERIAL],
                create_subdevices=entry.data[CONF_CREATE_SUBDEVICES],
            )
            for key, description in VALVE_DESCRIPTIONS.items()
            for channel in get_channels(description.get("channel_class"))
        ]

    async_setup_platform_entities(hass, entry, async_add_entities, build_entities)


class FreeAtHomeValveEntity(FreeAtHomeEntity, ValveEntity):
    """Defines a free@home valve entity."""

    def __init__(
        self,
        channel: HeatingActuator | CoolingActuator | HeatingCoolingActuator,
        position_attribute: str,
        set_position_method: str,
        callback_attributes: list[str],
        entity_description_kwargs: dict[str, Any],
        sysap_serial_number: str,
        create_subdevices: bool,
        main_feature: bool = False,
    ) -> None:
        """Initialize the valve."""
        super().__init__()
        self._channel = channel
        self._position_attribute = position_attribute
        self._set_position_method = set_position_method
        self._callback_attributes = callback_attributes
        self._sysap_serial_number = sysap_serial_number
        self._create_subdevices = create_subdevices

        self.entity_description = ValveEntityDescription(
            has_entity_name=True,
            name=channel_entity_name(channel, create_subdevices),
            entity_registry_enabled_default=False,
            reports_position=True,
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
        for callback_attribute in self._callback_attributes:
            self._channel.register_callback(
                callback_attribute=callback_attribute,
                callback=self.async_write_ha_state,
            )

    async def async_will_remove_from_hass(self) -> None:
        """Entity being removed from hass."""
        for callback_attribute in self._callback_attributes:
            self._channel.remove_callback(
                callback_attribute=callback_attribute,
                callback=self.async_write_ha_state,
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
    def current_valve_position(self) -> int | None:
        """Return position of the valve."""
        return getattr(self._channel, self._position_attribute)

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        # Maintain backward compatibility: use "_valve" for HeatingActuatorValve
        if self.entity_description.key == "HeatingActuatorValve":
            return f"{self._channel.device_serial}_{self._channel.channel_id}_valve"
        return f"{self._channel.device_serial}_{self._channel.channel_id}_{self.entity_description.key}"

    @property
    def supported_features(self) -> int | None:
        """Return supported features."""
        return ValveEntityFeature.SET_POSITION

    async def async_set_valve_position(self, position: int) -> None:
        """Move the valve to a specific position."""
        await getattr(self._channel, self._set_position_method)(position)

    async def async_update(self) -> None:
        """Refresh the channel's values from the SysAP.

        The entity does not poll, so this runs only when the entity is updated
        on request, such as with the homeassistant.update_entity action.
        """
        await self._async_refresh_channel()
