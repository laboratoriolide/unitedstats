"""Release dates that this server cannot read by itself.

BLS refuses cloud machines on its website, so its dates were copied from the page below.
Those of the two Federal Reserve releases come from the schedule of the Office of
Management and Budget (OMB), a PDF, and those of the FOMC from the Fed's page. The live
check compares the main BLS and Fed dates with the OMB schedule, and fails from November
on until the next year is added.
"""

from datetime import date
from typing import NamedTuple

COPIED_ON = date(2026, 12, 24)
# The last day the copies cover.
COPIED_UNTIL = date(2027, 12, 31)
BLS_PAGE = "https://www.bls.gov/schedule/2027/"
FOMC_PAGE = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
OMB_SCHEDULE = "https://www.whitehouse.gov/wp-content/uploads/2026/10/FY2027-PFEI.pdf"


class Series(NamedTuple):
    title: str
    # Eastern Time. None where the agency's page gives none.
    time: str | None
    # A line for each release: its date, and the period of the data.
    table: str

    def releases(self) -> list[tuple[date, str | None]]:
        lines = (line.split(maxsplit=1) for line in self.table.strip().splitlines())
        return [
            (date.fromisoformat(day), rest[0] if rest else None) for day, *rest in lines
        ]


BLS = (
    Series(
        "Employment Situation",
        "08:30",
        """
        2027-01-08 December 2026
        2027-02-05 January 2027
        2027-03-05 February 2027
        2027-04-02 March 2027
        2027-05-07 April 2027
        2027-06-04 May 2027
        2027-07-02 June 2027
        2027-08-06 July 2027
        2027-09-03 August 2027
        2027-10-08 September 2027
        2027-11-05 October 2027
        2027-12-03 November 2027
        """,
    ),
    Series(
        "Consumer Price Index",
        "08:30",
        """
        2027-01-13 December 2026
        2027-02-11 January 2027
        2027-03-10 February 2027
        2027-04-13 March 2027
        2027-05-12 April 2027
        2027-06-10 May 2027
        2027-07-14 June 2027
        2027-08-11 July 2027
        2027-09-14 August 2027
        2027-10-14 September 2027
        2027-11-10 October 2027
        2027-12-10 November 2027
        """,
    ),
    Series(
        "Real Earnings",
        "08:30",
        """
        2027-01-13 December 2026
        2027-02-11 January 2027
        2027-03-10 February 2027
        2027-04-13 March 2027
        2027-05-12 April 2027
        2027-06-10 May 2027
        2027-07-14 June 2027
        2027-08-11 July 2027
        2027-09-14 August 2027
        2027-10-14 September 2027
        2027-11-10 October 2027
        2027-12-10 November 2027
        """,
    ),
    Series(
        "Producer Price Index",
        "08:30",
        """
        2027-01-14 December 2026
        2027-02-12 January 2027
        2027-03-12 February 2027
        2027-04-14 March 2027
        2027-05-13 April 2027
        2027-06-11 May 2027
        2027-07-15 June 2027
        2027-08-10 July 2027
        2027-09-10 August 2027
        2027-10-15 September 2027
        2027-11-12 October 2027
        2027-12-15 November 2027
        """,
    ),
    Series(
        "U.S. Import and Export Price Indexes",
        "08:30",
        """
        2027-01-15 December 2026
        2027-02-17 January 2027
        2027-03-17 February 2027
        2027-04-16 March 2027
        2027-05-14 April 2027
        2027-06-16 May 2027
        2027-07-16 June 2027
        2027-08-13 July 2027
        2027-09-17 August 2027
        2027-10-19 September 2027
        2027-11-16 October 2027
        2027-12-16 November 2027
        """,
    ),
    Series(
        "Job Openings and Labor Turnover Survey",
        "10:00",
        """
        2027-01-05 November 2026
        2027-02-02 December 2026
        2027-03-09 January 2027
        2027-03-30 February 2027
        2027-05-04 March 2027
        2027-06-02 April 2027
        2027-06-29 May 2027
        2027-08-03 June 2027
        2027-08-31 July 2027
        2027-10-05 August 2027
        2027-11-02 September 2027
        2027-12-01 October 2027
        """,
    ),
    Series(
        "State Employment and Unemployment",
        "10:00",
        """
        2027-01-26 December 2026
        2027-03-15 January 2027
        2027-03-26 February 2027
        2027-04-20 March 2027
        2027-05-21 April 2027
        2027-06-22 May 2027
        2027-07-20 June 2027
        2027-08-20 July 2027
        2027-09-21 August 2027
        2027-10-22 September 2027
        2027-11-19 October 2027
        2027-12-17 November 2027
        """,
    ),
    Series(
        "Metropolitan Area Employment and Unemployment",
        "10:00",
        """
        2027-02-03 December 2026
        2027-03-19 January 2027
        2027-04-07 February 2027
        2027-04-28 March 2027
        2027-06-02 April 2027
        2027-06-30 May 2027
        2027-07-28 June 2027
        2027-09-01 July 2027
        2027-09-29 August 2027
        2027-11-03 September 2027
        2027-12-01 October 2027
        """,
    ),
    Series(
        "Employment Cost Index",
        "08:30",
        """
        2027-01-29 fourth quarter of 2026
        2027-04-30 first quarter of 2027
        2027-07-30 second quarter of 2027
        2027-10-29 third quarter of 2027
        """,
    ),
    Series(
        "Productivity and Costs",
        "08:30",
        """
        2027-02-04 fourth quarter of 2026, preliminary
        2027-03-04 fourth quarter of 2026, revised
        2027-05-06 first quarter of 2027, preliminary
        2027-06-03 first quarter of 2027, revised
        2027-08-05 second quarter of 2027, preliminary
        2027-09-02 second quarter of 2027, revised
        2027-11-04 third quarter of 2027, preliminary
        2027-12-07 third quarter of 2027, revised
        """,
    ),
    Series(
        "Usual Weekly Earnings of Wage and Salary Workers",
        "10:00",
        """
        2027-01-20 fourth quarter of 2026
        2027-04-20 first quarter of 2027
        2027-07-21 second quarter of 2027
        2027-10-20 third quarter of 2027
        """,
    ),
    Series(
        "Employer Costs for Employee Compensation",
        "10:00",
        """
        2027-03-11 December 2026
        2027-06-09 March 2027
        2027-09-09 June 2027
        2027-12-09 September 2027
        """,
    ),
    Series(
        "County Employment and Wages",
        "10:00",
        """
        2027-03-03 third quarter of 2026
        2027-05-27 fourth quarter of 2026
        2027-08-26 first quarter of 2027
        2027-12-08 second quarter of 2027
        """,
    ),
    Series(
        "Business Employment Dynamics",
        "10:00",
        """
        2027-01-27 second quarter of 2026
        2027-04-28 third quarter of 2026
        2027-07-28 fourth quarter of 2026
        2027-10-27 first quarter of 2027
        """,
    ),
    Series(
        "Occupational Employment and Wages",
        "10:00",
        """
        2027-04-08 2026
        """,
    ),
    Series(
        "Union Membership",
        "10:00",
        """
        2027-02-02 2026
        """,
    ),
    Series(
        "Labor Force Characteristics of Foreign-born Workers",
        "10:00",
        """
        2027-05-19 2026
        """,
    ),
    Series(
        "American Time Use Survey",
        "10:00",
        """
        2027-06-24 2026
        """,
    ),
    Series(
        "Payroll employment, preliminary benchmark revision",
        "10:00",
        """
        2027-08-26 March 2027
        """,
    ),
)

FRB = (
    Series(
        "Industrial Production and Capacity Utilization (G.17)",
        "09:15",
        """
        2027-01-15 December 2026
        2027-02-17 January 2027
        2027-03-15 February 2027
        2027-04-15 March 2027
        2027-05-17 April 2027
        2027-06-16 May 2027
        2027-07-16 June 2027
        2027-08-17 July 2027
        2027-09-16 August 2027
        2027-10-18 September 2027
        2027-11-17 October 2027
        2027-12-16 November 2027
        """,
    ),
    Series(
        "Consumer Credit (G.19)",
        "15:00",
        """
        2027-01-08 November 2026
        2027-02-05 December 2026
        2027-03-05 January 2027
        2027-04-07 February 2027
        2027-05-07 March 2027
        2027-06-07 April 2027
        2027-07-08 May 2027
        2027-08-06 June 2027
        2027-09-08 July 2027
        2027-10-07 August 2027
        2027-11-05 September 2027
        2027-12-07 October 2027
        """,
    ),
)

# The last day of each meeting, when the Committee announces its decision.
FOMC = (
    Series(
        "FOMC interest rate decision",
        None,
        """
        2027-01-27
        2027-03-17
        2027-04-28
        2027-06-09
        2027-07-28
        2027-09-15
        2027-10-27
        2027-11-17
        """,
    ),
)
