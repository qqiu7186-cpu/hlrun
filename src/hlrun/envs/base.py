from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class Environment(ABC):
    """Gym-style environment interface returning rich diagnostic transitions."""

    name: str

    @abstractmethod
    def reset(self, seed: int) -> dict[str, Any]: ...

    @abstractmethod
    def step(self, action: Any) -> dict[str, Any]: ...

    @abstractmethod
    def render(self) -> bytes: ...

    @abstractmethod
    def close(self) -> None: ...
