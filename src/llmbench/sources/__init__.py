"""Source adapters. Importing this package registers every adapter module in REGISTRY.

Global context:
    fetch.py iterates `REGISTRY` to run all sources. New adapters only need to live in this
    package and use `@register`; `pkgutil.iter_modules` discovers them automatically.
    Docs: https://docs.python.org/3/library/pkgutil.html#pkgutil.iter_modules
"""

from __future__ import annotations

import importlib
import pkgutil

from llmbench.sources.base import REGISTRY, SourceAdapter, register

for _mod in pkgutil.iter_modules(__path__):  # Import every sibling module once so @register runs.
    if _mod.name != "base":
        importlib.import_module(f"{__name__}.{_mod.name}")

__all__ = ["REGISTRY", "SourceAdapter", "register"]
