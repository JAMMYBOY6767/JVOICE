"""Reduced motion: follow Windows' "Show animations in Windows" unless config overrides."""

import ctypes
import sys

SPI_GETCLIENTAREAANIMATION = 0x1042


def windows_animations_on() -> bool:
    if sys.platform != "win32":
        return True
    on = ctypes.c_int(1)
    ok = ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(on), 0)
    return bool(on.value) if ok else True


def reduced_motion_enabled(override: bool | None = None) -> bool:
    return override if override is not None else not windows_animations_on()
