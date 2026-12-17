"""Weekly check of the carriers with real numbers (see .github/workflows/live.yml).

Numbers come from the TRACK_NUMBERS environment variable. They are private, so
only the source name and the count of events are printed.
"""

import asyncio
import os
import sys

import aiohttp
import standalone  # noqa: F401  (must come before the next imports)

from custom_components.parcel_tracker.adapters import ADAPTERS  # noqa: E402
from custom_components.parcel_tracker.detector import clean_number, detect  # noqa: E402


async def main(numbers: list[str]) -> int:
    failed = 0
    async with aiohttp.ClientSession() as session:
        adapters = {cls.id: cls(session) for cls in ADAPTERS}
        for index, number in enumerate(numbers, 1):
            for key in detect(number).adapters:
                await asyncio.sleep(5)
                results, error = await adapters[key].fetch_many({number: None})
                failed += bool(error)
                print(f"номер {index}, {key}: "
                      f"{'ошибка источника' if error else len(results.get(number, []))}")
    return 1 if failed else 0


if __name__ == "__main__":
    listed = os.environ.get("TRACK_NUMBERS", "").replace(",", " ").split()
    if not listed:
        sys.exit(print("TRACK_NUMBERS не задан, проверять нечего"))
    sys.exit(asyncio.run(main([clean_number(n) for n in listed])))
