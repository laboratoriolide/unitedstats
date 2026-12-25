from fastmcp.tools import tool

from unitedstats.ers import farm, food, security
from unitedstats.ers.constants import Stage
from unitedstats.ers.schemas import (
    FarmResult,
    FarmSearchResult,
    FoodPricesResult,
    FoodSecurityResult,
    PastForecastsResult,
)

READ_ONLY = {"readOnlyHint": True}


@tool(annotations=READ_ONLY)
async def ers_get_food_prices(
    items: list[str] | None = None,
    stage: Stage = "consumer",
    start_year: int | None = None,
    end_year: int | None = None,
) -> FoodPricesResult:
    """Get how much food prices changed and USDA's forecast for this year and next.

    From the Food Price Outlook of the Economic Research Service (ERS). `stage`
    consumer covers what shoppers pay: all food, groceries (food at home), restaurants
    (food away from home) and 19 types such as eggs, beef and veal, or dairy products.
    Producer covers farm and wholesale prices, such as farm-level cattle. Without
    `items`, returns all of them. Give a start or end year for yearly changes since
    1974.
    Keywords: food inflation, grocery prices, price of eggs, meat, restaurant prices,
    food price forecast, outlook, will food get more expensive.
    """
    return await food.get_prices(items, stage, start_year, end_year)


@tool(annotations=READ_ONLY)
async def ers_get_food_price_forecasts(
    item: str, year: int, stage: Stage = "consumer"
) -> PastForecastsResult:
    """Get every monthly USDA forecast of a food's price change for one year.

    Shows how the forecast moved from month to month and, once the year is over, how
    it compares with what happened. Years from 2003. Item names are those of
    ers_get_food_prices.
    Keywords: past food price forecasts, forecast accuracy, was USDA right, revised.
    """
    return await food.get_past_forecasts(item, year, stage)


@tool(annotations=READ_ONLY)
async def ers_search_farm_series(query: str = "") -> FarmSearchResult:
    """Find the ID of a USDA farm finance series.

    Searches about 400 series: farm income, cash receipts by crop or animal, expenses
    such as feed, fertilizer or labor, government payments, assets, debt and ratios.
    An empty query lists the headlines.
    Keywords: agriculture, farmers, crops, livestock, farm subsidies.
    """
    return await farm.search(query)


@tool(annotations=READ_ONLY)
async def ers_get_farm_finances(
    series_ids: list[str],
    places: list[str] | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
    constant_dollars: bool = False,
) -> FarmResult:
    """Get farm income, sales, costs, subsidies, assets and debt, by year and state.

    From the Farm Income and Wealth Statistics of USDA's Economic Research Service.
    National figures start in 1910 and include forecasts; state figures have none.
    IDs come from ers_search_farm_series, such as FIANTFI--P (net farm income),
    CRAAC--VAP (cash receipts), GPAGPTLVAP (government payments) and FDAFD--EXP (farm
    debt). `places` takes states, "United States" or "all states", which ranks them.
    Defaults to the last five years.
    Keywords: agriculture, farm profits, farm revenue, farm aid, corn, soybean or
    cattle sales, fertilizer costs, top farming states.
    """
    return await farm.get_series(
        series_ids, places, start_year, end_year, constant_dollars
    )


@tool(annotations=READ_ONLY)
async def ers_get_food_security(
    places: list[str] | None = None,
    group: str | None = None,
    start_year: int | None = None,
    end_year: int | None = None,
) -> FoodSecurityResult:
    """Get the share of households that are food insecure, for the US or a state.

    From USDA's Economic Research Service, for 2001 to 2024, the last year published.
    `group` narrows the national figure, such as "with children", "Black", "children"
    or "outside metropolitan". States are averages of three years with margins of
    error, next to the nation's; "all states" ranks them.
    Keywords: hunger, hungry families, food insecurity, not enough food, very low food
    security, child hunger.
    """
    return await security.get_security(places, group, start_year, end_year)
