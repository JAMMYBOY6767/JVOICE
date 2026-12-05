"""Global hotkeys. Callbacks fire on the keyboard hook thread, so each one is
marshalled onto the asyncio loop: state only ever changes on the loop thread."""

import asyncio
from collections.abc import Callable

from jammyvoice.config.schema import HotkeyConfig


class Hotkeys:
    def __init__(self, cfg: HotkeyConfig, loop: asyncio.AbstractEventLoop,
                 on_ptt_down: Callable[[], None], on_ptt_up: Callable[[], None], on_kill: Callable[[], None]):
        self.cfg, self._loop = cfg, loop
        self._down, self._up, self._kill = on_ptt_down, on_ptt_up, on_kill

    def start(self) -> None:
        import keyboard

        post = self._loop.call_soon_threadsafe
        keyboard.on_press_key(self.cfg.push_to_talk, lambda e: post(self._down))
        keyboard.on_release_key(self.cfg.push_to_talk, lambda e: post(self._up))
        keyboard.add_hotkey(self.cfg.kill, lambda: post(self._kill))

    def stop(self) -> None:
        import keyboard

        keyboard.unhook_all()
