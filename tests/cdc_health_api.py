"""Real answers of data.cdc.gov on the health of adults, read 2026-12-25 and cut."""

from cdc_api import DATA, _rows

from unitedstats.cdc.health_measures import AGE_ADJUSTED, CRUDE, PLACES

MEDIAN = "All States and DC (median) **"
NO_INTERVAL = "** Median value reported with no confidence intervals."
TOO_FEW = (
    "Prevalence estimate not available if the unweighted sample size for the "
    "denominator was < 50 or the Relative Standard Error (RSE) is > 0.3 or "
    "if the state did not collect data for that calendar year."
)
WITHHELD = "Estimates suppressed for population less than 50"
_STATE = [
    "year",
    "locationdesc",
    "questionid",
    "responseid",
    "break_out_category",
    "break_out",
    "data_value",
    "confidence_limit_low",
    "confidence_limit_high",
    "data_value_footnote",
]
_COUNTY = [
    "year",
    "locationid",
    "statedesc",
    "locationname",
    "measureid",
    "datavaluetypeid",
    "data_value",
    "low_confidence_limit",
    "high_confidence_limit",
    "data_value_footnote",
]
DATA |= {
    CRUDE.code: _rows(
        _STATE,
        f"""
2020|Hawaii|ADDEPEV3|RESP046|Overall|Overall|12.7|11.7|13.7|-
2020|Texas|ADDEPEV3|RESP046|Overall|Overall|17.7|16.3|19.0|-
2020|West Virginia|ADDEPEV3|RESP046|Overall|Overall|26.4|25.0|27.8|-
2024|{MEDIAN}|_BMI5CAT|RESP039|Overall|Overall|34.2|-|-|{NO_INTERVAL}
2024|California|_BMI5CAT|RESP039|Overall|Overall|29.060000000000002|27.610000000000003|30.51|-
2024|Colorado|_BMI5CAT|RESP039|Overall|Overall|24.959999999999997|23.959999999999997|25.959999999999997|-
2024|Guam|_BMI5CAT|RESP039|Overall|Overall|40.17|32.57|47.77|-
2024|Hawaii|_BMI5CAT|RESP039|Overall|Overall|26.96|25.37|28.55|-
2024|Texas|_BMI5CAT|RESP039|Overall|Overall|35.61|33.96|37.26|-
2024|West Virginia|_BMI5CAT|RESP039|Overall|Overall|41.42|39.81|43.03|-
2025|{MEDIAN}|_BMI5CAT|RESP039|Overall|Overall|33.6|-|-|{NO_INTERVAL}
2025|Colorado|_BMI5CAT|RESP039|Overall|Overall|25.66|24.58|26.74|-
2025|Guam|_BMI5CAT|RESP039|Overall|Overall|39.6|30.6|48.6|-
2025|Hawaii|_BMI5CAT|RESP039|Overall|Overall|26.37|24.96|27.78|-
2025|Texas|_BMI5CAT|RESP039|Overall|Overall|36.12|34.24|38.0|-
2025|West Virginia|_BMI5CAT|RESP039|Overall|Overall|37.43|35.61|39.25|-
2019|{MEDIAN}|_RFHYPE5|RESP046|Overall|Overall|32.3|-|-|-
2019|Texas|_RFHYPE5|RESP046|Overall|Overall|31.7|30.2|33.2|-
2021|{MEDIAN}|_RFHYPE6|RESP046|Overall|Overall|32.4|-|-|{NO_INTERVAL}
2021|Texas|_RFHYPE6|RESP046|Overall|Overall|32.2|30.7|33.7|-
2025|{MEDIAN}|_RFHYPE6|RESP046|Overall|Overall|34.1|-|-|{NO_INTERVAL}
2025|Texas|_RFHYPE6|RESP046|Overall|Overall|33.71|32.0|35.42|-
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|American Indian or Alaskan Native, non-Hispanic|25.82|12.18|39.46|-
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|Asian, non-Hispanic|12.7|6.8|18.6|-
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|Black, non-Hispanic|45.47|39.28|51.66|-
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|Hispanic|41.37|37.84|44.9|-
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|Multiracial, non-Hispanic|31.12|20.12|42.12|-
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|Native Hawaiian or other Pacific Islander, non-Hispanic|-|-|-|{TOO_FEW}
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|Other, non-Hispanic|37.24|21.13|53.35|-
2025|Texas|_BMI5CAT|RESP039|Race/Ethnicity|White, non-Hispanic|32.62|30.31|34.93|-
""",
    ),
    AGE_ADJUSTED.code: _rows(
        _STATE,
        """
2024|Texas|ADDEPEV3|RESP046|Overall|Overall|21.9046|20.604599999999998|23.2046|-
2025|Colorado|ADDEPEV3|RESP046|Overall|Overall|22.7335|21.7035|23.7635|-
2025|Texas|ADDEPEV3|RESP046|Overall|Overall|21.0633|19.6033|22.5233|-
2025|West Virginia|ADDEPEV3|RESP046|Overall|Overall|31.936|29.956|33.916|-
2024|Texas|_BMI5CAT|RESP039|Overall|Overall|35.6668|34.006800000000005|37.3268|-
2025|Colorado|_BMI5CAT|RESP039|Overall|Overall|25.4986|24.3986|26.5986|-
2025|Texas|_BMI5CAT|RESP039|Overall|Overall|36.201|34.311|38.091|-
2025|West Virginia|_BMI5CAT|RESP039|Overall|Overall|37.4386|35.4086|39.4686|-
""",
    ),
    PLACES.code: _rows(
        _COUNTY,
        f"""
2023|01105|Alabama|Perry|DIABETES|CrdPrv|24.6|21.8|27.5|-
2023|01105|Alabama|Perry|OBESITY|AgeAdjPrv|54.0|45.5|62.7|-
2023|01105|Alabama|Perry|OBESITY|CrdPrv|52.9|44.5|61.6|-
2022|01105|Alabama|Perry|SLEEP|CrdPrv|45.1|38.0|53.2|-
2023|09110|Connecticut|Capitol|DIABETES|CrdPrv|11.0|9.9|12.1|-
2023|09110|Connecticut|Capitol|OBESITY|AgeAdjPrv|32.4|28.9|35.8|-
2023|09110|Connecticut|Capitol|OBESITY|CrdPrv|31.9|28.0|35.8|-
2022|09110|Connecticut|Capitol|SLEEP|CrdPrv|36.8|33.6|40.7|-
2022|21067|Kentucky|Fayette|SLEEP|CrdPrv|38.1|32.5|43.5|-
2023|35013|New Mexico|Do\u00c3\u00b1a Ana|DIABETES|CrdPrv|13.7|11.8|15.8|-
2023|35013|New Mexico|Do\u00c3\u00b1a Ana|OBESITY|AgeAdjPrv|37.5|31.8|43.6|-
2023|35013|New Mexico|Do\u00c3\u00b1a Ana|OBESITY|CrdPrv|35.9|30.5|42.0|-
2022|35013|New Mexico|Do\u00c3\u00b1a Ana|SLEEP|CrdPrv|31.4|27.1|35.9|-
2023|48201|Texas|Harris|DIABETES|CrdPrv|13.2|11.6|15.0|-
2023|48201|Texas|Harris|OBESITY|AgeAdjPrv|37.1|32.6|41.6|-
2023|48201|Texas|Harris|OBESITY|CrdPrv|37.3|32.7|41.8|-
2022|48201|Texas|Harris|SLEEP|CrdPrv|41.0|37.1|44.6|-
2023|48301|Texas|Loving|DIABETES|CrdPrv|-|-|-|{WITHHELD}
2023|48301|Texas|Loving|OBESITY|AgeAdjPrv|-|-|-|{WITHHELD}
2023|48301|Texas|Loving|OBESITY|CrdPrv|-|-|-|{WITHHELD}
2022|48301|Texas|Loving|SLEEP|CrdPrv|-|-|-|{WITHHELD}
2023|59|United States|-|DIABETES|CrdPrv|12.0|11.8|12.2|-
2023|59|United States|-|OBESITY|AgeAdjPrv|32.9|32.5|33.2|-
2023|59|United States|-|OBESITY|CrdPrv|32.8|32.4|33.1|-
2022|59|United States|-|SLEEP|CrdPrv|36.0|35.7|36.3|-
""",
    ),
}
