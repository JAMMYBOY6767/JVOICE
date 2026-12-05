"""Global hotkeys. Callbacks fire on the keyboard hook thread, so each one is
marshalled onto the asyncio loop: state only ever changes on the loop thread."""

import asyncio
from collections.abc import Callable

from jammyvoice.config.schema import HotkeyConfig
from jammyvoice.core.pttgate import PttGate

_SIDED = ("left ", "right ")  # "right ctrl": the library's scan codes include left Ctrl too, so match the name


def ptt_matcher(key: str, scan_codes: tuple[int, ...]) -> Callable[[str, int], bool]:
    """(event name, scan code) -> is this the talk key?"""
    key = key.strip().lower()
    if key.startswith(_SIDED):
        return lambda name, scan: (name or "").lower() == key
    codes = set(scan_codes)
    return lambda name, scan: (name or "").lower() == key or scan in codes


class Hotkeys:
    def __init__(self, cfg: HotkeyConfig, loop: asyncio.AbstractEventLoop,
                 on_ptt_down: Callable[[], None], on_ptt_up: Callable[[], None], on_kill: Callable[[], None],
                 on_toggle: Callable[[], None] | None = None, on_type: Callable[[], None] | None = None,
                 on_ptt_cancel: Callable[[], None] | None = None):
        self.cfg, self._loop = cfg, loop
        self._down, self._up, self._kill = on_ptt_down, on_ptt_up, on_kill
        self._cancel = on_ptt_cancel or on_ptt_up
        self._toggle = on_toggle  # thread-safe already (a Qt signal): called straight from the hook thread
        self._type = on_type  # likewise

    def start(self) -> None:
        import keyboard

        post = self._loop.call_soon_threadsafe
        gate = PttGate(lambda: post(self._down), lambda: post(self._up), lambda: post(self._cancel))
        is_ptt = ptt_matcher(self.cfg.push_to_talk, keyboard.key_to_scan_codes(self.cfg.push_to_talk))

        def on_key(e) -> None:  # hook thread: every key, nothing blocked or swallowed
            if is_ptt(e.name, e.scan_code):
                (gate.key_down if e.event_type == keyboard.KEY_DOWN else gate.key_up)()
            elif e.event_type == keyboard.KEY_DOWN:
                gate.other_key()

        keyboard.hook(on_key)
        keyboard.add_hotkey(self.cfg.kill, lambda: post(self._kill))
        if self._toggle is not None:
            keyboard.add_hotkey(self.cfg.toggle_overlay, self._toggle)
        if self._type is not None:
            keyboard.add_hotkey(self.cfg.type_request, self._type)

    def stop(self) -> None:
        import keyboard

        keyboard.unhook_all()
