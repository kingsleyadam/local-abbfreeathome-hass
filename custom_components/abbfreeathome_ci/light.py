"""Create ABB-free@home light entities."""

from typing import Any

from abbfreeathome.channels.dimming_actuator import (
    ColorTemperatureActuator,
    DimmingActuator,
)
from abbfreeathome.channels.virtual.virtual_dimming_actuator import (
    VirtualDimmingActuator,
)

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    DEFAULT_MAX_KELVIN,
    DEFAULT_MIN_KELVIN,
    ColorMode,
    LightEntity,
    LightEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.color import brightness_to_value, value_to_brightness

from .const import CONF_CREATE_SUBDEVICES, CONF_SERIAL, DOMAIN
from .entity import (
    ChannelGetter,
    FreeAtHomeEntity,
    async_setup_platform_entities,
    channel_entity_name,
)
from .helpers import AnyDeviceInfo, async_get_sub_device_info

BRIGHTNESS_SCALE = (1, 100)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up lights."""

    def build_entities(get_channels: ChannelGetter) -> list[FreeAtHomeLightEntity]:
        return [
            FreeAtHomeLightEntity(
                channel,
                sysap_serial_number=entry.data[CONF_SERIAL],
                create_subdevices=entry.data[CONF_CREATE_SUBDEVICES],
            )
            for channel_class in (
                DimmingActuator,
                ColorTemperatureActuator,
                VirtualDimmingActuator,
            )
            for channel in get_channels(channel_class)
        ]

    async_setup_platform_entities(hass, entry, async_add_entities, build_entities)


class FreeAtHomeLightEntity(FreeAtHomeEntity, LightEntity):
    """Defines a free@home light entity."""

    _attr_should_poll: bool = False
    _callback_attributes: list[str] = [
        "state",
        "brightness",
    ]

    def __init__(
        self,
        channel: DimmingActuator | ColorTemperatureActuator | VirtualDimmingActuator,
        sysap_serial_number: str,
        create_subdevices: bool,
    ) -> None:
        """Initialize the light."""
        super().__init__()
        self._channel = channel
        self._sysap_serial_number = sysap_serial_number
        self._create_subdevices = create_subdevices

        self.entity_description = LightEntityDescription(
            has_entity_name=True,
            key="light",
            name=channel_entity_name(channel, create_subdevices),
        )

    async def async_added_to_hass(self) -> None:
        """Run when this Entity has been added to HA."""
        await super().async_added_to_hass()
        for _callback_attribute in self._callback_attributes:
            self._channel.register_callback(
                callback_attribute=_callback_attribute,
                callback=self.async_write_ha_state,
            )
        if hasattr(self._channel, "color_temperature"):
            self._channel.register_callback(
                callback_attribute="color_temperature",
                callback=self.async_write_ha_state,
            )

    async def async_will_remove_from_hass(self) -> None:
        """Entity being removed from hass."""
        for _callback_attribute in self._callback_attributes:
            self._channel.remove_callback(
                callback_attribute=_callback_attribute,
                callback=self.async_write_ha_state,
            )
        if hasattr(self._channel, "color_temperature"):
            self._channel.remove_callback(
                callback_attribute="color_temperature",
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
    def is_on(self) -> bool | None:
        """Return state of the light."""
        return self._channel.state

    @property
    def brightness(self) -> int | None:
        """Return the current brightness."""
        if self._channel.brightness is None:
            return None
        if self._channel.brightness == 0:
            return 0
        return value_to_brightness(BRIGHTNESS_SCALE, self._channel.brightness)

    def _color_temperature_bounds(self) -> tuple[int, int] | None:
        """Return the warmest and coolest color temperature in Kelvin.

        Return None for a light without a color temperature, and when the
        bounds are unknown or the warmest is not below the coolest.
        """
        if not hasattr(self._channel, "color_temperature"):
            return None
        warmest = self._channel.color_temperature_warmest
        coolest = self._channel.color_temperature_coolest
        if warmest is None or coolest is None or warmest >= coolest:
            return None
        return warmest, coolest

    @property
    def color_temp_kelvin(self) -> int | None:
        """Return the color temperature in Kelvin."""
        bounds = self._color_temperature_bounds()
        if bounds is None or self._channel.color_temperature is None:
            return None
        return round(map_range(self._channel.color_temperature, 0, 100, *bounds))

    @property
    def min_color_temp_kelvin(self) -> int:
        """Return the warmest color temperature in Kelvin the light supports."""
        bounds = self._color_temperature_bounds()
        return DEFAULT_MIN_KELVIN if bounds is None else bounds[0]

    @property
    def max_color_temp_kelvin(self) -> int:
        """Return the coolest color temperature in Kelvin the light supports."""
        bounds = self._color_temperature_bounds()
        return DEFAULT_MAX_KELVIN if bounds is None else bounds[1]

    @property
    def color_mode(self) -> str | None:
        """Return the color mode of the light."""
        if hasattr(self._channel, "color_temperature"):
            return ColorMode.COLOR_TEMP
        return ColorMode.BRIGHTNESS

    @property
    def supported_color_modes(self) -> set[str] | None:
        """Flag supported color modes."""
        if hasattr(self._channel, "color_temperature"):
            return {ColorMode.COLOR_TEMP}
        return {ColorMode.BRIGHTNESS}

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self._channel.device_serial}_{self._channel.channel_id}_light"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the light on."""
        switch_on = True
        if ATTR_BRIGHTNESS in kwargs:
            await self._channel.set_brightness(
                int(brightness_to_value(BRIGHTNESS_SCALE, kwargs[ATTR_BRIGHTNESS]))
            )
            # Virtual brightness feedback does not update switching feedback.
            switch_on = isinstance(self._channel, VirtualDimmingActuator)

        # Set after the brightness, which switches the light on, so the color
        # temperature applies even if the light ignores one while it is off.
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            bounds = self._color_temperature_bounds()
            # Without usable bounds, skip the color temperature but still turn
            # the light on.
            if bounds is not None:
                await self._channel.set_color_temperature(
                    round(map_range(kwargs[ATTR_COLOR_TEMP_KELVIN], *bounds, 0, 100))
                )
                switch_on = False

        if not switch_on:
            return
        await self._channel.turn_on()
        if isinstance(self._channel, VirtualDimmingActuator):
            self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the light off."""
        await self._channel.turn_off()
        if isinstance(self._channel, VirtualDimmingActuator):
            self.async_write_ha_state()

    async def async_update(self) -> None:
        """Refresh the channel's values from the SysAP.

        The entity does not poll, so this runs only when the entity is updated
        on request, such as with the homeassistant.update_entity action.
        """
        await self._async_refresh_channel()


def map_range(
    value: float,
    from_min: int,
    from_max: int,
    to_min: int,
    to_max: int,
) -> float:
    """Map a value from one range to another."""
    return (value - from_min) * (to_max - to_min) / (from_max - from_min) + to_min
