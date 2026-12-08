"""Confirmation and hysteresis state machine for alert episodes."""

from __future__ import annotations

from typing import Literal


class Episode:
    """Track raise/clear hysteresis for a single alert stream."""

    def __init__(self, confirm: int, clear: int) -> None:
        if confirm < 1:
            raise ValueError(f"confirm must be >= 1, got {confirm}")
        if clear < 1:
            raise ValueError(f"clear must be >= 1, got {clear}")
        self.confirm = confirm
        self.clear = clear
        self.active = False
        self._confirm_count = 0
        self._clear_count = 0

    def step(
        self,
        condition: bool,
        clear_condition: bool | None = None,
    ) -> Literal["raise", "clear"] | None:
        """Advance state by one sample and return transition action if any."""
        if not self.active:
            if condition:
                self._confirm_count += 1
                if self._confirm_count >= self.confirm:
                    self.active = True
                    self._confirm_count = 0
                    self._clear_count = 0
                    return "raise"
            else:
                self._confirm_count = 0
            return None

        should_clear = (not condition) if clear_condition is None else clear_condition
        if should_clear:
            self._clear_count += 1
            if self._clear_count >= self.clear:
                self.active = False
                self._confirm_count = 0
                self._clear_count = 0
                return "clear"
        else:
            self._clear_count = 0
        return None
