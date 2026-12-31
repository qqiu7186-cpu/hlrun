from .base import Environment
from .breakout import BreakoutEnv


def make_env(name: str, **kwargs) -> Environment:
    if name == "breakout":
        return BreakoutEnv(**kwargs)
    if name in ("ant", "mujoco_ant"):
        from .ant import AntEnv

        kwargs.pop("view_kind", None)
        return AntEnv(**kwargs)
    raise ValueError(f"Unknown environment: {name}")


__all__ = ["Environment", "BreakoutEnv", "make_env"]
