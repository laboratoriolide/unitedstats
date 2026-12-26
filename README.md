<img src="https://raw.githubusercontent.com/laboratoriolide/unitedstats-mcp/main/unitedstats/logo.svg" alt="" width="88" height="88">

# UnitedStats

**US official statistics, cited.**

UnitedStats is a project by Laboratorio LIDE, an Ecuadorian development research lab, to build a Model Context Protocol (MCP) server for US official statistics, building on ideas and core code from MapleStats.

## Status

Early development. The server covers the Bureau of Labor Statistics (BLS), seven Census Bureau sources, the reference rates of the New York Fed, industrial production (G.17), consumer credit (G.19) and market interest rates (H.15) from the Federal Reserve Board, the federal debt and budget from the Treasury, the house price index of the Federal Housing Finance Agency (FHFA), births, deaths, life expectancy and the health of adults from the CDC, Medicare and Medicaid enrollment from the Centers for Medicare & Medicaid Services (CMS), green cards, naturalizations, border encounters, refugees, asylum and deportations from the Department of Homeland Security (DHS), disasters and disaster aid from the Federal Emergency Management Agency (FEMA), tax return statistics by state from the Internal Revenue Service (IRS), banks and bank failures from the Federal Deposit Insurance Corporation (FDIC), credit unions from the National Credit Union Administration (NCUA), home loan applications and denials from the FFIEC and the Consumer Financial Protection Bureau (CFPB), federal contracts, grants and other awards from USAspending.gov, temperature and precipitation from NOAA, drought levels from the U.S. Drought Monitor, air quality from the Environmental Protection Agency (EPA), food prices, farm finances and food security from the Economic Research Service (ERS) of the USDA, SNAP (food stamps) from its Food and Nutrition Administration (FNA), traffic deaths, air travel, driving, transit and fuel prices from the Bureau of Transportation Statistics (BTS), school test scores from the National Center for Education Statistics (NCES), and crime victimization from the Bureau of Justice Statistics (BJS). For payroll jobs and GDP growth it also has the past estimates, kept by the Philadelphia Fed. It runs locally, on a [public server](#public-server), or on a web server of your own. The release on PyPI is still a placeholder.

## Tools

A client sees three tools. The rest are found with `search_tools` and run with `call_tool`, so the list stays short as agencies are added.

| Tool | What it does |
|---|---|
| `plan_query` | Names the calls that answer a question, the mistakes to avoid, and what this server cannot answer yet. Takes English or Spanish. When it recognizes nothing, it lists the tools whose descriptions come closest |
| `search_tools` | Finds a tool from a plain description |
| `call_tool` | Runs a tool |

| Run with `call_tool` | What it does |
|---|---|
| `bls_search_series` | Finds the series ID of a headline indicator, or of a state, county, industry or occupation |
| `bls_get_series` | Returns observations for any BLS series ID, with a citation |
| `bls_get_latest` | Returns the most recent observation of each series |
| `cdc_get_birth_rates` | Returns national birth and fertility rates by month |
| `cdc_get_death_rates` | Returns national death rates by cause and month |
| `cdc_get_infant_maternal_mortality` | Returns infant or maternal mortality rates |
| `cdc_get_birth_death_counts` | Returns the number of births, deaths or infant deaths, by month and state |
| `cdc_get_deaths` | Returns the number of deaths by month or year, for the nation and each state |
| `cdc_get_state_death_rates` | Returns death rates by state, cause and quarter |
| `cdc_get_leading_causes` | Returns final yearly deaths for the ten leading causes, by state |
| `cdc_get_life_expectancy` | Returns national life expectancy at birth, by sex and year |
| `cdc_get_state_life_expectancy` | Returns life expectancy at birth by state, sex and year |
| `cdc_get_state_health` | Returns the percent of adults with obesity, diabetes, depression or another condition or habit, by state and year |
| `cdc_get_county_health` | Returns the same by county, estimated by a model, and ranks counties |
| `census_get_trade` | Returns U.S. exports, imports and balance in goods with any country, by year or month |
| `census_search_acs` | Finds the American Community Survey (ACS) variable for a topic |
| `census_get_acs` | Returns ACS estimates with their margins of error, for the nation, states, counties and more |
| `census_search_datasets` | Finds which Census survey or dataset covers a topic, and its years |
| `census_search_variables` | Finds a variable in any Census dataset, with its meaning, answer codes and weight, without figures |
| `census_get_report_table` | Returns a table of the yearly reports on income, poverty and health insurance |
| `census_get_population` | Returns the population each July 1, with births, deaths and migration, for the nation, states and counties |
| `census_get_small_areas` | Returns the poverty rate and median household income of any county, state or the nation, by year (SAIPE), and ranks them |
| `census_get_county_business` | Returns the jobs, payroll, pay per job and workplaces of any county, for all industries or one, by year (CBP), and ranks all the counties |
| `census_search_indicators` | Finds a Census indicator on retail sales, construction or homeownership |
| `census_get_indicators` | Returns monthly or quarterly retail sales, housing starts, building permits, construction spending, homeownership or vacancy rates |
| `cms_get_medicare_enrollment` | Returns people enrolled in Medicare, in Original Medicare and in Medicare Advantage, for the nation, states and counties, by month or year |
| `cms_get_medicaid_enrollment` | Returns people enrolled in Medicaid and CHIP, and the children among them, for the nation and each state, by month |
| `calc_difference_test` | Says whether two survey estimates really differ, given their margins of error |
| `calc_acs_total` | Adds up ACS estimates over places or lines, or divides them, with the margin of error of the result |
| `calc_real_values` | Puts dollar figures of any agency in the prices of one period, and gives the change before and after inflation |
| `calc_per_person` | Divides a total of any agency by the population of its year, for the nation, a state or a county |
| `check_answer` | Reads the figures a draft answer cites again and reports the wrong ones, each with a fix |
| `nyfed_get_rates` | Returns the effective federal funds rate with its target range, SOFR and related overnight rates, by day |
| `nyfed_get_target_changes` | Lists every change in the federal funds target since July 2000 |
| `treasury_get_debt` | Returns the national debt by day, month end or fiscal year |
| `treasury_get_budget` | Returns federal receipts, outlays and the deficit, by month or fiscal year |
| `treasury_get_budget_breakdown` | Returns receipts by source and outlays by function |
| `treasury_get_interest_rates` | Returns the average interest rate on the debt, by type of security |
| `treasury_get_interest_expense` | Returns the interest paid on the debt, by month or fiscal year |
| `usaspending_get_awards` | Returns federal contracts, grants and other awards by year, quarter or month, for an agency, state or country |
| `usaspending_rank_awards` | Ranks agencies, states or countries by the federal awards of one fiscal year |
| `fhfa_search_places` | Finds the code of a metro, state or census division in the FHFA House Price Index |
| `fhfa_get_house_prices` | Returns the index for the US, states or metros, with its changes |
| `fhfa_rank_house_prices` | Ranks states, metros or census divisions by how much house prices changed |
| `fdic_search_banks` | Finds a bank by name, or lists the largest banks of the country or a state |
| `fdic_get_bank_financials` | Returns the quarterly balance sheet, profits and ratios of up to 10 banks |
| `fdic_get_industry` | Returns the number of banks and their total assets, deposits and profits, for the country or a state |
| `fdic_get_failures` | Returns bank failures by year, and each bank with its estimated loss |
| `fdic_get_local_deposits` | Returns deposits, branches and market shares in a state or county |
| `hmda_get_home_loans` | Returns mortgage applications, loans made and denial rates since 2018, for the nation, states, counties or metro areas, also by loan purpose or type, race, ethnicity or sex |
| `ncua_get_credit_union_totals` | Returns the number of credit unions and their members, assets, deposits, loans and net income, for the nation or states |
| `ncua_search_credit_unions` | Finds a credit union by name, or lists the largest of the country or a state, with its figures |
| `frb_search_series` | Finds a Federal Reserve Board series on industrial production, capacity utilization, consumer credit, Treasury yields or other interest rates |
| `frb_get_series` | Returns observations for those series, with a citation |
| `dhs_get_immigration` | Returns new green cards or naturalizations by country of birth and fiscal year |
| `dhs_get_green_card_classes` | Returns how people got their green cards, by country of birth |
| `dhs_get_border_encounters` | Returns border encounters by citizenship, by month or fiscal year |
| `dhs_get_refugees_and_asylum` | Returns refugee arrivals, or people granted asylum, by nationality and fiscal year |
| `dhs_get_removals_and_returns` | Returns deportations by nationality, by month or fiscal year, with removals, returns and Title 42 expulsions apart |
| `fema_get_disaster_totals` | Counts the disasters FEMA declared and adds up its aid, by year, state or type |
| `fema_search_disasters` | Lists disasters with their date, state and aid, by name or by size |
| `irs_get_state_income` | Returns income, federal income tax and other lines of tax returns by state and size of income |
| `irs_get_state_migration` | Returns the taxpayers, and their income, that moved into and out of each state |
| `irs_get_migration_flows` | Returns where those moving to a state came from and where those leaving went |
| `ers_get_food_prices` | Returns food price changes by type of food, with USDA's forecast for this year and next |
| `ers_get_food_price_forecasts` | Returns every monthly forecast of a year, next to what happened |
| `ers_search_farm_series` | Finds a series on farm income, sales, costs, government payments, assets or debt |
| `ers_get_farm_finances` | Returns those series for the nation or states, in current or constant dollars |
| `ers_get_food_security` | Returns the share of households that are food insecure, by group or state |
| `fna_get_snap` | Returns the people and households in SNAP (food stamps) and their benefits, for the nation or states, by month or fiscal year |
| `fna_get_snap_costs` | Returns what SNAP costs the federal government by fiscal year: benefits, other costs and the total |
| `bts_get_transport` | Returns national traffic deaths, airline passengers, flights on time, vehicle miles, transit trips, fuel prices or the Transportation Services Index, by month, quarter or year |
| `nces_get_test_scores` | Returns scores or achievement levels in reading or mathematics over the years, for the nation or states, and whether the change is significant |
| `nces_compare_states` | Compares the scores of all states in one year, and says which differ significantly from the nation or from one state |
| `bjs_get_victimization` | Returns how common each kind of crime is, violent and property, with margins of error, or the share reported to police |
| `bjs_get_violent_crime_trend` | Returns the rate of violent crime each year from 1993 to 2024 |
| `bjs_get_victimization_by_group` | Returns rates of violent crime by sex, race, age, income, marital status or type of area of the victim |
| `noaa_get_climate` | Returns temperature or precipitation for the US, states or counties, with the normal, the departure and the rank |
| `noaa_rank_places` | Ranks states or counties by temperature or precipitation, and counts records |
| `usdm_get_drought` | Returns how much of the US, a state or a county is in drought, by level, week by week or in the worst week of each year |
| `usdm_rank_places` | Ranks states or counties by the share of their area in drought in one week, and counts those with any |
| `epa_get_air_quality` | Returns the air quality index of counties or metro areas by year: days with good and unhealthy air, the median and the worst day |
| `epa_rank_air_quality` | Ranks counties or metro areas by air quality in one year, for the nation or a state |
| `phillyfed_get_payroll_revisions` | Returns the jobs added in a month as BLS first published them, and as revised, since 1964 |
| `phillyfed_get_gdp_revisions` | Returns real GDP growth of a quarter as BEA first estimated it, and as revised, since 1965 |
| `us_list_archive` | Lists the files kept with their past versions, and since when |
| `us_get_vintage` | Returns a figure as it was published on a past date, or every version kept |
| `us_get_release_calendar` | Lists when the next figures come out: BLS, BEA, Census indicators, and the main Federal Reserve releases and meetings |
| `us_search_docs` | Finds how an agency defines or measures something, in its own words, with a citation |
| `us_read_doc` | Returns the full text of a section that `us_search_docs` found |
| `reproduce_code` | Writes a Python or R script that fetches the same data from the agency, with no key. With `as_of`, the script reads the [copy of that date](#past-versions-of-figures), so its figures never change |
| `export_excel` | Puts the result of a data tool in an Excel workbook, with a sheet for its sources |

## Run it

It needs Python 3.12 or later and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/laboratoriolide/unitedstats-mcp
cd unitedstats-mcp
uv run unitedstats-mcp
```

A client starts the server by itself. To add it to Claude Code, with the path of your clone:

```bash
claude mcp add unitedstats -- uv run --directory /path/to/unitedstats-mcp unitedstats-mcp
```

Then ask, for example: "What was the unemployment rate in Texas last month, and how does it compare with the nation's?"

## Public server

Programs that take the address of a remote MCP server can use this one, with nothing to install:

```text
https://unitedstats-mcp.gentlecliff-3b1e258e.eastus.azurecontainerapps.io/mcp
```

Each caller may make 120 requests a minute. Everyone who uses it shares the 25 queries a day that BLS allows without a key, so BLS figures can run out. A [local copy](#run-it) has its own limit.

## Run it as a web server

The server also answers over HTTP, at `/mcp`, with a health check at `/health`:

```bash
docker build -t unitedstats .
docker run -p 8000:8000 -e UNITEDSTATS_AUTH_TOKEN=choose-a-secret unitedstats
```

Clients send the token as `Authorization: Bearer choose-a-secret`. In Claude Code:

```bash
claude mcp add --transport http unitedstats http://localhost:8000/mcp --header "Authorization: Bearer choose-a-secret"
```

The image does not start without a token unless `UNITEDSTATS_REQUIRE_AUTH=0`, which lets anyone use it.

| Variable | Default | What it sets |
|---|---|---|
| `UNITEDSTATS_TRANSPORT` | `stdio` | `http` for a web server. The image sets it |
| `UNITEDSTATS_HOST`, `UNITEDSTATS_PORT` | `127.0.0.1`, `8000` | Where it listens. The image listens on `0.0.0.0` |
| `UNITEDSTATS_AUTH_TOKEN` | none | The token that callers must send |
| `UNITEDSTATS_REQUIRE_AUTH` | `0`, `1` in the image | Refuse to start without a token |
| `UNITEDSTATS_RATE_LIMIT` | `120` | Requests per minute for each caller. `0` removes the limit |
| `UNITEDSTATS_MAX_CONCURRENT` | `12` | Requests that run at the same time. Others wait up to 10 seconds |
| `UNITEDSTATS_MAX_PER_CALLER` | `4` | How many of those one caller may hold. More get HTTP 429. `0` removes the limit. A caller is an address, and people who use the same hosted AI client may share one: raise it if they do |
| `UNITEDSTATS_PROXY_HOPS` | `0` | Proxies in front that add the caller's address to `X-Forwarded-For`. Azure Container Apps is `1` |
| `UNITEDSTATS_ALLOWED_ORIGINS` | none | Websites whose pages may call the server, separated by commas |
| `UNITEDSTATS_TOOL_TIMEOUT` | `120` | Seconds a tool may run. Applies to local use too |
| `UNITEDSTATS_CACHE_MB` | `256` | Memory for downloaded data, in MB. Applies to local use too |
| `UNITEDSTATS_MAX_ANSWER_KB` | `100` | Largest answer, in KB. A larger one is refused with advice on how to narrow it. Applies to local use too |
| `UNITEDSTATS_PUBLIC_URL` | the address called | Start of the download links for Excel files. Set it behind a proxy, as in `https://stats.example.org` |
| `UNITEDSTATS_EXPORT_DIR` | none | Local use only: the folder where `export_excel` saves its files. Without it the tool is off |
| `BLS_API_KEY` | none | A free BLS key, for 500 queries a day in place of 25. Applies to local use too |
| `UNITEDSTATS_ARCHIVE_DIR` | none | A folder with your own [past versions](#past-versions-of-figures), read in place of the copies on GitHub. Applies to local use too |
| `UNITEDSTATS_DOCS_FILE` | none | Your own [library of definitions](#definitions-and-methods), read in place of the one on GitHub. Applies to local use too |

[docs/azure.md](docs/azure.md) has the steps and the cost of hosting it on Azure.

Behind a proxy, set `UNITEDSTATS_PROXY_HOPS`. Without it every caller looks like the proxy, and all of them share its limits. A value that is too high lets callers choose their own address and avoid the limit.

On a web server `export_excel` returns a link that lasts an hour. Anyone who has the link can open the file. It is kept in memory, so it is also lost when the server restarts, and with several copies of the server the link works only on the copy that made it.

A wrong value stops the server at start, with the reason. The logs name the tool that failed, not what was asked.

## BLS coverage

`bls_search_series` finds these without calling BLS:

| Topic | Detail |
|---|---|
| Headline series | Prices, unemployment, payroll jobs, earnings, hours, labor costs, productivity |
| Job openings, hires, separations, quits, layoffs | 28 industries nationally; states and four regions for all industries together |
| Unemployment and labor force | States, the District of Columbia and Puerto Rico, seasonally adjusted. All counties and their equivalents, not adjusted |
| Wages and employment by occupation | About 830 occupations, for the country or a state, latest May only |
| Jobs, wages and establishments by county | All counties and their equivalents, in total, by government or private owner, and for 11 private industry groups |

`bls_get_series` also takes any other BLS series ID, such as a metropolitan area. Its result then has no title or units.

The jobs and wages of counties are those of the [Quarterly Census of Employment and Wages](https://www.bls.gov/cew/) (QCEW):

- Jobs are monthly; establishments, total wages and the average weekly wage are quarterly; average pay is yearly. BLS gives 10 years per call.
- A job counts where the work is, not where the worker lives. The self-employed are left out.
- They come out about five months after the quarter and are not seasonally adjusted.
- When a figure would reveal a single employer, BLS withholds it. The value is then empty and a footnote says so.
- Connecticut has its eight counties up to 2023 and its nine planning regions from 2024.
- These series cannot rank the counties, because the BLS API gives up to 25 per call. The QCEW files hold every county, but [data.bls.gov](https://data.bls.gov/robots.txt) asks programs not to read the site, so UnitedStats does not use them. `census_get_county_business` ranks all counties by jobs or pay, with [older figures from Census](#census-files).

The unemployment of counties is that of the [Local Area Unemployment Statistics](https://www.bls.gov/lau/) (LAUS):

- The unemployment rate, the unemployed, the employed and the labor force, by month. The newest month is preliminary.
- People count where they live, so the employed of a county are not the jobs in it.
- They are not seasonally adjusted, and October 2025 has no figure because of the lapse in federal funding.
- Connecticut has its nine planning regions only.
- There is no participation rate for counties.

The names are in `unitedstats/bls/counties.py`. Update it if Census changes a county.

Each May, when BLS publishes new wages by occupation, run the "Live BLS check" workflow with `occupations` ticked. It names the occupations that BLS dropped from the list in `unitedstats/bls/occupations.py`.

## BLS limits

Without a key the BLS API allows 25 queries a day. A free key from <https://data.bls.gov/registrationEngine/> raises that to 500; set it as `BLS_API_KEY`. Each series is kept for six hours or until the next hour at which BLS publishes. Once the queries of a day are used up, the server gives the last figures it read, with their date, and does not ask again until midnight Eastern time.

BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.

## CDC data

The CDC tools read [data.cdc.gov](https://data.cdc.gov/), the open data site of the Centers for Disease Control and Prevention, which needs no key. The figures come from its National Center for Health Statistics, except those on the [health of adults](#health-of-adults). Results are cached for six hours.

| Data | Places | Period (checked 2026-12-24) | Status |
|---|---|---|---|
| [Birth, death, infant and maternal mortality rates](https://data.cdc.gov/d/uy5v-d493) | Nation | Since January 2019. Births to October 2026, deaths to August 2026 | Provisional |
| [Number of deaths](https://data.cdc.gov/d/r8kw-7aab) | Nation and states | Since January 2020, updated weekly | Provisional |
| [Number of births, deaths and infant deaths](https://data.cdc.gov/d/hmz2-vwda) | Nation and states | January 2023 to June 2024 | Provisional |
| [Death rates by cause](https://data.cdc.gov/d/489q-934x) | Nation and states | 2023 to the third quarter of 2025. CDC no longer updates it | Provisional |
| [Leading causes of death](https://data.cdc.gov/d/bi63-dtpu) | Nation and states | 1999 to 2017 | Final |
| Life expectancy at birth, by sex ([1900 to 2017](https://data.cdc.gov/d/w9j2-ggv5), [later years](https://www.cdc.gov/nchs/data/databriefs/db581.pdf)) | Nation | 1900 to 2025 | Final |
| Life expectancy at birth, by sex ([2018](https://data.cdc.gov/d/a5a8-jsrq), [2019](https://data.cdc.gov/d/ncvk-7amm), [2020](https://data.cdc.gov/d/ss2j-8ajj), [2021](https://data.cdc.gov/d/it4f-frdc), [2022](https://www.cdc.gov/nchs/data/nvsr/nvsr74/nvsr74-12.pdf), [2023](https://www.cdc.gov/nchs/data/nvss/2023-us-state-life-tables-methodology.pdf), [2024](https://www.cdc.gov/nchs/data/nvss/2024-us-state-life-tables-methodology.pdf)) | States | 2018 to 2024 | Final |

In the number of births by state, New York leaves out New York City, which CDC does not say. In the weekly number of deaths, the city has its own row.

Life expectancy after 2017 for the nation, and after 2021 for the states, is copied into [`life_tables.py`](unitedstats/cdc/life_tables.py) from CDC's reports. The open data site does not have those years, the site with the reports refuses programs, and the [robots.txt](https://ftp.cdc.gov/robots.txt) of the one with the Excel files closes it to them. Add each new year by hand: the nation's comes out in December or January, and the states' some months later.

The data are in the public domain. They are available free of charge at data.cdc.gov, and their use here does not imply endorsement by CDC, HHS or the United States Government.

### Health of adults

Two CDC projects give the percent of adults with a health condition or habit, always with a 95 percent confidence interval. Both come from its National Center for Chronic Disease Prevention and Health Promotion.

| Data | Places | Period (checked 2026-12-25) |
|---|---|---|
| Behavioral Risk Factor Surveillance System (BRFSS): [crude](https://data.cdc.gov/d/dttw-5yxu) and [adjusted for age](https://data.cdc.gov/d/d2rk-yvas) | States, DC, Guam, Puerto Rico and the Virgin Islands | Yearly, 2011 to 2025. Vaping since 2016, frequent mental distress since 2019, and high blood pressure and cholesterol in odd years |
| [PLACES](https://data.cdc.gov/d/swc5-untb), 2025 release | Nation and counties | 2023, and 2022 for short sleep |

- BRFSS is a telephone survey of people aged 18 and over. It records what they say of themselves, so its obesity rate is lower than the one CDC finds when it measures people.
- CDC changed the method of BRFSS in 2011. Earlier years are not here, because they cannot be compared.
- A state can be missing in a year. In 2025 California, Mississippi and Nevada are. The tool names them.
- BRFSS has no national rate. For the United States the tool gives CDC's median of the 50 states and DC, which has no interval.
- PLACES estimates come from a model. CDC says not to use them to judge the effect of local programs or to follow a county over time, so only one release is here.
- Kentucky and Pennsylvania counties have no figures for 2023.
- A figure CDC withholds, because too few people answered or live there, is null with the reason. It is not zero.
- Children, health measured by examination (NHANES), cities, census tracts and ZIP codes are not covered, nor are the other questions of the two projects.

## Census files

The Census tools read public files and need no key.

| Source | Reach |
|---|---|
| Goods trade by country | From 1985. Totals only, with no products and no services |
| ACS 1-year | From 2021. Areas of 65,000 people or more |
| ACS 5-year | From the period 2017-2021. The nation, regions, states and counties |
| Population estimates | From 2020, for the nation, regions, divisions, states and counties. No cities, metro areas or Puerto Rico municipios |
| Small area estimates (SAIPE) | Poverty and median household income from 2005, for the nation, states and every county |
| County Business Patterns (CBP) | Jobs, payroll, pay per job and workplaces from 2018 to 2023, for every county and 19 broad industries. No Puerto Rico |
| Income report | The 12 tables of report P60-289, for 2025. Table 2 goes back to 1967 |
| Poverty report | Tables 1 to 18 of report P60-290, for 2025. The official rate goes back to 1959, the Supplemental Poverty Measure to 2009. States as 3-year averages |
| Health insurance report | The 8 tables of report P60-291, for 2025. The uninsured rate goes back to 2013 |

The official poverty rate, the Supplemental Poverty Measure and the ACS poverty rate are three measures. Every result of the poverty report says which one it is, and `check_answer` repeats it. The same goes for the uninsured: the report counts people without coverage for the whole year, the ACS those without it on the day of the interview.

`census_get_small_areas` reads the [Small Area Income and Poverty Estimates (SAIPE)](https://www.census.gov/programs-surveys/saipe.html), a fourth measure. They come from a model that joins the ACS with tax returns, SNAP records and other data, so every county has a figure for a single year. [Census recommends](https://www.census.gov/topics/income-poverty/guidance/surveys-programs.html) them for counties, the ACS for states and the official rate for the nation. `plan_query` follows that, and uses SAIPE for states only for the poverty of children, or in years before the ACS starts here.

- Each figure has a 90 percent confidence interval. Census gives [no general way](https://www.census.gov/programs-surveys/saipe/guidance/cautions.html) to test one county against another.
- Years before 2005 use another survey, and Census advises against comparing 2004 with 2005, so they are left out.
- Children under 5 are for states only. School districts, Puerto Rico and Kalawao County, Hawaii, are not covered.
- Connecticut has counties until 2021 and planning regions from 2022.
- The file of each year comes out in December or January. The server finds it by itself.

`census_get_county_business` reads [County Business Patterns](https://www.census.gov/programs-surveys/cbp.html), one file with all the counties of a year. Three things to know:

- It leaves out most government employees, the self-employed, railroads and farms, so its jobs are not total employment and do not match those of BLS.
- `pay_per_job` is the payroll of the year divided by the jobs of mid-March, computed by this server. A ranking by it leaves out counties with fewer than 10,000 jobs, or 1,000 in one industry, unless `min_jobs` says otherwise, and the result says how many were left out.
- Census changes each figure slightly to protect employers. The result carries its flag for how much: under 2 percent, 2 to 5, or more.

`census_search_datasets` and `census_search_variables` read the lists of the [Census data API](https://api.census.gov/data.html), which are open. The figures behind them need a key, so those two tools return definitions only.

Census publishes each new year of state population in December or January, and of counties in March. The server finds the newest files by itself.

Each September, when Census publishes the new reports, update the `REPORT_`, `POVERTY_` and `INSURANCE_` lines in `unitedstats/census/constants.py`.

### Census economic indicators

`census_search_indicators` and `census_get_indicators` read the [file Census publishes for each program](https://www.census.gov/econ_datasets/), with no key.

| Program | What it has | Reach |
|---|---|---|
| `MARTS` | Advance retail and food services sales, by kind of store | From 1992, monthly |
| `MRTS` | The same a month later, with more kinds of store, and inventories | From 1992, monthly |
| `RESCONST` | Building permits, housing starts, homes under construction and completed, for the nation and four regions | From 1959, monthly |
| `VIP` | Construction spending, private and public, by type | From 2002, monthly |
| `HV` | Homeownership and vacancy rates, and the number of homes, for the nation and four regions | From 1956, quarterly |

- A name such as `MARTS/44X72/SM/US/SA` holds Census's codes for the program, category, type of figure and place. It ends in `SA` if the series is seasonally adjusted and in `NSA` if it is not, so the two are never mixed.
- Adjusted housing and construction figures are annual rates: the month's pace kept up for a year. The units say so.
- Census revises the newest months in each release, so the archive below keeps a copy of each file when its data change.
- The files ask whoever uses them to name the U.S. Census Bureau and the program, and not to change the precision of the values.
- Census revises building permits a few days after the monthly release, so the newest figure can differ from the press release.
- State homeownership rates are not in these files. For a state, the plan uses the American Community Survey.

## New York Fed rates

The rates come from the [Markets Data API](https://markets.newyorkfed.org/static/docs/markets-api.html), which needs no key. The federal funds rate starts in July 2000, the overnight bank funding rate in March 2016, SOFR and the other repo rates in April 2018, and the SOFR averages and index in March 2020. The New York Fed only revises a rate on the day it publishes it, so the archive below does not keep them.

Its [Terms of Use](https://www.newyorkfed.org/privacy/termsofuse) allow redistribution with a notice and a copyright line. Every result carries both; keep them if you publish the data.

UnitedStats is not affiliated with the New York Fed. The New York Fed does not sanction, endorse, or recommend any products or services offered by UnitedStats.

SOFR and BGCR are calculated with data licensed to the New York Fed by DTCC Solutions LLC. DTCC Solutions, its affiliates and the third parties it obtained data from have no liability for the content of this material.

## Treasury data

The Treasury tools read the [Fiscal Data](https://fiscaldata.treasury.gov/) API, which needs no key and may be reused freely. Results are cached for one hour.

| Data | From |
|---|---|
| Debt by day | April 1993. The part held by the public, for every business day since April 2005 |
| Debt by fiscal year | 1789 |
| Receipts, outlays and deficit | October 2013 |
| Receipts by source and outlays by function | March 2015 |
| Average interest rates | January 2001 |
| Interest expense | May 2010 |

Each Monthly Treasury Statement revises earlier months. The tools use the newest statement that prints a period; `treasury_get_budget` also takes an older `statement`, so the archive below does not need copies.

## Federal awards

The tools read the [USAspending.gov API](https://api.usaspending.gov/docs/endpoints), which needs no key. Results are cached for six hours.

- Awards start in fiscal 2008. The API's search does not take earlier dates.
- Amounts are obligations: what agencies committed to pay, less what they cancelled. They are not outlays and do not match the federal budget.
- A place can be where the money is used or where the recipient is. In fiscal 2025 that was $125 million against $67 million for Ecuador (read on 2026-12-24).
- Medicare is recorded in a few states, such as Minnesota and North Dakota, so state totals are not what residents receive.
- Agencies are whole departments. The tools refuse a part of one, such as NIH, and say which department holds it.
- Defense contracts appear 90 days late.
- Flood insurance adds up to $1.3 trillion a year to "other" awards in fiscal 2009 to 2013.
- The tools give totals only. They do not name recipients.
- USAspending.gov keeps correcting past years, and the archive below does not keep its earlier figures.

The names of agencies, states and countries are in `unitedstats/usaspending/places.py`. The "Live USAspending check" workflow says when they change.

## FHFA house prices

The tools read the [master file](https://www.fhfa.gov/data/hpi/datasets) of the FHFA House Price Index®, which needs no key. FHFA replaces it once a month. Results are cached for six hours, or until the hour at which FHFA publishes.

| Index | Places | From | Seasonally adjusted |
|---|---|---|---|
| Purchase-only | US and census divisions (monthly and quarterly), states, the 100 largest metros, Puerto Rico | 1991 | Yes |
| All-transactions | US, census divisions, states, about 400 metros, Puerto Rico | 1975, later for many metros | No |
| Expanded-data | US, census divisions, states, about 400 metros | 1991 | Yes |

The index has no prices in dollars. FHFA's distress-free, nonmetropolitan, manufactured home, county, ZIP code and tract indexes are not covered.

This product uses FHFA data but is neither endorsed nor certified by FHFA.

## FDIC bank data

The tools read the [BankFind Suite API](https://api.fdic.gov/banks/docs/), which needs no key. The data are in the [public domain](https://archive.fdic.gov/Content%20and%20Copyright), and FDIC asks to be acknowledged. Amounts are in thousands of dollars, as FDIC publishes them. Results are cached for six hours.

| Data | From |
|---|---|
| Each bank by quarter, and all insured institutions by quarter | 1984 |
| Commercial banks by year, with branches | 1934 |
| Failures | 1934. Losses by year since 1986 |
| Deposits by branch, each June 30 | 1994 |

- Quarterly totals leave out the insured branches of foreign banks, as FDIC's Quarterly Banking Profile does.
- FDIC corrects past reports and the API has only the newest version. The archive below does not keep them.
- Credit unions are not in these data. They have [their own tools](#credit-unions).

## Credit unions

The `ncua_` tools read the [quarterly Call Report files](https://ncua.gov/analysis/credit-union-corporate-call-report-data/quarterly-data) of the National Credit Union Administration (NCUA), which need no key. NCUA lists them as a [U.S. government work](https://ncua.gov/data.json). The tools cover every quarter since 2008. NCUA publishes each one about two and a half months after it ends. Amounts are in dollars.

- The totals are those of federally insured credit unions, as in NCUA's [Quarterly Credit Union Data Summary](https://ncua.gov/files/publications/analysis/quarterly-data-summary-2026-Q3.pdf). The search also finds the others: 85 in the third quarter of 2026, all with a state charter.
- Net income adds up from January 1. The totals also give it at an annual rate, as NCUA's summaries do.
- NCUA does not update a file after it comes out, while its later summaries revise past quarters. For example, members in the third quarter of 2025 are 145.0 million in the file and 144.7 million in the summary published a year later.
- Up to the first quarter of 2022 a credit union counts in the state of its address, and since then in the state NCUA records for its charter. With this rule the files give the same state figures as NCUA's Quarterly U.S. Map Review.
- Loans to other credit unions are part of loans since the first quarter of 2022.
- Each quarter is a file of about 8 MB, so a call reads at most 20. Results are cached for a day.
- Corporate credit unions, branches, failures, delinquency and capital ratios are not covered. `reproduce_code` writes the totals, not the search.

## Home loans (HMDA)

`hmda_get_home_loans` reads the [HMDA Data Browser API](https://ffiec.cfpb.gov/documentation/api/data-browser/) of the Federal Financial Institutions Examination Council and the Consumer Financial Protection Bureau (CFPB). Lenders file these reports under the Home Mortgage Disclosure Act. The API needs no key. The data are in the [public domain](https://www.consumerfinance.gov/privacy/website-privacy-policy/), and the CFPB asks to be cited. Results are cached for six hours.

- Years start in 2018. Each comes out in June of the next one. Lenders can correct a year for three years, so the newest three are not final, and results say so.
- The denial rate is denied / (originated + approved but not accepted + denied), the definition in the [CFPB's reports](https://files.consumerfinance.gov/f/documents/cfpb_2023-mortgage-market-activity-and-trends_2024-12.pdf). It leaves out withdrawn and incomplete applications.
- Counts cover all home loans: second mortgages, home equity lines, rentals and apartment buildings too. The CFPB's reports often use a narrower group, so their denial rates differ: 9.4 percent for home purchases in 2023, and 15.0 here.
- The smallest lenders do not report. The number of loans that makes a lender report rose in 2020 and fell for 2023, which is part of the change between years.
- A gap between groups does not account for income, debt or credit score.
- One call splits the figures by one thing: loan purpose, loan type, race, ethnicity or sex. The API cannot cross two of them, such as race and purpose.
- The API is asked once per place and year, so a call takes up to 52 of them: every state for one year, or a few places over time.
- A metro area is given by its code, which `fhfa_search_places` finds. The largest are split into divisions. Connecticut has counties up to 2023 only.
- The API's site refuses requests from the scripts of `reproduce_code`. They read replies that you save from a browser, and list which ones.
- Not covered: interest rates, reasons for denial, single lenders, census tracts, income, loan amounts of denied applications (some reports have absurd ones) and years before 2018.

## Federal Reserve Board releases

`frb_search_series` and `frb_get_series` read the XML file the Board publishes with each release, with no key. The Board is retiring its [Data Download Program](https://www.federalreserve.gov/feeds/g19.html) on July 1, 2027 and names these files as a replacement, so UnitedStats does not use that program.

| Release | Data | Published |
|---|---|---|
| [G.17](https://www.federalreserve.gov/releases/g17/current/) | Industrial production, capacity utilization and vehicle assemblies | Monthly |
| [G.19](https://www.federalreserve.gov/releases/g19/current/) | Consumer credit, and rates on credit cards and loans | Monthly |
| [H.15](https://www.federalreserve.gov/releases/h15/) | Treasury yields, Treasury bills, prime rate, discount rate, federal funds and commercial paper. The 10-year yield starts in 1953 by month and in 1962 by day | Each business day |

- The first call for G.17 downloads about 9 MB, and for H.15 about 4 MB. Results are cached for six hours, or until the release is due.
- Series the Board stopped are left out: electric power use in G.17, and the H.15 rates that ended by 2016. Some of those, such as mortgage rates and Moody's bond yields, belong to other companies.
- The archive below does not keep H.15, because market rates are not revised.
- The Board's information is in the [public domain](https://www.federalreserve.gov/disclaimer.htm) and it asks to be cited as the source.

## Checking an answer

`check_answer` takes the user's question and each figure of a draft answer, with its period and its series. It reads the figures from the agency again and returns the wrong ones with a fix. A figure it cannot read comes back as not checked, never as confirmed. So does one that the question wants as first published, because the check reads only current figures, unless its `source` is `phillyfed`. For each confirmed figure it names the series and says what it could not compare.

| `source` | `series_id` |
|---|---|
| `bls` | The BLS ID: `LNS14000000`, or `ENU4820110010` for the jobs of Harris County, Texas |
| `census` | `acs1/B19013_001/Texas`, `acs5/B19013_001/Texas`, `trade/balance/Ecuador`, `population/births/Texas`, `saipe/poverty_rate/Harris County, Texas`, `report/1/Median income/All households`, `indicator/MARTS/44X72/SM/US/SA` |
| `nyfed` | `SOFR`, `EFFR/target_high` |
| `treasury` | `debt/total`, `budget/deficit`, `breakdown/outlays/Net Interest`, `rates/Treasury Bills`, `interest/total` |
| `fhfa` | `purchase-only/TX`, or `purchase-only-nsa/TX` if not seasonally adjusted |
| `frb` | The series name: `IP.B50001.S`, `RIFLGFCY10_N.B` |
| `dhs` | `permanent_residents/Ecuador`, `naturalizations/Ecuador`, `green-card-class/Refugees and asylees/Ecuador`, `encounters/southwest/Ecuador`, `refugee_arrivals/Syria`, `asylum_grants/Venezuela`, `removals/Mexico` |
| `cms` | `medicare/beneficiaries/Texas`, `medicare/medicare_advantage/Harris County, Texas`, `medicaid-updated/total/Texas`, `medicaid-preliminary/children/Texas` |
| `cdc` | `deaths/Texas`, `births/Texas`, `death-rate/Suicide`, `birth-rate/Teen Birth Rates/15-19 years`, `infant-mortality/Infant mortality`, `state-death-rate/Suicide/Texas`, `final-deaths/Cancer/Texas`, `life-expectancy/Texas/Female`, `health/obesity/Texas`, `county-health/obesity/Harris County, Texas` (`health-age-adjusted` and `county-health-age-adjusted` for those rates) |
| `fema` | `total_assistance/Texas` and `declarations/Texas/Hurricane`, by the year of the declaration; `disaster/4827/public_assistance` |
| `fdic` | `industry/net_income/United States`, `bank/628/assets`, `commercial/branches/Texas`, `failures/count/United States`, `deposits/Miami-Dade, Florida` |
| `ncua` | `credit_unions/United States`, `assets/Texas`, `members/5536` for the credit union with that charter number |
| `irs` | `income/wages/amount/Texas`, `migration/net_people/Texas`, `migration/net_people/Texas/California` |
| `phillyfed` | `payrolls/2026-11`, payroll jobs as the report published in that month gave them; `gdp-growth/2026-11`, GDP growth as it stood in the middle of that month |
| `fna` | `snap/persons/Texas`, `snap/benefits/United States`, `snap-costs/total_costs` |
| `bts` | `traffic_deaths`, `gasoline_price` and the other series of the tool; `air_passengers-adjusted` if seasonally adjusted |
| `usdm` | `area_percent/D1/Texas` for D1 or worse, `area_percent/D1-only/Texas` for D1 alone, `people/D1/US`, by the date of the map |
| `hmda` | `originated/Texas`, `denial_rate/United States`, `denial_rate/race/Asian/Texas` |
| `epa` | `aqi/days_over_100/Houston, TX`, `aqi/median_aqi/Harris County, Texas` |
| `nces` | `scores/reading/4/average_score/Texas`; `change/reading/4/average_score/2019/Texas`, the change from 2019 to the year in `period` |
| `bjs` | `redesigned/rate/Robbery` for the report for 2025, `victimization/rate/Robbery` for those up to 2024, `violent-crime/all`, `victimization-by/age/Total violent crime/18-24` |
| `usaspending` | `total/all`, `contracts/agency/NASA`, `total/country/Ecuador`, `grants/recipient-state/Texas` |

It also checks the change in a figure from the period before or from a year earlier. It does not check rankings, or shares and sums that no tool gives.

For the result of a `calc_` tool, `calculation` takes the place of `source` and `series_id`: it holds the tool's name and arguments. `check_answer` runs the calculation again and compares the figure, its unit and its margin of error. It also says when the answer gives the published figure in place of the calculated one. It does not look for newer periods of a calculation.

## Calculations

The `calc_` tools read their inputs from the agencies again, so no number is copied by hand. Each result has the formula and a citation for every input. `calc_difference_test` is the exception: it takes the numbers you give it.

| Tool | Formula | Limits |
|---|---|---|
| `calc_acs_total` | The Census Bureau's, from [chapter 8 of its ACS handbook](https://www.census.gov/content/dam/Census/library/publications/2018/acs/acs_general_handbook_2018_ch08.pdf). Of several estimates of zero, only the largest margin counts | Refuses medians and averages, places of different levels, and a line together with its own parts |
| `calc_real_values` | Figure × index of the chosen period / index of its own period, with the CPI-U or the chained C-CPI-U | Dollar figures, house price indexes and employment cost indexes only |
| `calc_per_person` | Total / population on July 1 of the same year | From 2020. Refuses averages, rates and indexes |

- An amount for a year uses the average index of its months. An amount on a date, such as the debt, uses the index of that month.
- A monthly figure adjusted for season uses the adjusted CPI-U, as BLS does in [Real Earnings](https://www.bls.gov/news.release/realer.tn.htm). The others use the one not adjusted.
- BLS has no index for October 2025. Averages leave it out, [as BLS's own do](https://www.bls.gov/cpi/additional-resources/2025-federal-government-shutdown-impact-cpi-faq.htm), and a figure for that month alone cannot be adjusted.
- Series are written as in the table of `check_answer` above.
- `reproduce_code` writes scripts that read every input again and repeat the calculation. For `calc_real_values` and `calc_per_person` it covers BLS, Census (`acs1`, `acs5`, `trade`, `population`), Treasury (`debt`, `budget`, `interest`), FHFA and USAspending. The scripts need the periods of the result, not `latest`, and an amount per person also needs its `population_vintage`, passed as `vintage`.

## Immigration data

The DHS tools read published pages and files and need no key.

| Data | Source | Reach |
|---|---|---|
| Green cards and naturalizations by country of birth | [Yearbook of Immigration Statistics](https://ohss.dhs.gov/topics/immigration/yearbook/2024) | Fiscal 2015 to 2024 |
| Green cards by class of admission | Same | Fiscal 2024 |
| Border encounters by citizenship | [CBP Nationwide Encounters](https://www.cbp.gov/document/stats/nationwide-encounters) | From fiscal 2021, by month. CBP names 21 citizenships and groups the rest |
| Refugee arrivals | Yearbook, 2024 edition | Totals from fiscal 1980, nationalities 2015 to 2024 |
| People granted asylum, affirmatively and defensively | Yearbook, 2024 edition | Totals from fiscal 1990, nationalities 2015 to 2024 |
| Removals, returns and Title 42 expulsions | [Yearbook, 2023 edition](https://ohss.dhs.gov/topics/immigration/yearbook/2023), the last with these tables | Totals from fiscal 1892, nationalities 2014 to 2023 |
| The same by month, and for years after 2023, preliminary | [Key metrics on repatriations](https://ohss.dhs.gov/khsm/dhs-repatriations) | October 2009 to November 2024, with every nationality |

- DHS rounds the yearbook figures to the nearest 10.
- CBP's file for fiscal 2020 is in a folder that its [robots.txt](https://www.cbp.gov/robots.txt) closes to programs, so UnitedStats does not read it.
- Each figure of refugees, asylum, removals and returns comes with DHS's definition. "Deportation" is not a category there: it usually means removals, which are based on an order. Returns are not.
- Removals and returns count events, not people. Counts that ICE and CBP publish differ from them.
- Administrative returns include withdrawals at ports of entry only in fiscal 2018 to 2023, so those years do not compare with the others.
- The key metrics and the yearbook were counted at different dates. For fiscal 2023 the first have 177,540 removals and the second 183,360. The tools use the yearbook for the years it has.
- The newest key metrics, read in December 2026, end in November 2024. DHS says that its [monthly tables](https://ohss.dhs.gov/topics/immigration/immigration-enforcement/monthly-tables), which have the same totals, are delayed while under review.
- Not covered: asylum applications and pending cases, removals by criminal record, ICE arrests and detention, visas, and the unauthorized population, which DHS estimates in reports without a table to read.

When DHS publishes a new yearbook, update `EDITION` and the table numbers in `unitedstats/dhs/constants.py`. DHS renumbers its tables, so check each one. Those of refugees, asylum, removals and returns are in `unitedstats/dhs/flow_tables.py`, with `PROTECTION_EDITION` and `REMOVALS_EDITION`.

UnitedStats is not affiliated with or endorsed by DHS or CBP.

## FEMA disasters

The tools join two [OpenFEMA](https://www.fema.gov/about/openfema) datasets, which need no key: Disaster Declarations and Disaster Summaries, both `FEMA Web`, version 1. Results are cached for six hours.

| Data | Complete from |
|---|---|
| Major disasters and emergencies declared, by state and type of incident | 1953 |
| Public Assistance and Hazard Mitigation, obligated | 1999 |
| Individual Assistance, approved | 2003 |

- Amounts are totals to date for the disasters declared in each year, not what was spent in it.
- Flood insurance, SBA loans and the aid of other agencies are not covered, nor are figures by county.
- The [OpenFEMA terms](https://www.fema.gov/about/openfema/terms-conditions) bind whoever uses the API. They allow statistics and reporting, and ask users to indemnify FEMA and to destroy their copies if it requests so. The archive below therefore keeps none.

This product uses the Federal Emergency Management Agency's OpenFEMA API, but is not endorsed by FEMA. The Federal Government or FEMA cannot vouch for the data or analyses derived from these data after the data have been retrieved from the Agency's website(s).

## IRS tax return statistics

The tools read the files of the IRS's Statistics of Income, which need no key. The server finds the newest year by itself. Results are cached for six hours.

| File | Years | Latest published |
|---|---|---|
| [Historic Table 2](https://www.irs.gov/statistics/soi-tax-stats-historic-table-2): income and tax by state and size of income | Tax years 2014 to 2023 | August 2026 |
| [Migration data](https://www.irs.gov/statistics/soi-tax-stats-migration-data): moves between states | 2011-2012 to 2023-2024 | November 2026 |

- Both count tax returns. People who do not file are missing, and movers count only if they filed in both years.
- The migration counts from 2011-2012 to 2017-2018 jump in ways that real moves do not explain, and [a study](https://doi.org/10.1007/s11113-021-09663-6) advises against using them. Results with those years carry a warning.
- The IRS withholds flows between two states with fewer than 10 returns. The tools give those as null.
- Moves between counties, income by county or ZIP code, and earlier years are not covered.
- Each year has its own address, so the archive below does not keep these files.
- The IRS states no licence for the files. They are works of the U.S. government, with no copyright in the United States.

UnitedStats is not affiliated with or endorsed by the IRS, and does not give tax advice.

## USDA food and farm data

The `ers_` tools read files the [Economic Research Service](https://www.ers.usda.gov/data-products/) publishes, with no key. They are in the public domain, and [USDA asks to be credited](https://www.usda.gov/policies-and-links). Results are cached for six hours.

| Data | From | Updated |
|---|---|---|
| Food price changes and forecasts | 1974; forecasts for this year and next | Monthly |
| Forecasts made each month | 2003 | Monthly |
| Farm income, sales, costs, assets and debt | 1910 for the nation; for states, 1924 for sales and 1949 for income | February, September and December |
| Food insecurity | 2001 for the nation, 2006-2008 for states | Ended: 2024 is the last year |

- Food price forecasts dated before 2023 are what today's method would have given, not what ERS published then. Results say so.
- National farm figures after the last year with state figures are forecasts, and are marked.
- [USDA ended the food security report](https://www.fna.usda.gov/newsroom/usda-0219.25) in September 2025.
- The archive below does not keep these files. ERS keeps its own past farm releases and food price forecasts on its pages.
- Not covered: harvests and numbers of farms, which another USDA agency publishes.

## SNAP (food stamps)

The `fna_` tools read the [SNAP data tables](https://www.fna.usda.gov/pd/supplemental-nutrition-assistance-program-snap) of the Food and Nutrition Administration, formerly the Food and Nutrition Service (FNS). They need no key, are in the public domain, and USDA asks to be credited. Results are cached for six hours.

| Data | From | Updated |
|---|---|---|
| People, households and benefits, by month or fiscal year, for the nation, the states, the District of Columbia, Guam and the Virgin Islands | October 1988 | Monthly, about three months later |
| Benefits, other costs and total cost, for the nation | Fiscal 1969 | Yearly |

- A fiscal year's people are the average of its months. Its benefits are the total.
- The monthly file leaves out Pandemic EBT. Another table on the same page includes more, and has 48.2 million people for fiscal 2023, not 42.2 million.
- January and February 2019 are distorted by the government shutdown, and so is the average for fiscal 2019. Results say so.
- For fiscal 2020 to 2022 the monthly file has 0.3 to 0.8 percent more in benefits than USDA's annual summary. Results say so.
- Puerto Rico, American Samoa and the Northern Mariana Islands have a separate grant and are not in the file.
- USDA revises the newest months. The archive below does not keep these files, so an earlier version of a figure is not available.

## Transport

`bts_get_transport` reads two datasets of the Bureau of Transportation Statistics: [Monthly Transportation Statistics](https://data.bts.gov/d/crem-w557) and the one of its [Transportation Services Index](https://data.bts.gov/d/bw6n-ddqk). They need no key and are marked as public domain. Results are cached for six hours. BTS collects many of these figures from other agencies, and results name them.

| Data | Made by | From | Seasonally adjusted |
|---|---|---|---|
| Airline passengers: all, domestic, international | BTS | 2000 | Both |
| Vehicle miles on all roads | Federal Highway Administration | 2000 | Both |
| Transportation Services Index for freight and passengers | BTS | 2000 | Only adjusted |
| Flights on time | BTS | 2018 | No |
| Transit trips: all, rail, bus | Federal Transit Administration | 2002 | No |
| Traffic deaths by quarter | National Highway Traffic Safety Administration (NHTSA) | 2008 | No |
| Traffic deaths per 100 million vehicle miles by quarter | NHTSA | 2013 | No |
| Regular gasoline and on-highway diesel prices | Energy Information Administration | 1990 and 1994 | No |

- All figures are national.
- NHTSA's figures for the two newest years are projections, and BTS adds them late. In December 2026 it had no deaths for the second quarter of 2025, so there is no total for 2025. Results say so and link to [NHTSA's report](https://rosap.ntl.bts.gov/view/dot/94374), which has it.
- BTS listed April 2023 twice, with two numbers of deaths. The tool gives the one in NHTSA's report. For any other month listed twice with different values it gives none, and says so.
- Transit trips are 0.2 to 0.4 percent below the Federal Transit Administration's own file, which is revised first.
- If BTS stops updating a series, results say that its newest figure is not current.
- Not covered: traffic deaths by state or cause, single airports, airlines or transit systems, and other columns of the first dataset. Truck tonnage and rail carloads belong to private associations, some columns have no stated source, and others have missing months.

## School test scores

The `nces_` tools read the [NAEP Data Service](https://www.nationsreportcard.gov/api_documentation.aspx) of the National Center for Education Statistics (NCES). NAEP, the National Assessment of Educational Progress, is also called the Nation's Report Card. The service needs no key. The data are in the public domain, and NCES asks to be [cited](https://www.nationsreportcard.gov/faq.aspx) with the year and name of the assessment. NCES also asks not to keep results in databases, because they can change, so they are cached for six hours only.

| Data | Grades | From |
|---|---|---|
| Average score, and percent of students below Basic, at or above Basic, at or above Proficient, and at Advanced, for the nation | 4, 8 and 12 | 1990 for mathematics and 1992 for reading; 2005 for mathematics in grade 12 |
| The same for the states, the District of Columbia and the schools of the Department of Defense (DoDEA) | 4 and 8 | The 1990s, for those that took part; all since 2003 |
| The same for Puerto Rico, mathematics only | 4 and 8 | 2003 |

- NAEP tests samples of students, usually every two years. Each result has its standard error, and each change or difference has NCES's own test at the 5 percent level.
- NCES tests a change, or a state against the nation, on its own. When it sets one state against all the others it corrects for the number of pairs, which is stricter. `nces_compare_states` does the same.
- Each subject and grade has its own scale: 0 to 500, or 0 to 300 for mathematics in grade 12. Scores are not comparable between them.
- States are public schools only. `National public` is the figure to set them against. `United States` includes private schools.
- Until 1996 the tests gave no accommodations to students with disabilities or learning English. From 1996 to 2000 some years have both versions. Rows say which one they are.
- NCES prints whole numbers, rounded from more decimals than it shows. `published_as` has that number.
- A place that did not take part, a figure below NCES's reporting standards and one that rounds to zero are each marked as such, never given as zero.
- Not covered: other subjects, student groups such as sex, race or income, school districts, percentiles, the long-term trend tests, and states in grade 12. School enrollment and graduation rates are not covered either.

## Medicare, Medicaid and CHIP enrollment

The `cms_` tools read two datasets of the [Centers for Medicare & Medicaid Services](https://www.cms.gov/), with no key. They are [works of the U.S. government](https://www.usa.gov/government-works), in the public domain. Results are cached for six hours.

| Data | From | Updated |
|---|---|---|
| [Medicare Monthly Enrollment](https://data.cms.gov/summary-statistics-on-beneficiary-enrollment/medicare-and-medicaid-reports/medicare-monthly-enrollment), for the nation, states and counties | 2013, by month and by year | Monthly |
| [State Medicaid and CHIP enrollment](https://data.medicaid.gov/dataset/6165f45b-ca93-5bb5-9d06-db29c692a360), for the 50 states and DC | June 2017 by month, and the average of July to September 2013 | Monthly |

- Never add Medicare to Medicaid. Over 12 million people are in both, and are counted in each. `dual_eligible` gives them.
- A year of Medicare is the average of its months. CMS hides counts of 1 to 10 people, and the tools give those as null.
- CMS publishes no national total of Medicaid in the file, so the tool adds up the 50 states and DC. When a state gave no figure, a warning names it.
- Each Medicaid month has a preliminary report and, a month later, an updated one, usually higher. The two are not comparable, so the tool marks each row and warns where they meet.
- Some states changed what they count, such as California in March 2026. Results that include the change say so.
- Census's survey, in `census_get_report_table` and `census_get_acs`, asks people about their coverage. Its figures differ from these counts.
- Not covered: spending, applications, eligibility decisions, renewals, enrollment by plan, the Marketplaces, Medicaid by county or in the territories, and enrollment by race, sex or age group.
- Both datasets keep one address as they are updated, and the archive below does not keep them.

UnitedStats is not affiliated with or endorsed by CMS.

## Crime

The `bjs_` tools read the tables of the [Bureau of Justice Statistics](https://bjs.ojp.gov/) (BJS) on the National Crime Victimization Survey, which asks households about the crimes they suffered. They need no key, are in the public domain, and the Department of Justice asks to be cited. Results are cached for six hours.

| Report | Years | Data |
|---|---|---|
| [Preliminary estimates for 2025](https://bjs.ojp.gov/library/publications/preliminary-victimization-estimates-ncvs-2025) | 2024 and 2025 | Number and rate by kind of crime |
| [Criminal Victimization](https://bjs.ojp.gov/library/publications/criminal-victimization-2024), 2021 to 2024 | The five years up to each, so 2017 to 2024 | Number and rate by kind of crime; for the last two years, the share reported to police and rates by group of victims |
| The same, for 2024 | 1993 to 2024 | Rate of violent crime, and of the part reported to police |

- The rates, the standard errors and the tests of each change are the ones BJS publishes. UnitedStats only multiplies the standard error by 1.96, as BJS does, for a margin of error at the 95 percent level. BJS tests each year against the last one of the report, and publishes no test between other years or between groups.
- The survey was redesigned, and the new questionnaire finds more crime: 28.7 violent victimizations per 1,000 persons in 2024, against 23.3 with the earlier one. BJS says the two are not comparable, so results never join them.
- The survey leaves out homicide, children under 12 and crimes against businesses, and counts crimes that nobody reported to police. FBI figures count crimes known to police.
- BJS gives no figure for 2006.
- BJS also has an API with the answers of each household. It is not used: its `robots.txt` closes it to programs that fetch for the users of AI assistants.
- A new report is added by hand, because its tables can change. The live check fails when the final report for 2025, due in 2027, comes out.
- Not covered: crime by state or city, FBI counts, hate crimes, identity theft, police and prisons. Homicides are in the CDC data.

## NOAA climate

The tools read the monthly files of the [U.S. Climate Divisional Database](https://www.ncei.noaa.gov/metadata/geoportal/rest/metadata/item/gov.noaa.ncdc:C00005/html) (NClimDiv), which are in the public domain and need no key. NOAA replaces them once a month and revises the two newest years.

| Places | From | Normal |
|---|---|---|
| The 48 contiguous states together, each state, nine climate regions, counties and the District of Columbia | 1895 | 1901-2000 |
| Alaska and its boroughs | 1925 | 1925-2000 |
| Hawaii and its counties | 1991 | 1991-2020 |

- NOAA publishes the months. UnitedStats adds them up into seasons and years, and computes normals, departures and ranks. The live check compares them with NOAA's own report.
- A county file has 40 MB, so the first question about counties takes some seconds. Results are cached for six hours.
- County names come from Census's list for 2020, with the eight former counties of Connecticut, because NOAA uses those.
- Cities, stations, daily weather and snowfall are not covered. Drought has [its own tools](#us-drought-monitor).

## U.S. Drought Monitor

The tools read the [web service](https://droughtmonitor.unl.edu/DmData/DataDownload/WebServiceInfo.aspx) of the Drought Monitor, which needs no key. The map is made by a university center, the USDA, NOAA and NASA together. Its [terms](https://droughtmonitor.unl.edu/About/Permission.aspx) allow any use if the authors are credited in their own words, and every result carries those words. Keep them if you publish the data.

- There is one map a week since 4 January 2000. It is dated on a Tuesday, comes out that Thursday, and is not revised later.
- "In drought" means D1 or worse. D0 is abnormally dry, not in drought. The names of the values say which it is: `d1_or_worse` is D1 to D4 together, and `d1_only` is moderate drought alone.
- `US` is the 50 states, D.C. and Puerto Rico. `lower 48` is the contiguous states with D.C., which the news often reports. On 22 December 2026 they had 27.15% and 32.44% in drought.
- The worst week of each year is chosen by UnitedStats: the week with the largest share at D1 or worse.
- Numbers of people are the authors' rough estimates. They spread people evenly over each county and use the 2010 census.
- The authors do not recommend the map for local conditions, so results for counties say so.
- The severity index (DSCI), square miles, river basins, climate divisions, tribal areas, the map images and drought forecasts are not covered. Of the territories, only Puerto Rico has figures here.

## EPA air quality

The `epa_` tools read the [yearly files of the air quality index](https://aqs.epa.gov/aqsweb/airdata/download_files.html) (AQI) of the Environmental Protection Agency, which need no key and are in the public domain. They start in 1980 and have some 1,000 counties and 500 metro areas. EPA replaces them twice a year. Results are cached for a day.

- Each day's index is that of the highest monitor and pollutant of the place. It is not an average of what residents breathe.
- Places without monitors are absent. That does not mean that their air is clean.
- The days with data differ between places. The ranking leaves out those with less than three quarters of the days of the fullest one.
- The newest year is incomplete until the file made after May 1 of the next. The tools give it only if asked, and say so.
- EPA applies today's index to every year, so past figures differ from those published at the time. The network of PM2.5 monitors was set up from 1999 to 2001, and earlier years rest on other pollutants. Since 2021 the index leaves out sulfur dioxide.
- EPA's [AirData](https://rconnect-public.epa.gov/AirData/) web tool leaves out days with incomplete readings, so some of its counts of days differ from the files by a few days.
- Not covered: concentrations of each pollutant, daily figures, forecasts, emissions, and figures for a state or the nation.
- The archive below does not keep these files.

UnitedStats is not affiliated with or endorsed by EPA.

## Past versions of figures

Agencies replace old figures when they revise them. The `Archive` workflow downloads the files listed in `unitedstats/archive/files.py` twice a day and keeps a dated copy of each one that changed. The copies are attached to one GitHub release per year (`archive-2026`), and the index is `index.json` on the `archive` branch. The server reads both with no account.

- The archive starts with its first copy. It cannot answer for earlier dates, and `us_get_vintage` says so.
- BLS blocks automated downloads of its files from cloud machines, so the BLS copy is the API's reply for the headline series, with ten years of data.
- If a file fails to download or its layout changes, the workflow run fails. The other files are still kept.

To repeat the figures of a paper after the agency revises them, pass `as_of` to `reproduce_code`, with a date such as `2026-12-23`. The script then downloads the copy that was current that day, compares its checksum, and gives the same figures every time. It needs neither this server nor a key.

- It works for `bls_get_series` and `bls_get_latest` (headline series), `census_get_trade`, `census_get_indicators`, the two FHFA price tools, `frb_get_series` (G.17 and G.19), the two NOAA tools (states, average temperature and precipitation), and `calc_real_values` with any of BLS, Census trade and FHFA.
- Anything else is refused with the reason, so a script never mixes a dated copy with current figures.
- It needs the public copies on GitHub, so it is off when `UNITEDSTATS_ARCHIVE_DIR` is set.

To keep copies in your own folder, run `uv run python -m unitedstats.archive.collect FOLDER` and set `UNITEDSTATS_ARCHIVE_DIR` to that folder.

### Payroll jobs since 1964

`phillyfed_get_payroll_revisions` reads one file of the [Real-Time Data Set for Macroeconomists](https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/employ) of the Philadelphia Fed, which needs no key. It has national payroll jobs, seasonally adjusted, as every jobs report since December 1964 gave them.

- The Philadelphia Fed adds each report at the end of its month. Until then the newest one is missing, and the result says where the file ends.
- The file has the month of each report and not the day.
- A change takes both months from the same report, as BLS does. Subtracting the first figures of two months gives another number.
- A month without a jobs report, such as October 2025, is not counted as a release.
- The [terms](https://www.philadelphiafed.org/about-us/privacy-notice) allow informational, educational and research use only. Every result carries them.
- UnitedStats is not affiliated with or endorsed by the Philadelphia Fed.

### GDP growth since 1965

`phillyfed_get_gdp_revisions` reads the [file for real GDP](https://www.philadelphiafed.org/surveys-and-data/real-time-data-research/routput) of the same data set, under the same terms. It gives growth from the quarter before, at an annual rate, in BEA's first (advance), second and third estimates and in the newest version.

- It has past estimates only. It is not a source of current GDP: BEA may have published since the file was updated, and `plan_query` still lists current GDP as not covered.
- Each version is what stood in the middle of a month, before BEA's release at the end of it. The advance estimate for the third quarter is the version of mid-November.
- After a government shutdown BEA publishes late, so a quarter has no first, second and third estimate. The result says so and gives the month of each version.
- Levels are in the prices of the base year of their time. Compare growth between versions, not levels.
- Until November 1991 the figures are for gross national product (GNP), BEA's headline measure then.

## Release calendar

`us_get_release_calendar` reads the calendars of BEA and of the Census economic indicators as they stand, with no key. BLS refuses cloud machines on its website, so its dates are a copy, in `unitedstats/calendar/dates.py`, with those of the Federal Reserve. Every answer with a copied date says so.

Each November, copy the next year there from the [BLS](https://www.bls.gov/schedule/), [FOMC](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) and OMB ("Principal Federal Economic Indicators") schedules, and update the OMB address in that file. The "Live calendar check" workflow runs every month, compares the copy with the OMB schedule, and fails once less than two months are left.

## Definitions and methods

`us_search_docs` searches the text of these documents. The `Documents` workflow reads them every Monday and keeps the text in `library.json.gz` on the `docs` branch, where the server finds it with no account.

| Agency | Documents |
|---|---|
| Census Bureau | ACS subject definitions and accuracy of the data, CPS subject definitions, population estimates methods, foreign trade definitions |
| Bureau of Economic Analysis | Glossary, and the 14 chapters of the NIPA Handbook on the national accounts |
| Federal Reserve Board | Methods of industrial production (G.17) and consumer credit (G.19) |
| FHFA | House price index questions and answers |

- BLS refuses cloud machines on its website, so its Handbook of Methods is not copied. The search names the chapter to open.
- Each document is listed in `unitedstats/docs/documents.py`. Three Census addresses have the year in them. Update the ACS ones each September and the population one each December.
- If a document fails, the workflow run fails and the text of the last run stays.

To build the library yourself, run `uv run python -m unitedstats.docs.collect library.json.gz` and set `UNITEDSTATS_DOCS_FILE` to that file.

## Adding an agency

Each agency is a folder like `unitedstats/bls/`: `client.py` fetches and checks, `schemas.py` defines the results, `tools.py` holds the tools and `scripts.py` writes the code for `reproduce_code`. Then:

1. Add the tools to `unitedstats/server.py`, with the everyday words for them in each docstring. `search_tools` matches on those words.
2. Add the script builders to `BUILDERS` in `unitedstats/reproduce/tools.py`.
3. Write a reader that returns its series in the shape `Reading` in `unitedstats/answer_check/schemas.py`, as `unitedstats/frb/checks.py` does, and add it to `READERS` in `unitedstats/answer_check/tools.py`. Say how its series are written in `SERIES_IDS`, and add one of each kind to `scripts/live_check_answers.py`. Until then `check_answer` lists the agency's figures as not checked.
4. Add its topics to `unitedstats/planner/topics.py`, any everyday words for them to `wording.py`, and remove them from `NOT_COVERED` there. Add their Spanish words to `unitedstats/planner/spanish.py` and a question to `tests/test_spanish.py`, which fails until each topic has one.
5. If it publishes files that get revised, describe them in an `archive.py` like `unitedstats/bls/archive.py` and add them to `unitedstats/archive/files.py`. Let its script builders take `pins`, as `unitedstats/fhfa/scripts.py` does, and add a case to `scripts/live_check_copies.py`; `tests/test_pins.py` fails until each file has one.
6. Add its glossary and methods to `unitedstats/docs/documents.py`, with a question in `scripts/live_check_docs.py`.
7. In `benchmark/questions.py`, replace `waiting_for` with `compute` in the checks the agency can now answer.
8. Describe it in English and Spanish in `site/content.toml`, for the website. Its tools and its `NOTICE` appear there by themselves.

Every result with figures carries a `Provenance` block and a citation. Searches, which only name series, places or datasets, need not. The weekly workflow runs every `scripts/live_check*.py`, so a new one needs no other setup. Errors are raised, never returned.

Checks: `uv run ruff check . && uv run ruff format --check . && uv run mypy unitedstats && uv run pytest -n auto`. The R scripts are tested only where R, dplyr, httr2, jsonlite, readxl and xml2 are installed.

## Benchmark questions

`benchmark/questions.py` holds the first ten questions, whose answers were read on the agencies' own pages, each with the usual wrong answer. The command below asks `plan_query` each one, runs the planned calls, and compares the figures. It needs no key and no AI model, so it tests the server's data and warnings, not what a model writes with them.

```bash
uv run python -m benchmark                # saved replies, no network
uv run python -m benchmark --live FILE    # asks the four BLS questions now, saves BLS's replies in FILE
```

| Result | Meaning |
|---|---|
| PASS | The server's data gives the known answer |
| FAIL | It does not, or a warning is missing |
| REVISED | The live figure differs by no more than a revision could explain, after a date on which the agency announced one |
| PENDING | The server has no data for it yet |

`benchmark/wide.py` adds questions 11 to 66, over every agency the server reads, worded as a person would ask them. Each one is judged on two things: the plan (does `plan_query` name the right tool, give the warning, or say it has no data?) and the figures. If the plan's own calls do not return a figure, the run asks the right tool directly, so a bad plan is not mistaken for a wrong figure.

```bash
uv run python -m benchmark --wide plan    # only the plans, no network
uv run python -m benchmark --wide live    # the figures too, from every agency now
```

The `Live benchmark` workflow runs the second one and shows the table on its run page. It stops with an error if a figure is wrong or a tool does not answer. The plans known to fail are listed in `tests/test_benchmark.py`.

`benchmark/fresh.py` holds more questions that judge only the plan. There were 120 of them, written before any of them was run, because a question used to correct `plan_query` no longer says how it does with a new one. The first 60 scored 42 and were then corrected against. The other 60, never seen before those corrections, scored 37 after them and 33 on the code before them. So `plan_query` was changed to go to the nearest topic, and to say that it is a guess, when it recognizes no phrase. Another 60 new questions scored 43 with that and 35 on the code before it, so about three in ten new wordings were still missed. Some of those misses were then corrected as well. Once seen, the questions only guard against going back, so the file keeps one for each tool and language. To measure it again, write new questions.

CI runs the saved version of the first ten, and the plans of the rest, in `tests/test_benchmark.py`. The saved replies are from December 2026 and stay fixed, so the answers do not move when an agency revises them.

## Website

`site/pages/` holds the text in English and Spanish, and `site/layout.html` what every page shares. The logo is `unitedstats/logo.svg`, which the server also sends to its clients. The tools, counts and benchmark results come from the code, so they follow it.

```bash
uv run python -m scripts.build_site      # writes build/site, no network
```

The charts use answers saved in `site/examples/`, from the calls in `site/examples.toml`. The `Website examples` workflow runs those calls against the agencies again. If a new answer contradicts a sentence on the page, the build stops and says which one.

The `Website` workflow publishes it on GitHub Pages after CI passes on `main`.

## Independence

UnitedStats is an independent project developed by Daniel Sánchez at Laboratorio LIDE. It is not affiliated with or endorsed by any US government agency.

## Licence

The code is under the [MIT licence](LICENSE). Parts of it come from [MapleStats](https://github.com/dsanchezp18/maplestats-mcp), copyright 2026 Daniel Sánchez Pazmiño, also MIT. The data keeps each agency's own terms, which every result states.
