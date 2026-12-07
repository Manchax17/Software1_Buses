"""Límite local a cada proceso; el proxy debe entregar una IP de cliente confiable."""

from collections import OrderedDict
from collections.abc import Callable
from threading import Lock
from time import monotonic

WINDOW_SECONDS = 15 * 60
PER_ADDRESS = 3
PER_IP = 20
MAX_ADDRESSES = 4096
MAX_IPS = 2048


class RecoveryLimits:
    def __init__(
        self, *, clock: Callable[[], float] = monotonic,
        max_addresses: int = MAX_ADDRESSES, max_ips: int = MAX_IPS,
    ) -> None:
        self._clock = clock
        self._max_addresses = max_addresses
        self._max_ips = max_ips
        self._addresses: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self._ips: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self._lock = Lock()

    def admit(self, address: str, ip: str | None) -> bool:
        if not ip:
            return False
        with self._lock:
            now = self._clock()
            keys = ((self._addresses, address, PER_ADDRESS, self._max_addresses),
                    (self._ips, ip, PER_IP, self._max_ips))
            for entries, key, limit, capacity in keys:
                # Ventanas fijas desde el primer uso de cada clave. La inserción
                # mantiene el orden de expiración sin escanear el resto del mapa.
                while entries and next(iter(entries.values()))[0] <= now:
                    entries.popitem(last=False)
                entry = entries.get(key)
                if (entry is None and len(entries) >= capacity) or (entry is not None and entry[1] >= limit):
                    return False
            for entries, key, _, _ in keys:
                expires, count = entries.get(key, (now + WINDOW_SECONDS, 0))
                entries[key] = (expires, count + 1)
            return True


limits = RecoveryLimits()
