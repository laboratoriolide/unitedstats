"""A stand-in for the NAEP Data Service, with real rows as of 2026-12-25.

They are cut to a few places and years, and to the fields the server and the scripts
read. 999 and -1 are what the service gives in place of a figure it does not publish.
"""

ERROR = {"statusCode": 400, "result": "The request generated an error."}
LABELS = {
    "NT": "National",
    "NP": "National public",
    "KY": "Kentucky",
    "AK": "Alaska",
    "DS": "DoDEA",
    "PR": "Puerto Rico",
}
# Reading, grade 4, average score: place, sample, value, standard error, whether it is
# shown, and flags.
SCORES = (
    ("AK", "1992R2", 999, -1, 0, 328),
    ("DS", "1992R2", 999, -1, 0, 67109192),
    ("KY", "1992R2", 212.511666778967, 1.27638503289071, 1, 8),
    ("NP", "1992R2", 214.829961267963, 1.03021986056768, 1, 8),
    ("NT", "1992R2", 216.737233780509, 0.935376501983675, 1, 8),
    ("AK", "1998R2", 999, -1, 0, 328),
    ("DS", "1998R2", 222.318790871438, 0.776522575642396, 1, 67108872),
    ("KY", "1998R2", 217.53088006176, 1.4892496408814, 1, 8),
    ("NP", "1998R2", 215.442578125649, 0.841227912173079, 1, 8),
    ("NT", "1998R2", 217.319394032837, 0.779027079578007, 1, 8),
    ("AK", "1998R3", 999, -1, 0, 320),
    ("DS", "1998R3", 220.371424012304, 0.746108478076334, 1, 67108864),
    ("KY", "1998R3", 217.500165480246, 1.47474521201034, 1, 0),
    ("NP", "1998R3", 212.815205030177, 1.2168160084945, 1, 0),
    ("NT", "1998R3", 214.766393936642, 1.13935668280885, 1, 0),
    ("AK", "2003R3", 211.547153569153, 1.63778258072433, 1, 0),
    ("DS", "2003R3", 224.251927409037, 0.523170534265914, 1, 67108864),
    ("KY", "2003R3", 219.044417325545, 1.32735241331221, 1, 0),
    ("NP", "2003R3", 216.455999255802, 0.269043229920757, 1, 0),
    ("NT", "2003R3", 218.23619516439, 0.274837906941288, 1, 0),
    ("AK", "2019R3", 204.373572021553, 1.15658776998127, 1, 0),
    ("DS", "2019R3", 234.89641237034, 0.707262158280097, 1, 67108864),
    ("KY", "2019R3", 220.929888641558, 1.1565786129959, 1, 0),
    ("NP", "2019R3", 219.440029789958, 0.203463512930826, 1, 0),
    ("NT", "2019R3", 220.474059149004, 0.20418485835764, 1, 0),
    ("AK", "2022R3", 203.834393388451, 1.59557355863217, 1, 0),
    ("DS", "2022R3", 235.115547082792, 0.707535196598465, 1, 67108864),
    ("KY", "2022R3", 216.597654865333, 1.44819814415438, 1, 0),
    ("NP", "2022R3", 216.113410808617, 0.360289873678677, 1, 0),
    ("NT", "2022R3", 217.494490502989, 0.320346338753824, 1, 0),
    ("AK", "2024R3", 201.593475467698, 1.39351521539364, 1, 0),
    ("DS", "2024R3", 234.205640009807, 0.637689855329962, 1, 67108864),
    ("KY", "2024R3", 218.031788045287, 1.60728105971459, 1, 0),
    ("NP", "2024R3", 214.274883563924, 0.364153420531038, 1, 0),
    ("NT", "2024R3", 215.044096718576, 0.354827673261533, 1, 0),
)
# Mathematics, grade 8, at or above Proficient.
PROFICIENT = (
    ("PR", "2005R3", 999, -1, 0, 288),
    ("PR", "2007R3", 999, -1, 0, 320),
    ("PR", "2019R3", 0.543990231465515, 0.154541233113983, 1, 0),
    ("PR", "2024R3", 999, -1, 0, 128),
)
# Reading, grade 4: place, last sample, first sample, change, verdict, p-value, shown.
CHANGES = (
    ("KY", "2022R3", "2019R3", -4.332233776225, "LOWER", 0.021558278184489, 1),
    ("AK", "2024R3", "2022R3", -2.24091792075299, "EQUAL", 0.292413333523212, 1),
    ("AK", "2024R3", "2019R3", -2.780096553855, "EQUAL", 0.127813178417856, 1),
    ("AK", "2024R3", "1998R3", 0, "", -1, 0),
    ("AK", "2024R3", "1998R2", 0, "", -1, 0),
    ("DS", "2024R3", "2022R3", -0.909907072984993, "EQUAL", 0.34176094629617, 1),
    ("DS", "2024R3", "2019R3", -0.690772360532975, "EQUAL", 0.469734603714868, 1),
    ("DS", "2024R3", "1998R3", 13.834215997503, "HIGHER", 0, 1),
    ("DS", "2024R3", "1998R2", 11.886849138369, "HIGHER", 0, 1),
    ("KY", "2024R3", "2022R3", 1.43413317995399, "EQUAL", 0.509521691874486, 1),
    ("KY", "2024R3", "2019R3", -2.89810059627101, "EQUAL", 0.148363130495153, 1),
    ("KY", "2024R3", "1998R3", 0.531622565040976, "EQUAL", 0.810533676216812, 1),
    ("KY", "2024R3", "1998R2", 0.500907983526986, "EQUAL", 0.821996072681985, 1),
    ("NP", "2024R3", "2022R3", -1.83852724469301, "LOWER", 0.000514020235551915, 1),
    ("NP", "2024R3", "2019R3", -5.16514622603401, "LOWER", 0, 1),
    ("NP", "2024R3", "1998R3", 1.459678533747, "EQUAL", 0.272081003091607, 1),
    ("NP", "2024R3", "1998R2", -1.167694561725, "EQUAL", 0.239480243466948, 1),
    ("NT", "2024R3", "2022R3", -2.45039378441302, "LOWER", 1.48942405542307e-06, 1),
    ("NT", "2024R3", "2019R3", -5.42996243042802, "LOWER", 0, 1),
    ("NT", "2024R3", "1998R3", 0.277702781933982, "EQUAL", 0.824024157685482, 1),
    ("NT", "2024R3", "1998R2", -2.27529731426102, "LOWER", 0.0164883731140665, 1),
)
# Reading, grade 4, 2024, when the request has every state and the nation: place, other
# place, difference, verdict and p-value.
DIFFERENCES = (
    ("AK", "NP", -12.681408096226, "LOWER", 0),
    ("AK", "KY", -16.438312577589, "LOWER", 0),
    ("AK", "DS", -32.612164542109, "LOWER", 0),
    ("DS", "NP", 19.930756445883, "HIGHER", 0),
    ("DS", "AK", 32.612164542109, "HIGHER", 0),
    ("DS", "KY", 16.17385196452, "HIGHER", 0),
    ("KY", "NP", 3.75690448136299, "EQUAL", 0.0271242201741725),
    ("KY", "AK", 16.438312577589, "HIGHER", 0),
    ("KY", "DS", -16.17385196452, "LOWER", 0),
    ("NP", "AK", 12.681408096226, "HIGHER", 0),
    ("NP", "KY", -3.75690448136299, "EQUAL", 0.0271242201741725),
    ("NP", "DS", -19.930756445883, "LOWER", 0),
)


def _data(table, places, samples):
    return [
        {
            "year": int(sample[:4]),
            "sample": sample[4:],
            "jurisdiction": place,
            "jurisLabel": LABELS[place],
            "value": value,
            "stdError": error,
            "isStatDisplayable": shown,
            "errorFlag": flag,
        }
        for place, sample, value, error, shown, flag in table
        if place in places and sample in samples
    ]


def _side(name, sample):
    return {f"{name}Year": int(sample[:4]), f"{name}Sample": sample[4:]}


def _changes(places, samples):
    turned = {"HIGHER": "LOWER", "LOWER": "HIGHER"}
    rows = []
    for place, last, first, gap, sig, p_value, shown in CHANGES:
        if place not in places or not {last, first} <= samples:
            continue
        both = {
            "jurisdiction": place,
            "jurisLabel": LABELS[place],
            "pValue": p_value,
            "isSigDisplayable": shown,
        }
        # The service gives each pair from both sides.
        for a, b, change, word in (
            (first, last, -gap, turned.get(sig, sig)),
            (last, first, gap, sig),
        ):
            sides = _side("focal", a) | _side("target", b)
            rows.append(both | sides | {"gap": change, "sig": word})
    return rows


def _differences(places, samples):
    return [
        {
            "year": 2024,
            "sample": "R3",
            "focalJurisdiction": place,
            "targetJurisdiction": other,
            "gap": gap,
            "sig": sig,
            "pValue": p_value,
            "isSigDisplayable": 1,
        }
        for place, other, gap, sig, p_value in DIFFERENCES
        if {place, other} <= places and samples == {"2024R3"}
    ]


def answer(params):
    places = set(params["jurisdiction"].split(","))
    samples = set(params["Year"].split(","))
    if samples == {"Current"}:
        samples = {"2024R3"}
    # One year without a test spoils the whole request, and so does "Current" with others.
    if samples & {"Current", "2023R3"}:
        return ERROR
    table = PROFICIENT if params["stattype"] == "ALC:AP" else SCORES
    rows = {
        "data": lambda: _data(table, places, samples),
        "sigacrossyear": lambda: _changes(places, samples),
        "sigacrossjuris": lambda: _differences(places, samples),
    }[params["type"]]()
    return {"status": 200, "result": rows}
