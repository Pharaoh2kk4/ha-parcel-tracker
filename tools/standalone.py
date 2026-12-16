"""Import the carrier logic without Home Assistant installed.

Registers the integration package as an empty module, so its __init__.py
(which needs Home Assistant) is not executed.
"""

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "custom_components.parcel_tracker"

if NAME not in sys.modules:
    sys.path.insert(0, str(ROOT))
    package = types.ModuleType(NAME)
    package.__path__ = [str(ROOT / "custom_components" / "parcel_tracker")]
    sys.modules[NAME] = package
