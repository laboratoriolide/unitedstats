"""How search_tools reads a question. Which tool it finds is in test_server.py."""

import pytest

from tests.test_server import ask
from unitedstats.core.search import SPANISH, Index, _plain, query_words, words
from unitedstats.server import names


@pytest.mark.parametrize(
    "question, expected",
    [
        ("How much are the wages in counties?", ["wage", "county"]),
        ("tasa de desempleo", ["rate", "unemployment"]),
        ("¿Cuál es la POBLACIÓN de los condados?", ["population", "county"]),
        ("exportaciones e importaciones", ["export", "import"]),
        ("actividad económica", ["actividad", "economic"]),
        ("grocery prices", ["food", "price"]),
        ("status of this basis", ["status", "basis"]),
    ],
)
def test_words_of_a_question(question, expected):
    assert query_words(question) == expected


def test_spanish_entries_are_written_as_the_search_reads_them():
    """An entry with an accent or a plural would never match."""
    assert [w for w in SPANISH if words(w) != [w]] == []
    assert _plain("trabajadores") in SPANISH


def test_a_rare_word_counts_more_than_a_common_one():
    index = Index(["rate one", "rate two", "rate gold"])
    assert index.best("gold rate", 3)[0] == 2
    assert index.best("zebra", 3) == []
    assert Index([]).best("rate", 3) == []


# plan_query is always listed, so the search leaves it out.
@pytest.mark.parametrize("name", [n for n in names if n != "plan_query"])
def test_a_tool_name_finds_that_tool_first(name):
    text = ask("search_tools", query=f"what does {name} do").content[0].text
    assert text.lstrip().startswith(f"### {name}")


@pytest.mark.parametrize(
    "query, expected",
    [
        ("tasa de desempleo", "bls_get_latest"),
        ("comercio con Ecuador", "census_get_trade"),
        ("población de los condados", "census_get_population"),
        ("precios de vivienda", "fhfa_get_house_prices"),
        ("tasa de interés de la Reserva Federal", "nyfed_get_rates"),
        ("deuda pública", "treasury_get_debt"),
        ("déficit fiscal", "treasury_get_budget"),
        ("producción industrial", "frb_get_series"),
        ("ventas minoristas", "census_get_indicators"),
        ("permisos de construcción", "census_get_indicators"),
        ("pronóstico de precios de alimentos", "ers_get_food_prices"),
        ("ingresos agrícolas por estado", "ers_get_farm_finances"),
        ("hogares con hambre", "ers_get_food_security"),
        ("lluvia por condado", "noaa_get_climate"),
        ("temperatura en Texas", "noaa_get_climate"),
        ("pasar los datos a Excel", "export_excel"),
    ],
)
def test_search_in_spanish(query, expected):
    assert f"### {expected}" in ask("search_tools", query=query).content[0].text
