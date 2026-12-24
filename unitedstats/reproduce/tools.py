from collections.abc import Callable
from typing import Any, Literal

from fastmcp.tools import tool
from pydantic import ValidationError

from unitedstats.bls import scripts as bls
from unitedstats.cdc import scripts as cdc
from unitedstats.core.errors import InvalidInput
from unitedstats.reproduce.schemas import Language, ReproductionCode

# Data tool -> function that takes the tool's own arguments and writes its scripts.
BUILDERS: dict[str, Callable[..., ReproductionCode]] = {
    "bls_get_series": bls.series_scripts,
    "bls_get_latest": bls.latest_scripts,
    "cdc_get_birth_rates": cdc.birth_rate_scripts,
    "cdc_get_death_rates": cdc.death_rate_scripts,
    "cdc_get_infant_maternal_mortality": cdc.infant_maternal_scripts,
    "cdc_get_birth_death_counts": cdc.count_scripts,
    "cdc_get_deaths": cdc.deaths_scripts,
    "cdc_get_state_death_rates": cdc.state_rate_scripts,
    "cdc_get_leading_causes": cdc.leading_scripts,
}


@tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def reproduce_code(
    tool_name: str,
    arguments: dict[str, Any],
    language: Language | Literal["all"] = "all",
) -> ReproductionCode:
    """Get a Python or R script that fetches the same data from the agency.

    Use it to move a result into an analysis script, replicate a figure or check it
    without this server. Pass the name of the data tool and the arguments you called
    it with. The scripts need no API key.
    """
    builder = BUILDERS.get(tool_name)
    if builder is None:
        raise InvalidInput(
            f"No script for {tool_name!r}. Tools with scripts: {', '.join(BUILDERS)}."
        )
    try:
        result = builder(**arguments)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in e['loc'])}: {e['msg']}"
            for e in exc.errors()
        )
        raise InvalidInput(f"Wrong arguments for {tool_name}: {problems}") from exc
    if language == "all":
        return result
    return result.model_copy(
        update={"scripts": [s for s in result.scripts if s.language == language]}
    )
