"""Try real tracking numbers without Home Assistant.

    .venv\\Scripts\\python tools\\check.py NUMBER [NUMBER ...]
"""

import asyncio
import sys

import aiohttp
import standalone  # noqa: F401  (must come before the next imports)

from custom_components.parcel_tracker.adapters import ADAPTERS  # noqa: E402
from custom_components.parcel_tracker.detector import clean_number, detect  # noqa: E402


async def main(numbers: list[str]) -> None:
    # ThreadedResolver: the default aiodns resolver often fails on Windows.
    connector = aiohttp.TCPConnector(resolver=aiohttp.ThreadedResolver())
    async with aiohttp.ClientSession(connector=connector) as session:
        adapters = {cls.id: cls(session) for cls in ADAPTERS}
        for index, number in enumerate(map(clean_number, numbers)):
            if index:
                await asyncio.sleep(3)  # carriers answer bursts with a captcha
            found = detect(number)
            print(f"\n{number}: {found.carrier} -> {', '.join(found.adapters)}")
            for key in found.adapters:
                results, error = await adapters[key].fetch_many({number: None})
                events = results.get(number, [])
                print(f"  {key}: {error or f'событий: {len(events)}'}")
                for e in sorted(events, key=lambda e: e.time):
                    status = e.status.value if e.status else "?"
                    print(f"    {e.time:%d.%m %H:%M} [{status}] {e.location} {e.text}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
