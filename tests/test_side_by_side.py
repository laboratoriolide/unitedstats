"""Downloads that do not depend on each other run together, but only a few."""

import asyncio

import httpx
import pytest

from unitedstats.census import acs
from unitedstats.core import cache, http, shared
from unitedstats.fema import client as fema
from unitedstats.nyfed import client as nyfed

TABLES = ("B01003", "B19013")
DISASTER = {
    "disasterNumber": 1,
    "declarationDate": "2026-01-01T",
    "disasterName": "FLOOD",
    "declarationType": "Major Disaster",
    "stateCode": "TX",
    "stateName": "Texas",
    "incidentType": "Flood",
}


def answer(url):
    if "newyorkfed" in url:
        day = {"effectiveDate": "2026-12-22", "percentRate": 4, "average30day": 4}
        return httpx.Response(200, json={"refRates": [day]})
    if "fema" in url:
        entity = url.partition("?")[0].rsplit("/", 1)[1]
        rows = {"metadata": {"count": 1}, entity: [DISASTER]}
        return httpx.Response(200, json=rows)
    if "Geos" in url:
        text = "SUMLEVEL|COMPONENT|GEO_ID|NAME\n010|00|0100000US|United States"
    elif "Shells" in url:
        heading = "Table ID|Indent|Unique ID|Label|Title|Universe"
        text = "\n".join([heading, *(f"{t}|0|{t}_001|Total|T|U" for t in TABLES)])
    else:
        table = url[-10:-4].upper()
        text = f"GEO_ID|{table}_E001|{table}_M001\n0100000US|5|1"
    return httpx.Response(200, text=text)


@pytest.mark.parametrize(
    "load, requests, most_rounds",
    [
        (lambda: nyfed.get_rates(["EFFR", "OBFR", "SOFR", "SOFR30"]), 4, 1),
        (fema.load, 2, 1),
        # Seven if every round is full, but the time that parsing takes varies.
        (
            lambda: acs.get_acs(
                [f"{t}_001" for t in TABLES],
                ["United States"],
                [2021, 2022, 2023, 2024, 2025],
                "1-year",
            ),
            20,
            10,
        ),
    ],
)
def test_requests_run_together(monkeypatch, load, requests, most_rounds):
    cache.clear()
    http._hosts.clear()
    waiting, sent, turns = [], [], []

    async def handle(request):
        sent.append(str(request.url))
        gate = asyncio.Event()
        waiting.append(gate)
        await gate.wait()
        return answer(str(request.url))

    client = httpx.AsyncClient
    monkeypatch.setattr(
        http.httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(handle), **kw),
    )

    async def run():
        task = asyncio.create_task(load())
        while not task.done():
            # Until every request that can start has started, or a parser is done.
            for _ in range(50):
                await asyncio.sleep(0)
            await asyncio.sleep(0.005)
            if waiting:
                turns.append(len(waiting))
                for gate in waiting:
                    gate.set()
                waiting.clear()
        return await task

    asyncio.run(run())
    cache.clear()
    assert len(sent) == requests
    assert max(turns) <= shared.PARALLEL and len(turns) <= most_rounds
