import importlib.util
import sys
from pathlib import Path

from .base import Environment
from .breakout import BreakoutEnv


def load_custom_env_class(spec: str):
    """Load an Environment subclass from `path/to/file.py:ClassName`."""
    if ":" not in spec:
        raise ValueError(f"Custom environment spec must be 'file.py:ClassName' (got {spec!r})")
    file_part, cls_name = spec.rsplit(":", 1)
    path = Path(file_part).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Custom environment file not found: {path}")
    if not cls_name.isidentifier():
        raise ValueError(f"Invalid class name: {cls_name}")
    mod_name = f"hl_custom_env_{abs(hash(str(path)))}"
    mod_spec = importlib.util.spec_from_file_location(mod_name, path)
    if mod_spec is None or mod_spec.loader is None:
        raise ImportError(f"Cannot load module from {path}")
    module = importlib.util.module_from_spec(mod_spec)
    sys.modules[mod_name] = module
    mod_spec.loader.exec_module(module)
    cls = getattr(module, cls_name, None)
    if cls is None or not isinstance(cls, type) or not issubclass(cls, Environment):
        raise ValueError(f"{cls_name} in {path} must be a subclass of hlrun.envs.Environment")
    return cls


def make_env(name: str, **kwargs) -> Environment:
    if name == "breakout":
        return BreakoutEnv(**kwargs)
    if name in ("ant", "mujoco_ant"):
        from .ant import AntEnv

        kwargs.pop("view_kind", None)
        return AntEnv(**kwargs)
    if name == "dispatch":
        from .dispatch import DispatchEnv

        return DispatchEnv(**kwargs)
    # Custom environment plugin syntax: /abs/path/my_env.py:MyEnv
    if ":" in name:
        kwargs.pop("view_kind", None)
        return load_custom_env_class(name)(**kwargs)
    raise ValueError(f"Unknown environment: {name}")


__all__ = ["Environment", "BreakoutEnv", "make_env", "load_custom_env_class"]
