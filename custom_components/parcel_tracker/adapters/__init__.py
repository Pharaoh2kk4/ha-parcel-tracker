"""Adapter registry. To add a cargo company: new file + one line here.

Then add its number pattern to detector.py.
"""

from .base import Adapter, AdapterError
from .cainiao import CainiaoAdapter
from .fadcargo import FadCargoAdapter
from .fargo import FargoAdapter
from .mandarin import MandarinAdapter
from .mkexpress import MkExpressAdapter
from .myeds import MyEdsAdapter
from .uzpost import UzPostAdapter

ADAPTERS: tuple[type[Adapter], ...] = (
    CainiaoAdapter, UzPostAdapter, MkExpressAdapter, MyEdsAdapter,
    FadCargoAdapter, FargoAdapter, MandarinAdapter,
)

__all__ = ["ADAPTERS", "Adapter", "AdapterError"]
