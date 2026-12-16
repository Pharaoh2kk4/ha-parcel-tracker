"""Adapter registry. To add a cargo company: new file + one line here.

Then add its number pattern to detector.py.
"""

from .base import Adapter, AdapterError
from .cainiao import CainiaoAdapter
from .uzpost import UzPostAdapter

ADAPTERS: tuple[type[Adapter], ...] = (CainiaoAdapter, UzPostAdapter)

__all__ = ["ADAPTERS", "Adapter", "AdapterError"]
