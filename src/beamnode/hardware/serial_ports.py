"""Find USB serial devices by identity instead of by enumeration order.

``/dev/ttyUSBn`` numbers depend on the order devices enumerate, which can
change after a reboot or a replug. A node with both the anemometer Arduino and
the Victron VE.Direct cable can therefore swap ``ttyUSB0`` and ``ttyUSB1``.
This module picks the anemometer's port from config or from its USB
vendor/product id, and fails loudly when it cannot tell.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

#: USB (vendor, product) ids of the anemometer's Arduino: CH340 serial converter.
ANEMOMETER_USB_IDS = frozenset({(0x1A86, 0x7523)})

#: Configured ports that mean "auto-select". ``/dev/ttyUSB1`` is the
#: enumeration-ordered default carried over from Prototype2 configs.
LEGACY_AUTO_PORTS = frozenset({"/dev/ttyUSB1"})
AUTO_VALUES = frozenset({"", "auto"})

DEFAULT_ANEMOMETER_BAUD = 9600


@dataclass(frozen=True)
class SerialPortChoice:
    """The port to open, its baud rate, and how it was chosen."""

    device: str
    baud_rate: int
    source: str  # "config" or "usb-id"


class SerialPortNotFound(RuntimeError):
    """No single port matched. ``candidates`` describes every port seen."""

    def __init__(self, message: str, candidates: list[str]) -> None:
        super().__init__(message)
        self.candidates = candidates


def describe_port(port: Any) -> str:
    """Return ``device vid:pid description`` for a ``ListPortInfo``-like object."""
    vid, pid = getattr(port, "vid", None), getattr(port, "pid", None)
    usb_id = f"{vid:04x}:{pid:04x}" if vid is not None and pid is not None else "no-usb-id"
    description = getattr(port, "description", None) or ""
    return f"{port.device} {usb_id} {description}".strip()


def _default_comports() -> list[Any]:
    from serial.tools import list_ports  # pyserial is in the "node" extra

    return list(list_ports.comports())


def port_is_present(
    device: str,
    comports: Callable[[], Iterable[Any]] | None = None,
    realpath: Callable[[str], str] = os.path.realpath,
) -> bool:
    """True when ``device`` names an attached serial port.

    A ``/dev/serial/by-id/...`` symlink is followed to its ``/dev/ttyUSBn`` target, so a
    configured by-id path counts as present only while that adapter is plugged in.
    """
    names = {device, realpath(device)}
    return any(p.device in names for p in (comports or _default_comports)())


def _configured_port(value: Any) -> str | None:
    """Return the configured port, or None when it means auto-select."""
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in AUTO_VALUES:
        return None
    if text in LEGACY_AUTO_PORTS:
        logger.warning(
            "anemometer.serial_port=%s depends on USB enumeration order; ignoring it and "
            "matching the anemometer by USB id. Set a /dev/serial/by-id/... path to pin it.",
            text,
        )
        return None
    return text


def _baud_rate(value: Any) -> int:
    if value in (None, ""):
        return DEFAULT_ANEMOMETER_BAUD
    return int(value)


def resolve_anemometer_port(
    anm_config: Mapping[str, Any] | None,
    comports: Callable[[], Iterable[Any]] | None = None,
) -> SerialPortChoice:
    """Choose the anemometer's serial port.

    1. ``anemometer.serial_port`` from config, used exactly, unless it is empty,
       ``"auto"`` or a legacy enumeration-ordered default.
    2. Otherwise the single attached port whose USB id is in
       :data:`ANEMOMETER_USB_IDS`.
    3. Otherwise raise :class:`SerialPortNotFound` naming every port seen.
    """
    anm_config = anm_config or {}
    baud = _baud_rate(anm_config.get("baud_rate"))

    configured = _configured_port(anm_config.get("serial_port"))
    if configured is not None:
        return SerialPortChoice(configured, baud, "config")

    ports = list((comports or _default_comports)())
    candidates = [describe_port(p) for p in ports]
    matches = [
        p
        for p in ports
        if (getattr(p, "vid", None), getattr(p, "pid", None)) in ANEMOMETER_USB_IDS
    ]
    wanted = ", ".join(f"{v:04x}:{p:04x}" for v, p in sorted(ANEMOMETER_USB_IDS))
    seen = "; ".join(candidates) if candidates else "none"

    if len(matches) == 1:
        return SerialPortChoice(matches[0].device, baud, "usb-id")
    if not matches:
        raise SerialPortNotFound(
            f"Anemometer not found: no serial port with USB id {wanted}. Ports seen: {seen}",
            candidates,
        )
    raise SerialPortNotFound(
        f"Anemometer is ambiguous: {len(matches)} ports have USB id {wanted}. "
        f"Set anemometer.serial_port to a /dev/serial/by-id/... path. Ports seen: {seen}",
        candidates,
    )
