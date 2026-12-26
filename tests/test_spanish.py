"""plan_query on questions in Spanish."""

import re
import time

import pytest

from benchmark.questions import QUESTIONS
from unitedstats.bls.search import named_occupations
from unitedstats.census.constants import STATE_FIPS
from unitedstats.census.questions import PARTNERS, counties
from unitedstats.planner import spanish
from unitedstats.planner.spanish import to_english
from unitedstats.planner.tools import plan_query
from unitedstats.planner.topics import NOT_COVERED, TOPICS

# The start of the label of the topic that must come first -> a question. One is enough.
FIRST_TOPIC = {
    "Health of adults": "¿Qué estado tiene más obesidad?",
    "Dates of the next releases": "¿Cuándo sale el próximo dato de inflación?",
    "Consumer prices": "¿Cuánto subieron los precios al consumidor?",
    "Retail sales": "¿Cuánto crecieron las ventas el mes pasado?",
    "Home building": "¿Cuántas viviendas iniciadas hubo en noviembre?",
    "Construction spending": "¿De cuánto es el gasto en construcción?",
    "Homeownership": "¿Qué porcentaje de familias tiene casa propia?",
    "Producer prices": "¿Cómo van los precios al productor?",
    "Poverty": "¿Cuál es la tasa de pobreza?",
    "Health insurance": "¿Cuánta gente no tiene seguro de salud?",
    "Industrial production": "¿Está creciendo la producción industrial?",
    "Consumer credit": "¿Cuánta deuda de tarjetas de crédito hay?",
    "Unemployment": "¿Cuál es la tasa de desempleo en Texas?",
    "Rents over time": "¿Cuánto subió el alquiler?",
    "Payroll jobs": "¿Cuántos empleos se crearon en septiembre?",
    "Past estimates of GDP growth": "¿Cómo se revisó el PIB?",
    "Wages": "¿Cuánto ganan los camioneros?",
    "Job openings": "¿Cuántas vacantes hay?",
    "Federal funds": "¿Cuál es la tasa de interés de la Fed?",
    "Productivity": "¿Cuánto creció la productividad laboral?",
    "Trade in goods": "¿Cuál fue la balanza comercial con Ecuador en 2025?",
    "Household income": "¿Cuál fue el ingreso mediano de los hogares en 2025?",
    "Population": "¿Cuál es la población de Estados Unidos?",
    "Moves between states": "¿Quiénes se van de California?",
    "National debt": "¿De cuánto es la deuda pública de EE. UU.?",
    "Federal budget": "¿Cuál fue el déficit fiscal el año pasado?",
    "Income and tax on tax returns": "¿Cuántos millonarios viven en Nueva York?",
    "Federal contracts": "¿Cuánta ayuda exterior recibió Ecuador en 2024?",
    "Treasury yields": "¿Cuál es el rendimiento del bono del Tesoro a 10 años?",
    "Interest on the national debt": "¿Cuánto paga el gobierno en intereses de la deuda?",
    "House prices": "¿Cuánto subieron los precios de la vivienda en Texas?",
    "Births": "¿Cuál es la tasa de fecundidad?",
    "Deaths": "¿Cuántas personas murieron por sobredosis en 2025?",
    "Infant and maternal": "¿Cuál es la mortalidad infantil?",
    "Life expectancy": "¿Cuál es la esperanza de vida?",
    "Green cards": "¿Cuántos ecuatorianos recibieron la tarjeta verde?",
    "Border encounters": "¿Cuántos encuentros hubo en la frontera sur en 2026?",
    "Refugees and asylum": "¿Cuántas personas recibieron asilo en 2024?",
    "Deportations": "¿Cuántos ecuatorianos fueron deportados en 2023?",
    "Disasters": "¿Cuánto pagó FEMA en Florida por huracanes en 2022?",
    "Bank failures": "¿Cuántos bancos quebraron en 2009?",
    "Banks: number": "¿Cuáles son los bancos más grandes?",
    "Bank deposits": "¿Quién tiene más depósitos bancarios en Texas?",
    "Credit unions": "¿Cuántas cooperativas de crédito hay?",
    "Temperature": "¿Cuál fue el año más caluroso?",
    "Drought": "¿Dónde hay sequía?",
    "Food prices": "¿Cuánto subieron los precios de los alimentos?",
    "Farm income": "¿Cuál fue el ingreso agrícola en Iowa?",
    "Food insecurity": "¿Cuántos hogares sufren inseguridad alimentaria?",
    "SNAP": "¿Cuánta gente recibe cupones de alimentos?",
    "Deaths in traffic crashes": "¿Cuántas muertes por accidentes de tránsito hubo?",
    "Travel": "¿Cuántos pasajeros aéreos hubo en agosto?",
    "Gasoline": "¿A cuánto está el precio de la gasolina?",
    "Home loans": "¿Cuántas solicitudes de hipoteca se rechazaron en Florida?",
    "Air quality": "¿Cómo está la calidad del aire en Ohio?",
    "School test scores": "¿Subieron los puntajes de los exámenes?",
    "Medicare enrollment": "¿Cuántos beneficiarios de Medicare hay en Texas?",
    "Medicaid and CHIP": "¿Cuántos niños están inscritos en Medicaid?",
    "Crime, from a survey": "¿Cuántos robos de autos hubo en 2025?",
    "Amounts per person": "¿Cuánta deuda pública hay por habitante?",
    "Real values": "¿Los sueldos reales son más altos que en 2019?",
    "Sums and shares": "¿Cuánta gente pobre suman Texas y Ohio?",
    "Revisions": "¿Cómo se publicó originalmente la cifra?",
    "Definitions": "¿Cuál es la definición de alquiler bruto?",
    "Education, rent and age": "¿Cuántas personas tienen título universitario en Texas?",
}
GAPS = {
    "Weekly claims": "¿Cuántas personas solicitaron el seguro de desempleo?",
    "Recessions": "¿Está la economía en recesión?",
    "Home sales": "¿Cuántas ventas de casas hubo el mes pasado?",
    "Unauthorized immigrant": "¿Cuántos inmigrantes indocumentados hay?",
    "Minimum wage": "¿Cuál es el salario mínimo?",
    "GDP": "¿Cuánto creció el PIB?",
    "Personal income": "¿Cuál es el ingreso personal en Iowa?",
    "Trade in services": "¿Cuánto suman las exportaciones de servicios?",
    "Tariff rates": "¿Qué arancel paga el acero?",
    "Mortgage rates": "¿Cuánto subió la tasa hipotecaria?",
    "Corporate bond yields": "¿Cuánto rinden los bonos corporativos?",
    "Weather forecasts": "¿Cuál es el pronóstico de nieve?",
    "Harvests": "¿De qué tamaño fue la cosecha de maíz?",
    "Greenhouse gas": "¿Cuántos gases de efecto invernadero emite el país?",
    "Schools": "¿Cuál es la tasa de graduación?",
    "Crime by state": "¿Cuántos crímenes hubo en Chicago?",
    "Health of children": "¿Cuántos niños tienen obesidad?",
}


@pytest.mark.parametrize("label, question", FIRST_TOPIC.items())
def test_best_topic(label, question):
    assert plan_query(question).topics[0].label.startswith(label)


@pytest.mark.parametrize("label, question", GAPS.items())
def test_what_the_server_lacks(label, question):
    gaps = [gap.label for gap in plan_query(question).not_covered]
    assert any(gap.startswith(label) for gap in gaps)


def test_every_topic_has_a_question_in_spanish():
    """A new topic needs its words in planner/spanish.py and a question above."""
    asked = [(t.label, FIRST_TOPIC) for t in TOPICS]
    asked += [(gap.label, GAPS) for gap in NOT_COVERED]
    assert [name for name, known in asked if not name.startswith(tuple(known))] == []


def steps(question):
    topics = plan_query(question).topics
    return [(s.tool, s.arguments) for topic in topics for s in topic.steps]


# Each plan must hold the same calls as that of the question in English.
@pytest.mark.parametrize(
    "asked, english",
    [
        (
            "¿Cuánto exportó Estados Unidos a México y Corea del Sur de 2018 a 2020?",
            "US exports to Mexico and South Korea from 2018 to 2020",
        ),
        (
            "¿Cuántos bancos quebraron en Georgia del año 2008 al 2010?",
            "How many banks failed in Georgia from 2008 to 2010?",
        ),
        (
            "¿Cuál es la tasa de desempleo en Carolina del Norte?",
            "What is the unemployment rate in North Carolina?",
        ),
        (
            "¿Qué estado tiene la mayor tasa de desempleo?",
            "Which state has the highest unemployment rate?",
        ),
        (
            "¿Cuánto gana una enfermera registrada en California?",
            "What does a registered nurse earn in California?",
        ),
        (
            "¿Cuántas vacantes hay en la construcción?",
            "How many job openings are there in construction?",
        ),
        (
            "¿Cuántos contratos federales otorgó la NASA en Georgia?",
            "How many federal contracts did NASA award in Georgia?",
        ),
        (
            "¿Qué estados reciben más subvenciones del Departamento de Educación?",
            "Which states get the most grants from the Department of Education?",
        ),
        (
            "¿Cuántas personas cruzaron la frontera con México?",
            "How many people crossed the southwest border?",
        ),
        (
            "¿Cuántas millas manejaron los estadounidenses en 2024?",
            "How many miles did Americans drive in 2024?",
        ),
        (
            "¿Cuántos vuelos se retrasaron en 2025?",
            "How many flights were delayed in 2025?",
        ),
        (
            "¿Qué estados recibieron más ayuda por desastres?",
            "Which states got the most disaster aid?",
        ),
    ],
)
def test_same_calls_as_in_english(asked, english):
    assert steps(asked) == steps(english)


@pytest.mark.parametrize(
    "question, arguments",
    [
        (
            "¿Cuál es la población del condado de Los Ángeles, California?",
            {"geographies": ["Los Angeles County, California"]},
        ),
        (
            "¿Cómo cambió la población del condado de Harris en Texas de 2020 a 2025?",
            {"geographies": ["Harris County, Texas"], "years": [2020, 2025]},
        ),
        (
            "¿Cuál es la población del condado de Doña Ana, Nuevo México?",
            {"geographies": ["Doña Ana County, New Mexico"]},
        ),
        (
            "¿Qué condados de Texas ganaron más población en 2025?",
            {
                "geographies": ["all counties in Texas"],
                "rank_by": "change",
                "years": [2025],
            },
        ),
        (
            "¿Qué estados perdieron más población?",
            {"geographies": ["all states"], "rank_by": "change", "lowest": True},
        ),
    ],
)
def test_places_of_a_population_question(question, arguments):
    assert dict(steps(question))["census_get_population"] == arguments


@pytest.mark.parametrize(
    "question, words",
    [
        ("exportaciones desde 2018", "since 2018"),
        ("exportaciones desde el año 2018", "since 2018"),
        ("exportaciones a partir de 2018", "since 2018"),
        ("exportaciones después de 2018", "after 2018"),
        ("exportaciones entre 2018 y 2020", "between 2018 and 2020"),
        ("exportaciones del 2018 al 2020", "from 2018 to 2020"),
        ("desempleo en Washington D.C.", "in Washington, DC"),
        ("desempleo en la ciudad de Nueva York", "New York City"),
        ("SOFR de la Fed de Nueva York, ¿cuál es?", "New York Fed"),
        ("¿Cuál es el desempleo en LA y DE?", "in LA and DE"),
    ],
)
def test_dates_and_names_keep_their_meaning(question, words):
    assert words in to_english(question)


def test_a_place_written_as_in_english_stays():
    """'Rico' is not rich, and 'China' is not only Chinese."""
    places = [*PARTNERS, *STATE_FIPS]
    asked = {name: to_english(f"¿Cuál es el comercio con {name}?") for name in places}
    assert [name for name, read in asked.items() if name not in read] == []


def test_translated_words_are_ones_the_planner_knows():
    table = spanish.WORDS.split("# Occupations")[1].split("\n#")[0]
    jobs = [line.split(" | ")[1] for line in table.strip().splitlines()]
    assert [job for job in jobs if not named_occupations(job)] == []


@pytest.mark.parametrize(
    "question",
    [
        *(question.text for question in QUESTIONS),
        "El Paso unemployment",
        "Casa Grande population",
        "Costa Rica trade",
        "What is the mayor pay in Los Angeles?",
        "How much did FEMA pay in Puerto Rico?",
        "Who won the game?",
    ],
)
def test_english_is_left_alone(question):
    assert to_english(question) == question
    assert plan_query(question).read_as is None


def test_the_reading_is_shown():
    plan = plan_query("¿Cuál es la tasa de desempleo en Texas?")
    assert plan.question == "¿Cuál es la tasa de desempleo en Texas?"
    assert plan.read_as == "what is the unemployment rate in Texas?"
    assert "read_as" in " ".join(plan.guidance)


def test_unknown_topic_in_spanish_matches_nothing():
    plan = plan_query("¿Quién ganó el partido?")
    assert not plan.topics and not plan.not_covered


def test_no_entry_hides_another():
    """Two entries can fit the same words, and only the first is used."""
    lines = f"{spanish.WORDS}{spanish.PLACES}".splitlines()
    entries = [line.split(" | ") for line in lines if " | " in line]
    plain = [
        (re.sub(r"\(\?:(\w+)\)", r"\1", words).replace("@", end), english)
        for words, english in entries
        for end in "oa"
        if re.fullmatch(r"(?:[a-z @]|\(\?:\w+\))+", words)
    ]
    assert len(plain) > 500
    assert [(w, e) for w, e in plain if to_english(f"¿{w}") != e] == []


def test_no_entry_is_written_twice_or_with_accents():
    patterns = [entry.pattern for entry in spanish._ENTRIES]
    assert len(patterns) == len(set(patterns))
    assert [p for p in patterns if not p.isascii() or re.search("[A-Z]", p)] == []


def test_a_long_question_does_not_stall_the_server():
    start = time.monotonic()
    to_english("¿ingresos por de la " * 100)
    assert time.monotonic() - start < 2


def test_counties_that_share_a_state():
    read = to_english("¿Qué pobreza hay en los condados de Harris y Dallas, Texas?")
    assert counties(read) == ["Harris County, Texas", "Dallas County, Texas"]
