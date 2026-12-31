import importlib.util
import inspect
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
    # Make sibling modules importable for user plugin packages, even under python -I
    parent_str = str(path.parent)
    if parent_str not in sys.path:
        sys.path.insert(0, parent_str)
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


def _filter_init_kwargs(cls: type, kwargs: dict) -> dict:
    """Only pass kwargs that the env's __init__ accepts (unless it has **kwargs)."""
    try:
        sig = inspect.signature(cls.__init__)
    except (TypeError, ValueError):
        return kwargs
    params = sig.parameters.values()
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params):
        return kwargs
    allowed = {p.name for p in params}
    return {k: v for k, v in kwargs.items() if k in allowed}


def make_env(name: str, **kwargs) -> Environment:
    if name == "breakout":
        kwargs.pop("domain_shift", None)
        return BreakoutEnv(**kwargs)
    if name in ("ant", "mujoco_ant"):
        from .ant import AntEnv

        kwargs.pop("view_kind", None)
        return AntEnv(**_filter_init_kwargs(AntEnv, kwargs))
    if name == "dispatch":
        from .dispatch import DispatchEnv

        return DispatchEnv(**_filter_init_kwargs(DispatchEnv, kwargs))
    # Universal Gymnasium adapter: gym:CartPole-v1, gym:LunarLander-v3, ...
    if name.startswith("gym:"):
        from .gym_adapter import GymnasiumEnv

        env_id = name[4:]
        if not env_id:
            raise ValueError("gym: environment spec requires an env ID, e.g. gym:CartPole-v1")
        kwargs.pop("view_kind", None)
        return GymnasiumEnv(env_id=env_id, **_filter_init_kwargs(GymnasiumEnv, kwargs))
    # Custom environment plugin syntax: /abs/path/my_env.py:MyEnv
    if ":" in name:
        kwargs.pop("view_kind", None)
        cls = load_custom_env_class(name)
        return cls(**_filter_init_kwargs(cls, kwargs))
    raise ValueError(f"Unknown environment: {name}")


__all__ = ["Environment", "BreakoutEnv", "make_env", "load_custom_env_class"]
