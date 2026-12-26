"""Tables of three BJS reports, cut from the real files of 2026-12-25.

Some rows and long notes are left out, and so are the lines with names and e-mails.
"""

import csv
import io
import zipfile

from openpyxl import Workbook

# Name of the file -> its rows, as in the CSV. Those of 2025 are Excel workbooks.
TABLES = {}
TABLES["cv24t01"] = """\
Bureau of Justice Statistics,,,,,,,,,,,,,,,,,,,,,,
Filename: cv24t01.csv,,,,,,,,,,,,,,,,,,,,,,
"Table 1. Number and rate of violent victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,,,,,,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024",,,,,,,,,,,,,,,,,,,,,,
Date of version: 9/29/25,,,,,,,,,,,,,,,,,,,,,,
,,,,,,,,,,,,,,,,,,,,,,
"Table 1. Number and rate of violent victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,,,,,,,,
,,,2020,,,,,2021,,,,,2022,,,,2023,,,,2024*,
Type of violent crime,,,Number,,"Rate per 1,000/a",,,Number,,"Rate per 1,000/a",,,Number,"Rate per 1,000/a",,,Number,"Rate per 1,000/a",,,Number,"Rate per 1,000/a"
Total violent crime/b,,,"4,558,150", †,16.4, †,,"4,598,310", †,16.5, †,,"6,624,950",23.5,,,"6,419,060",22.5,,,"6,671,640",23.3
,Rape/sexual assault/c,,"319,950", †,1.2, †,,"324,500", †,1.2, †,,"531,810",1.9,,,"481,020",1.7,,,"560,890",2
,Robbery,,"437,260", †,1.6, ‡,,"464,280",,1.7,,,"694,860",2.5,,,"731,620",2.6,,,"642,150",2.2
,Assault,,"3,800,950", †,13.7, †,,"3,809,530", †,13.6, †,,"5,398,290",19.1,,,"5,206,430",18.3,,,"5,468,600",19.1
,,Aggravated assault,"812,180", †,2.9, †,,"766,330", †,2.7, †,,"1,540,110",5.5,,,"1,273,200",4.5,,,"1,341,950",4.7
,,Simple assault,"2,988,770", †,10.7, †,,"3,043,190", †,10.9, †,,"3,858,180",13.7,,,"3,933,230",13.8,,,"4,126,640",14.4
Violent crime excluding simple assault/d,,,"1,569,390", †,5.6, †,,"1,555,110", †,5.6, †,,"2,766,770",9.8,,,"2,485,830",8.7,,,"2,544,990",8.9
Selected characteristics of violent crime/e,,,,,,,,,,,,,,,,,,,,,,
,Domestic violence/f,,"856,750",,3.1,,,"910,880",,3.3,,,"1,370,440",4.9,,,"1,165,890",4.1,,,"1,110,040",3.9
,,Intimate partner violence/g,"484,830", ‡,1.7, ‡,,"473,730", †,1.7, †,,"951,930",3.4,,,"629,820",2.2,,,"782,900",2.7
,Stranger violence,,"1,973,200", †,7.1, †,,"2,056,150", †,7.4, †,,"2,994,270",10.6,,,"3,233,400",11.4,,,"3,091,500",10.8
,Violent crime with an injury,,"1,160,920",,4.2,,,"975,340",,3.5,,,"1,412,290",5, ‡,,"1,312,760",4.6,,,"1,145,260",4
,Violent crime with a weapon,,"938,740", †,3.4, †,,"895,560", †,3.2, †,,"1,798,150",6.4,,,"1,505,690",5.3,,,"1,542,210",5.4
Note: Details may not sum to totals due to rounding.,,,,,,,,,,,,,,,,,,,,,,
*Comparison year.,,,,,,,,,,,,,,,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,,,,,,,,,,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,,,,,,,,,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024.",,,,,,,,,,,,,,,,,,,,,,
"""
TABLES["cv24at02"] = """\
Bureau of Justice Statistics,,,,,,,,,,,,,,,,
Filename: cv24at02.csv,,,,,,,,,,,,,,,,
"Appendix table 2. Standard errors for table 1: Number and rate of violent victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024",,,,,,,,,,,,,,,,
Date of version: 9/29/25,,,,,,,,,,,,,,,,
,,,,,,,,,,,,,,,,
"Appendix table 2. Standard errors for table 1: Number and rate of violent victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,,
,,,2020,,,2021,,,2022,,,2023,,,2024,
Type of violent crime,,,Number,"Rate per 1,000",,Number,"Rate per 1,000",,Number,"Rate per 1,000",,Number,"Rate per 1,000",,Number,"Rate per 1,000"
Total violent crime,,,"219,870",0.79,,"204,884",0.73,,"253,599",0.9,,"293,551",1.03,,"436,800",1.52
,Rape/sexual assault,,"50,445",0.18,,"38,791",0.14,,"50,993",0.18,,"85,634",0.3,,"98,768",0.34
,Robbery,,"54,778",0.2,,"55,135",0.2,,"79,954",0.28,,"95,605",0.34,,"95,748",0.33
,Assault,,"198,848",0.72,,"198,046",0.71,,"231,387",0.82,,"249,218",0.88,,"426,077",1.49
,,Aggravated assault,"73,767",0.27,,"59,066",0.21,,"124,588",0.44,,"119,646",0.42,,"171,932",0.6
,,Simple assault,"169,905",0.61,,"182,987",0.66,,"185,591",0.66,,"208,928",0.74,,"377,333",1.32
Violent crime excluding simple assault,,,"105,983",0.38,,"82,925",0.3,,"155,866",0.55,,"184,090",0.65,,"223,757",0.78
Selected characteristics of violent crime,,,,,,,,,,,,,,,,
,Domestic violence,,"95,903",0.34,,"93,801",0.34,,"128,644",0.46,,"139,612",0.49,,"159,238",0.56
,,Intimate partner violence,"60,582",0.22,,"56,820",0.2,,"108,690",0.39,,"89,370",0.31,,"131,492",0.46
,Stranger violence,,"141,274",0.51,,"117,001",0.42,,"154,853",0.55,,"242,220",0.85,,"268,213",0.94
,Violent crime with an injury,,"148,513",0.53,,"84,792",0.3,,"114,574",0.41,,"118,740",0.42,,"121,318",0.42
,Violent crime with a weapon,,"79,478",0.29,,"65,300",0.23,,"139,386",0.49,,"141,391",0.5,,"173,674",0.61
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024.",,,,,,,,,,,,,,,,
"""
TABLES["cv24t02"] = """\
Bureau of Justice Statistics,,,,,,,,,,,,,,,,,,,,,,
Filename: cv24t02.csv,,,,,,,,,,,,,,,,,,,,,,
"Table 2. Number and rate of property victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,,,,,,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024",,,,,,,,,,,,,,,,,,,,,,
Date of version: 9/29/25,,,,,,,,,,,,,,,,,,,,,,
,,,,,,,,,,,,,,,,,,,,,,
"Table 2. Number and rate of property victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,,,,,,,,
,,2020,,,,,2021,,,,,2022,,,,,2023,,,,2024*,
Type of property crime,,Number,,"Rate per 1,000/a",,,Number,,"Rate per 1,000/a",,,Number,,"Rate per 1,000/a",,,Number,"Rate per 1,000/a",,,Number,"Rate per 1,000/a"
,Total property crime,"12,085,170", †,94.5,,,"11,682,060", †,90.3, †,,"13,373,330",,101.9,,,"13,637,450",102.2,,,"13,069,560",97.6
Burglary/trespassing/b,,"1,741,250",,13.6,,,"1,800,350",,13.9, ‡,,"1,919,930", †,14.6, †,,"1,746,980",13.1,,,"1,609,650",12
,Burglary/c,"1,210,640",,9.5,,,"1,142,900",,8.8,,,"1,324,030", ‡,10.1, ‡,,"1,202,830",9,,,"1,103,790",8.2
,Trespassing/d,"530,610",,4.1,,,"657,440", †,5.1, †,,"595,910",,4.5,,,"544,140",4.1,,,"505,860",3.8
Motor vehicle theft,,"545,810", †,4.3, †,,"558,670", †,4.3, †,,"716,650",,5.5,,,"808,830",6.1,,,"841,120",6.3
Other theft/e,,"9,798,110", †,76.6,,,"9,323,040", †,72.1, †,,"10,736,750",,81.8,,,"11,081,650",83.1,,,"10,618,790",79.3
Note: Details may not sum to totals due to rounding.,,,,,,,,,,,,,,,,,,,,,,
*Comparison year.,,,,,,,,,,,,,,,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,,,,,,,,,,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,,,,,,,,,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024.",,,,,,,,,,,,,,,,,,,,,,
"""
TABLES["cv24at03"] = """\
Bureau of Justice Statistics,,,,,,,,,,,,,,,
Filename: cv24at03.csv,,,,,,,,,,,,,,,
"Appendix table 3. Standard errors for table 2: Number and rate of property victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024",,,,,,,,,,,,,,,
Date of version: 9/29/25,,,,,,,,,,,,,,,
,,,,,,,,,,,,,,,
"Appendix table 3. Standard errors for table 2: Number and rate of property victimizations, by type of crime, 2020–2024",,,,,,,,,,,,,,,
,,2020,,,2021,,,2022,,,2023,,,2024,
Type of property crime,,Number,"Rate per 1,000",,Number,"Rate per 1,000",,Number,"Rate per 1,000",,Number,"Rate per 1,000",,Number,"Rate per 1,000"
,Total property crime,"269,002",2.12,,"234,445",1.77,,"270,771",2.03,,"278,885",2.09,,"344,592",2.54
Burglary/trespassing,,"85,621",0.67,,"80,585",0.63,,"100,863",0.78,,"92,736",0.69,,"114,582",0.85
,Burglary,"74,843",0.58,,"60,851",0.47,,"86,894",0.67,,"81,839",0.61,,"96,563",0.72
,Trespassing,"42,362",0.33,,"49,836",0.39,,"49,088",0.37,,"47,637",0.36,,"51,722",0.38
Motor vehicle theft,,"40,609",0.32,,"40,093",0.31,,"48,490",0.37,,"46,849",0.35,,"72,671",0.54
Other theft,,"235,643",1.86,,"206,654",1.55,,"229,279",1.71,,"244,332",1.84,,"289,351",2.13
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2020–2024.",,,,,,,,,,,,,,,
"""
TABLES["cv24t04"] = """\
Bureau of Justice Statistics,,,,,,
Filename: cv24t04.csv,,,,,,
"Table 4. Percent of victimizations reported to police, by type of crime, 2023 and 2024",,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024",,,,,,
Date of version: 9/29/25,,,,,,
,,,,,,
Type of crime,,,2023,,2024*,
Total violent crime/a,,,44.7,%,47.9,%
,Rape/sexual assault/b,,46, †,23.6,
,Robbery,,42.4, †,73.4,
Selected characteristics of violent crime/d,,,,,,
,Domestic violence/e,,47.7,% †,64.5,%
Total property crime,,,29.9,%,30.5,%
,Burglary/trespassing/g,,42.7,,40.7,
,,Burglary/h,42.2,,40.7,
,Motor vehicle theft,,72.4,,75,
Note: See appendix table 5 for standard errors.,,,,,,
*Comparison year.,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024.",,,,,,
"""
TABLES["cv24at05"] = """\
Bureau of Justice Statistics,,,,,,
Filename: cv24at05.csv,,,,,,
"Appendix table 5. Standard errors for table 4: Percent of victimizations reported to police, by type of crime, 2023 and 2024",,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024",,,,,,
Date of version: 9/29/25,,,,,,
,,,,,,
Type of crime,,,2023,,2024,
Total violent crime,,,2.09,%,2.72,%
,Rape/sexual assault,,8.15,,7.07,
,Robbery,,6.45,,5.29,
Selected characteristics of violent crime,,,,,,
,Domestic violence,,5.58,%,5.97,%
Total property crime,,,0.78,%,1.1,%
,Burglary/trespassing,,2.53,,3.03,
,,Burglary,3.15,,3.95,
,Motor vehicle theft,,2.91,,3.73,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024.",,,,,,
"""
TABLES["cv24t03"] = """\
Bureau of Justice Statistics,,,,,,,,
Filename: cv24t03.csv,,,,,,,,
"Table 3. Rate of violent victimization, by type of crime and demographic characteristics of victims, 2023 and 2024",,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024",,,,,,,,
Date of version: 9/29/25,,,,,,,,
,,,,,,,,
,,Total violent crime/a,,,,Violent crime excluding simple assault/b,,
Victim demographic characteristic,,2023,,2024*,,2023,,2024*
,Total,22.5,,23.3,,8.7,,8.9
Sex,,,,,,,,
,Male,20.8,,24.7,,6.9,,8.2
,Female,24.2,,21.9,,10.5,,9.6
Race/Hispanic origin,,,,,,,,
,White/c,22.5,,22.1,,8.3,,8.6
,"Other/c,e",50.4,,90.2,,17.6,,31
Age,,,,,,,,
,18–24,43.9,,34.8,,24.1,,15.5
,35–49,21.2, ‡,27.1,,7.1,,9.8
,65 or older,7.8,,7.5,,3.5,,2.2
Household income,,,,,,,,
,"$25,000–$49,999",23.9,,22.4,,10.2, †,6.5
"Note: Rates are per 1,000 persons age 12 or older.",,,,,,,,
*Comparison year.,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024.",,,,,,,,
"""
TABLES["cv24at04"] = """\
Bureau of Justice Statistics,,,,,,
Filename: cv24at04.csv,,,,,,
"Appendix table 4. Standard errors for table 3: Rate of violent victimization, by type of crime and demographic characteristics of victims, 2023 and 2024",,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024",,,,,,
Date of version: 9/29/25,,,,,,
,,,,,,
,,Total violent crime,,,Violent crime excluding simple assault,
Victim demographic characteristic,,2023,2024,,2023,2024
,Total,1.03,1.52,,0.65,0.78
Sex,,,,,,
,Male,1.27,2.22,,0.58,1.01
,Female,1.35,1.94,,1.1,1.09
Race/Hispanic origin,,,,,,
,White,1.35,1.64,,0.77,0.94
,Other,7.96,26.93,,4.11,11.71
Age,,,,,,
,18–24,4.9,7.09,,4.43,3.96
,35–49,1.68,3.25,,0.88,1.65
,65 or older,0.93,1.5,,0.74,0.62
Household income,,,,,,
,"$25,000–$49,999",2.45,3.82,,1.5,1
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024.",,,,,,
"""
TABLES["cv24t08"] = """\
Bureau of Justice Statistics,,,,,,,,,
Filename: cv24t08.csv,,,,,,,,,
"Table 8. Rate of victimization, by type of crime and location of residence, 2023 and 2024",,,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024",,,,,,,,,
Date of version: 9/29/25,,,,,,,,,
,,,,,,,,,
"Table 8. Rate of victimization, by type of crime and location of residence, 2023 and 2024",,,,,,,,,
,Total violent crime/a,,,Violent crime excluding simple assault/b,,,Total property crime/c,,
Location of residence/d,2023,2024*,,2023,2024*,,2023,,2024*
Urban/e,29.6,34,,12.3,11.8,,192.3,,181.6
Suburban/f,23.3,23.3,,8.7,9.2,,98.1,,96.1
Rural/g,15.3,16.7,,6.4,6.2,,56.5, ‡,48.3
"Note: Rates are per 1,000 persons age 12 or older for violent crime and per 1,000 households for property crime.",,,,,,,,,
*Comparison year.,,,,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024.",,,,,,,,,
"""
TABLES["cv24at09"] = """\
Bureau of Justice Statistics,,,,,,,,
Filename: cv24at09.csv,,,,,,,,
"Appendix table 9. Standard errors for table 8: Rate of victimization, by type of crime and location of residence, 2023 and 2024",,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024",,,,,,,,
Date of version: 9/29/25,,,,,,,,
,,,,,,,,
"Appendix table 9. Standard errors for table 8: Rate of victimization, by type of crime and location of residence, 2023 and 2024",,,,,,,,
,Total violent crime,,,Violent crime excluding simple assault,,,Total property crime,
Location of residence,2023,2024,,2023,2024,,2023,2024
Urban,2.36,5.27,,1.42,1.92,,7.89,11.17
Suburban,1.24,1.66,,0.78,1,,2.47,3.22
Rural,2.63,3.38,,1.83,1.31,,3.06,3.81
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2023 and 2024.",,,,,,,,
"""
TABLES["cv24at01"] = """\
Bureau of Justice Statistics,,,,,,,,,,,
Filename: cv24at01.csv,,,,,,,,,,,
"Appendix table 1. Estimates, standard errors, and 95% confidence intervals for figure 1: Rate of violent victimization and violent victimization reported to police, 1993–2024",,,,,,,,,,,
"Report title: Criminal Victimization, 2024 NCJ 310547",,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 1993–2024",,,,,,,,,,,
Date of version: 9/29/25,,,,,,,,,,,
,,,,,,,,,,,
Year,"Rate per 1,000 persons age 12 or older",,Standard error,Lower bound,Upper bound,,"Rate per 1,000 persons age 12 or older",,Standard error,Lower bound,Upper bound
1993,79.8, †,2.93,74.02,85.51,,33.8, †,2.02,29.88,37.81
1994,80, †,2.72,74.7,85.37,,32.4, †,1.65,29.16,35.62
2005,28.4, †,1.63,25.21,31.62,,13,,1.07,10.9,15.11
2006,--,,--,--,--,,--,,--,--,--
2007,27.2, ‡,1.55,24.18,30.26,,12.2,,1.11,10.06,14.4
2020,16.4, †,0.9,14.64,18.15,,6.6, †,0.62,5.37,7.8
2023,22.5,,1.1,20.38,24.69,,10.1,,0.81,8.48,11.65
2024*,23.3,,1.78,19.8,26.79,,11.2,,1.26,8.7,13.62
Note: Standard errors were generated using generalized variance function parameters.,,,,,,,,,,,
*Comparison year.,,,,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 1993–2024.",,,,,,,,,,,
"""
TABLES["cv21t01"] = """\
Bureau of Justice Statistics,,,,,,,,,,,,,,,,,,,
Filename: cv21t01.csv,,,,,,,,,,,,,,,,,,,
"Table 1. Number and rate of violent victimizations, by type of crime, 2017–2021",,,,,,,,,,,,,,,,,,,
"Report title: Criminal Victimization, 2021  NCJ 305101",,,,,,,,,,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021 ",,,,,,,,,,,,,,,,,,,
Date of version: 9/20/2022,,,,,,,,,,,,,,,,,,,
,,,,,,,,,,,,,,,,,,,
,,,,2017,,,,2018,,,,2019,,,,2020,,2021*,
Type of violent crime,,,,Number,,"Rate per 1,000/a",,Number,,"Rate per 1,000/a",,Number,,"Rate per 1,000/a",,Number,"Rate per 1,000/a",Number,"Rate per 1,000/a"
Total violent crime/b,,,,"5,612,670",†,20.6,†,"6,385,520",†,23.2,†,"5,813,410",†,21,†,"4,558,150",16.4,"4,598,310",16.5
,Robbery,,,"613,840",,2.3,‡,"573,100",,2.1,,"534,420",,1.9,,"437,260",1.6,"464,280",1.7
,Assault,,,"4,604,850",†,16.9,†,"5,077,790",†,18.4,†,"4,819,680",†,17.4,†,"3,800,950",13.7,"3,809,530",13.6
,,Aggravated assault,,"993,170",†,3.6,†,"1,058,040",†,3.8,†,"1,019,490",†,3.7,†,"812,180",2.9,"766,330",2.7
Selected characteristics of violent crime/e,,,,,,,,,,,,,,,,,,,
,Domestic violence/f,,,"1,237,960",†,4.5,†,"1,333,050",†,4.8,†,"1,164,540",,4.2,,"856,750",3.1,"910,880",3.3
,,Intimate partner violence/g,,"666,310",‡,2.4,†,"847,230",†,3.1,†,"695,060",‡,2.5,‡,"484,830",1.7,"473,730",1.7
Note: Details may not sum to totals due to rounding.,,,,,,,,,,,,,,,,,,,
*Comparison year.,,,,,,,,,,,,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,,,,,,,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,,,,,,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021.",,,,,,,,,,,,,,,,,,,
"""
TABLES["cv21at02"] = """\
Bureau of Justice Statistics,,,,,,,,,,,,
Filename: cv21at02.csv,,,,,,,,,,,,
"Appendix table 2. Standard errors for table 1: Number and rate of violent victimizations, by type of crime, 2017–2021",,,,,,,,,,,,
"Report title: Criminal Victimization, 2021  NCJ 305101",,,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021",,,,,,,,,,,,
Date of version: 9/20/2022,,,,,,,,,,,,
,,,,,,,,,,,,
,,,2017,,2018,,2019,,2020,,2021,
Type of violent crime,,,Number,"Rate per 1,000",Number,"Rate per 1,000",Number,"Rate per 1,000",Number,"Rate per 1,000",Number,"Rate per 1,000"
Total violent crime,,,"252,760",0.93,"343,745",1.25,"295,287",1.07,"219,870",0.79,"204,884",0.73
,Robbery,,"71,490",0.26,"61,685",0.22,"61,708",0.22,"54,778",0.2,"55,135",0.2
,Assault,,"228,155",0.84,"317,637",1.15,"264,712",0.96,"198,848",0.72,"198,046",0.71
,,Aggravated assault,"73,874",0.27,"69,272",0.25,"87,553",0.32,"73,767",0.27,"59,066",0.21
Selected characteristics of violent crime,,,,,,,,,,,,
,Domestic violence,,"118,258",0.43,"105,891",0.39,"138,056",0.5,"95,903",0.34,"93,801",0.34
,,Intimate partner violence,"84,500",0.31,"86,437",0.31,"100,668",0.36,"60,582",0.22,"56,820",0.2
Note: Standard errors in this report may vary from previously published standard errors.,,,,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021.",,,,,,,,,,,,
"""
TABLES["cv21t02"] = """\
Bureau of Justice Statistics,,,,,,,,,,,,,,,,,,,
Filename: cv21t02.csv,,,,,,,,,,,,,,,,,,,
"Table 2. Number and rate of property victimizations, by type of crime, 2017–2021",,,,,,,,,,,,,,,,,,,
"Report title: Criminal Victimization, 2021  NCJ 305101",,,,,,,,,,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021 ",,,,,,,,,,,,,,,,,,,
Date of version: 9/20/2022,,,,,,,,,,,,,,,,,,,
,,,,,,,,,,,,,,,,,,,
,,2017,,,,2018,,,,2019,,,,2020,,,,2021*,
Type of property crime,,Number,,"Rate per 1,000/a",,Number,,"Rate per 1,000/a",,Number,,"Rate per 1,000/a",,Number,,"Rate per 1,000/a",,Number,"Rate per 1,000/a"
,Total,"13,340,220",†,108.4,†,"13,502,840",†,108.2,†,"12,818,000",†,101.4,†,"12,085,170",,94.5,,"11,682,060",90.3
Burglary/trespassing/b,,"2,538,170",†,20.6,†,"2,639,620",†,21.1,†,"2,178,400",†,17.2,†,"1,741,250",,13.6,,"1,800,350",13.9
,Burglary/c,"1,688,890",†,13.7,†,"1,867,620",†,15,†,"1,484,730",†,11.7,†,"1,210,640",,9.5,,"1,142,900",8.8
Motor vehicle theft,,"516,810",,4.2,,"534,010",,4.3,,"495,670",,3.9,,"545,810",,4.3,,"558,670",4.3
Note: Details may not sum to totals due to rounding.,,,,,,,,,,,,,,,,,,,
*Comparison year.,,,,,,,,,,,,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,,,,,,,,,,,,
‡Difference with comparison year is significant at the 90% confidence level.,,,,,,,,,,,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021.",,,,,,,,,,,,,,,,,,,
"""
TABLES["cv21at03"] = """\
Bureau of Justice Statistics,,,,,,,,,,,
Filename: cv21at03.csv,,,,,,,,,,,
"Appendix table 3. Standard errors for table 2: Number and rate of property victimizations, by type of crime, 2017–2021",,,,,,,,,,,
"Report title: Criminal Victimization, 2021  NCJ 305101",,,,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021",,,,,,,,,,,
Date of version: 9/20/2022,,,,,,,,,,,
,,,,,,,,,,,
,,2017,,2018,,2019,,2020,,2021,
Type of property crime,,Number,"Rate per 1,000",Number,"Rate per 1,000",Number,"Rate per 1,000",Number,"Rate per 1,000",Number,"Rate per 1,000"
,Total,"247,507",1.97,"246,035",1.9,"256,412",1.96,"269,002",2.12,"234,445",1.77
Burglary/trespassing,,"107,144",0.88,"111,336",0.89,"96,471",0.76,"85,621",0.67,"80,585",0.63
,Burglary,"79,260",0.65,"93,132",0.75,"86,822",0.68,"74,843",0.58,"60,851",0.47
Motor vehicle theft,,"38,067",0.31,"40,105",0.32,"42,872",0.34,"40,609",0.32,"40,093",0.31
Note: Standard errors in this report may vary from previously published standard errors.,,,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, 2017–2021.",,,,,,,,,,,
"""
TABLES["pvencvs25t01"] = """\
Bureau of Justice Statistics,,,,,,,,,
Filename: pvencvs25t01.xlsx,,,,,,,,,
"Table 1. Number and rate of violent victimizations, by type of crime, 2024 and 2025",,,,,,,,,
"Report title: Preliminary Victimization Estimates from the NCVS, 2025  NCJ 312234",,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, Redesign Version, 2024 and National Crime Victimization Survey, 2025.",,,,,,,,,
Date of version: 10/21/2026,,,,,,,,,
,,,,,,,,,
"Table 1. Number and rate of violent victimizations, by type of crime, 2024 and 2025",,,,,,,,,
Type of violent crime,,,Number,,,,"Rate per 1,000a",,
,,,2024,,2025*,,2024,,2025*
Total violent crimeb,,,8206700,,7496300,,28.7,,25.7
,Rape/sexual assaultc,,910530,,804180,,3.2,,2.8
,Robbery,,626420,,453870,,2.2,,1.6
,Assault,,6669750,,6238260,,23.3,,21.4
,,Aggravated assault,1297010, †,906590,,4.5, †,3.1
,,Simple assault,5372740,,5331660,,18.8,,18.3
Violent crime excluding simple assaultd,,,2833960, †,2164640,,9.9, †,7.4
"Note: Includes threatened, attempted, and completed occurrences of crimes.",,,,,,,,,
*Comparison year.,,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, Redesign Version, 2024 and National Crime Victimization Survey, 2025.",,,,,,,,,
"""
TABLES["pvencvs25t02"] = """\
Bureau of Justice Statistics,,,,,,,,,
Filename: pvencvs25t02.xlsx,,,,,,,,,
"Table 2. Number and rate of property victimizations, by type of crime, 2024 and 2025",,,,,,,,,
"Report title: Preliminary Victimization Estimates from the NCVS, 2025  NCJ 312234",,,,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, Redesign Version, 2024 and National Crime Victimization Survey, 2025.",,,,,,,,,
Date of version: 10/21/2026,,,,,,,,,
,,,,,,,,,
"Table 2. Number and rate of property victimizations, by type of crime, 2024 and 2025",,,,,,,,,
Type of property crime,,,Number,,,,"Rate per 1,000a",,
,,,2024,,2025*,,2024,,2025*
Total property crime,,,18372820, †,14887570,,138, †,111.2
,Burglary/trespassingb,,1868170, †,1407250,,14, †,10.5
,,Burglaryc,1287180, †,1012480,,9.7, †,7.6
,,Trespassingd,580990, †,394770,,4.4, †,2.9
,Motor vehicle theft,,1190520, †,841130,,8.9, †,6.3
,Other thefte,,13930220, †,11406270,,104.6, †,85.2
,Vandalismf,,1383900,,1232910,,10.4,,9.2
Note: Estimates for 2025 are preliminary and appear in green.,,,,,,,,,
*Comparison year.,,,,,,,,,
†Difference with comparison year is significant at the 95% confidence level.,,,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, Redesign Version, 2024 and National Crime Victimization Survey, 2025.",,,,,,,,,
"""
TABLES["pvencvs25at01"] = """\
Bureau of Justice Statistics,,,,,,,
Filename: pvencvs25at01.xlsx,,,,,,,
"Appendix Table 1. Standard errors for tables 1 and 2: Number and rate of violent victimizations and property victimizations, by type of crime, 2024 and 2025",,,,,,,
"Report title: Preliminary Victimization Estimates from the NCVS, 2025  NCJ 312234",,,,,,,
"Data source: Bureau of Justice Statistics, National Crime Victimization Survey, Redesign Version, 2024 and National Crime Victimization Survey, 2025.",,,,,,,
Date of version: 10/21/2026,,,,,,,
,,,,,,,
"Appendix Table 1. Standard errors for tables 1 and 2: Number and rate of violent victimizations and property victimizations, by type of crime, 2024 and 2025",,,,,,,
Type of crime,,,Number,,,"Rate per 1,000a",
,,,2024,2025,,2024,2025
Total violent crime,,,539244,460088,,1.89,1.58
,Rape/sexual assault,,138359,75380,,0.48,0.26
,Robbery,,116392,72192,,0.41,0.25
,Assault,,430959,410044,,1.51,1.41
,,Aggravated assault,153095,83853,,0.53,0.29
,,Simple assault,358817,387192,,1.25,1.33
Violent crime excluding simple assault,,,287259,152007,,1,0.52
Total property crime ,,,491653,324008,,3.63,2.41
,Burglary/trespassing,,138227,85563,,1.04,0.64
,,Burglary,123863,79826,,0.93,0.6
,,Trespassing,64967,37479,,0.49,0.28
,Motor vehicle theft,,88352,61105,,0.67,0.46
,Other theft,,408257,274338,,3,2.03
,Vandalism,,90781,73804,,0.68,0.55
Note: Estimates for 2025 are preliminary and appear in green.,,,,,,,
"Source: Bureau of Justice Statistics, National Crime Victimization Survey, Redesign Version, 2024 and National Crime Victimization Survey, 2025.",,,,,,,
"""


def _cell(text: str) -> str | float | None:
    if text.isdigit():
        return int(text)
    return float(text) if text.replace(".", "").isdigit() else text or None


def _workbook(text: str) -> bytes:
    book = Workbook()
    for row in csv.reader(io.StringIO(text)):
        # The real cells hold numbers, and nothing where a cell is empty.
        book.active.append([_cell(text) for text in row])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def report(prefix: str, tables: dict[str, str] = TABLES) -> bytes:
    """The zip file of a report. BJS mixes two encodings, even in one zip."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, text in tables.items():
            if not name.startswith(prefix):
                continue
            if prefix.startswith("pv"):
                archive.writestr(f"{name}.xlsx", _workbook(text))
            else:
                encoding = "utf-8-sig" if name.endswith("t02") else "cp1252"
                archive.writestr(f"{name}.csv", text.encode(encoding))
    return out.getvalue()
