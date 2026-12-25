"""search_tools with a better ear: plurals, accents and Spanish.

FastMCP's own search matches exact word forms, so "wages" misses "wage", and it counts
words such as "the" and "how" like any other.
"""

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Sequence

from fastmcp.server.transforms.search import BM25SearchTransform
from fastmcp.tools import Tool

# The usual BM25 constants: how much repeated words count, and how much length does.
REPEAT, LENGTH = 1.5, 0.75
MAX_QUERY_CHARS = 500
# A word of the tool's name says more about it than one in its description.
NAME_WEIGHT = 3

STOP_WORDS = frozenset(
    [
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "been",
        "by",
        "can",
        "did",
        "do",
        "does",
        "for",
        "from",
        "get",
        "give",
        "had",
        "has",
        "have",
        "how",
        "in",
        "is",
        "it",
        "its",
        "me",
        "much",
        "many",
        "my",
        "of",
        "on",
        "or",
        "our",
        "please",
        "show",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "they",
        "this",
        "to",
        "us",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "al",
        "como",
        "con",
        "cual",
        "cuales",
        "cuanta",
        "cuantas",
        "cuanto",
        "cuantos",
        "de",
        "del",
        "donde",
        "el",
        "en",
        "es",
        "esta",
        "estan",
        "este",
        "hay",
        "la",
        "las",
        "lo",
        "los",
        "para",
        "por",
        "que",
        "quien",
        "se",
        "segun",
        "sin",
        "son",
        "su",
        "sus",
        "un",
        "una",
        "uno",
        "unos",
        "y",
        "estados",
        "unidos",
        "eeuu",
    ]
)

# Everyday words whose official name differs.
EVERYDAY = {
    "contractor": "contract recipient",
    "grocery": "food price",
    "jobless": "unemployment",
    "paycheck": "earnings wage",
}

# Spanish words, as `_plain` writes them (no accents, no final s, so 'intere'), and the
# English ones the tools use. A word that is the same in both languages needs no entry.
SPANISH = {
    "agricola": "farm agriculture",
    "agricultor": "farmer",
    "agricultura": "agriculture",
    "alimento": "food",
    "alquiler": "rent",
    "arancel": "tariff customs",
    "asilo": "asylum",
    "automovil": "vehicle",
    "ayuda": "aid",
    "bancario": "bank",
    "banco": "bank",
    "beneficio": "profit benefit",
    "bruto": "gross",
    "bono": "bond",
    "calor": "heat",
    "caluroso": "hottest",
    "carne": "meat beef",
    "casa": "house",
    "causa": "cause",
    "ciudadania": "citizenship",
    "ciudadano": "citizen",
    "clima": "climate weather",
    "climatico": "climate",
    "codigo": "code",
    "comercial": "trade",
    "comercio": "trade",
    "comida": "food",
    "comparar": "compare",
    "condado": "county",
    "construccion": "construction",
    "consumidor": "consumer",
    "consumo": "consumption spending",
    "contrato": "contract",
    "crecimiento": "growth",
    "credito": "credit",
    "cultivo": "crop",
    "defuncion": "death",
    "demografico": "population",
    "deposito": "deposit",
    "desastre": "disaster",
    "desempleado": "unemployed",
    "desempleo": "unemployment",
    "despido": "layoff",
    "deuda": "debt",
    "economico": "economic",
    "edad": "age",
    "empleo": "jobs employment",
    "encuesta": "survey",
    "error": "error",
    "estado": "state",
    "estadounidense": "american",
    "estatal": "state",
    "estudiantil": "student",
    "exportacion": "export",
    "familia": "family household",
    "fecundidad": "fertility",
    "federal": "federal",
    "fertilizante": "fertilizer",
    "fiscal": "fiscal budget",
    "frio": "cold",
    "frontera": "border",
    "fronterizo": "border",
    "ganadero": "livestock",
    "ganado": "livestock cattle",
    "gasto": "spending outlays",
    "grafico": "chart",
    "granja": "farm",
    "hambre": "hunger",
    "hipoteca": "mortgage",
    "hispano": "hispanic",
    "hogar": "household",
    "homicidio": "homicide",
    "huevo": "egg",
    "huracan": "hurricane",
    "importacion": "import",
    "impuesto": "tax",
    "incendio": "fire",
    "industria": "industry",
    "infantil": "infant child",
    "inflacion": "inflation",
    "ingreso": "income receipts",
    "inmigracion": "immigration",
    "inmigrante": "immigrant",
    "inseguridad": "insecurity",
    "intere": "interest",
    "inundacion": "flood",
    "inversion": "investment",
    "laboral": "labor jobs",
    "lluvia": "rain rainfall",
    "margen": "margin",
    "materno": "maternal",
    "mediano": "median",
    "mensual": "monthly",
    "mercancia": "goods",
    "migracion": "migration",
    "migrante": "migrant",
    "minorista": "retail",
    "mortalidad": "mortality death",
    "muerte": "death",
    "nacimiento": "birth",
    "nacional": "national",
    "natalidad": "birth",
    "naturalizacion": "naturalization",
    "nomina": "payroll",
    "ocupacion": "occupation",
    "pago": "payment",
    "pais": "country",
    "permiso": "permit",
    "personal": "personal",
    "pib": "gdp",
    "poblacion": "population",
    "pobreza": "poverty",
    "precio": "price",
    "precipitacion": "precipitation",
    "prestamo": "loan",
    "presupuesto": "budget",
    "produccion": "production",
    "producto": "product",
    "profesion": "occupation",
    "pronostico": "forecast",
    "propietario": "homeowner",
    "publicado": "published",
    "publico": "public",
    "quiebra": "failure",
    "recaudacion": "revenue",
    "reproducir": "replicate",
    "rendimiento": "yield",
    "reserva": "fed reserve",
    "residencia": "residence green card",
    "residente": "resident",
    "revisado": "revised",
    "revision": "revision revised",
    "riqueza": "wealth",
    "salario": "wage",
    "salud": "health",
    "sequia": "drought",
    "serie": "series",
    "significativo": "significant",
    "sobredosis": "overdose",
    "subvencion": "grant",
    "sueldo": "wage salary",
    "suicidio": "suicide",
    "superavit": "surplus",
    "supermercado": "food price",
    "tarjeta": "card",
    "tasa": "rate",
    "temperatura": "temperature",
    "tesoro": "treasury",
    "trabajador": "worker",
    "trabajo": "job",
    "trimestral": "quarterly",
    "vacante": "vacancy opening",
    "vehiculo": "vehicle",
    "venta": "sales",
    "verificar": "verify check",
    "vivienda": "house housing home",
}


def _plain(word: str) -> str:
    """'Wages' -> 'wage', 'counties' -> 'county', 'población' -> 'poblacion'."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 5 and word.endswith("ches"):
        return word[:-2]
    # 'importaciones', 'trabajadores', 'huracanes': the Spanish plural of a consonant.
    if len(word) > 6 and word.endswith(("iones", "ores", "anes", "ades", "ales")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def words(text: str) -> list[str]:
    marked = unicodedata.normalize("NFKD", text.casefold())
    text = "".join(c for c in marked if not unicodedata.combining(c))
    found = re.findall(r"[^\W_]{2,}", text)
    return [_plain(word) for word in found if word not in STOP_WORDS]


def query_words(text: str) -> list[str]:
    """The words of a question, as the tools would put them."""
    known = SPANISH | EVERYDAY
    result: list[str] = []
    for word in words(text[:MAX_QUERY_CHARS]):
        # 'economica' and 'economico' share an entry.
        key = word if word in known else re.sub("a$", "o", word)
        result += words(known[key]) if key in known else [word]
    return list(dict.fromkeys(result))


class Index:
    """Ranks texts by the words they share with a question (Okapi BM25)."""

    def __init__(self, texts: Sequence[str]) -> None:
        self.counts = [Counter(words(text)) for text in texts]
        lengths = [count.total() for count in self.counts]
        average = sum(lengths) / max(1, len(lengths)) or 1
        self.norms = [REPEAT * (1 - LENGTH + LENGTH * n / average) for n in lengths]
        self.holding = Counter(word for count in self.counts for word in count)

    def scores(self, question: str) -> list[float]:
        scores = [0.0] * len(self.counts)
        for word in query_words(question):
            holding = self.holding[word]
            rarity = math.log(1 + (len(scores) - holding + 0.5) / (holding + 0.5))
            for i, count in enumerate(self.counts):
                scores[i] += (
                    rarity * count[word] * (REPEAT + 1) / (count[word] + self.norms[i])
                )
        return scores

    def best(self, question: str, limit: int) -> list[int]:
        scores = self.scores(question)
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        return [i for i in order[:limit] if scores[i] > 0]


def searchable(tool: Tool) -> str:
    properties = (tool.parameters or {}).get("properties", {})
    return " ".join(
        [
            *[tool.name] * NAME_WEIGHT,
            tool.description or "",
            *properties,
            *(p.get("description", "") for p in properties.values()),
        ]
    )


class Closest:
    """The tools whose descriptions share the most words with a question.

    The server fills `tools` with those that give data.
    """

    def __init__(self) -> None:
        self.tools: list[Tool] = []
        self._ranking: Index | None = None

    def to(self, question: str, limit: int = 5) -> list[Tool]:
        if self._ranking is None or len(self._ranking.counts) != len(self.tools):
            self._ranking = Index([searchable(tool) for tool in self.tools])
        return [self.tools[i] for i in self._ranking.best(question, limit)]


closest = Closest()


class ToolSearch(BM25SearchTransform):
    _texts: Sequence[str] = ()
    _ranking: Index

    async def _search(self, tools: Sequence[Tool], query: str) -> Sequence[Tool]:
        by_name = {tool.name: tool for tool in tools}
        # A name in the query is an exact answer.
        named = [by_name[n] for n in re.findall(r"\w+", query.lower()) if n in by_name]
        texts = [searchable(tool) for tool in tools]
        if texts != self._texts:
            self._texts, self._ranking = texts, Index(texts)
        found = [tools[i] for i in self._ranking.best(query, self._max_results)]
        unique = {tool.name: tool for tool in [*named, *found]}
        return list(unique.values())[: self._max_results]
