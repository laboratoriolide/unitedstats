"""Rewrites a question in Spanish with the English words the planner looks for.

It is a word list, not a translator: the result only has to keep the topic, the places
and the dates. Everything after it in the planner reads English, so a new topic needs
its Spanish words here and nothing else.
"""

import re
import unicodedata
from typing import NamedTuple

# One entry per line. Each word also matches its plural, unless it is in (?:), and @ is an
# o or an a. The rest is a regular expression, written without accents. Longer entries win.
WORDS = """
# Places and time
(?:los )?estados unidos | US
ee\\.? ?uu\\.? | US
estadounidense | American
(?:en )?(?:que|cual) (?:es el )?estado | which states
(?:en )?cuales son los estados | which states are
que estados | which states
estado mas pobre | poorest state
estado mas rico | richest state
condado mas pobre | poorest county
condado mas rico | richest county
que (?:condado) | which county
que condados | which counties
que (?:pais) | which country
que paises | which countries
que agencia | which agency
que bancos | which banks
(?:estado) | state
estados | states
(?:condado) | county
condados | counties
(?:pais) | country
paises | countries
ciudad | city
region | region
frontera | border
mundo | world
desde | since
a partir del? | since
despues de | after
antes de | before
hasta | to
entre | between
durante | during
ano | year
anos | years
ano pasado | last year
mes | month
mes pasado | last month
mensual | monthly
anual | annual
trimestre | quarter
trimestral | quarterly
decada | decade
hoy | today
ahora | now
actual | current
ultim@ | latest
primer | first
primer@ | first
segund@ | second
tercer | third
tercer@ | third
cuart@ | fourth
enero | January
febrero | February
marzo | March
abril | April
mayo | May
junio | June
julio | July
agosto | August
septiembre | September
setiembre | September
octubre | October
noviembre | November
diciembre | December
invierno | winter
primavera | spring
verano | summer
otono | fall

# Amounts and comparisons
tasa | rate
porcentaje | percent
por ciento | percent
promedio | average
median@ | median
numero | number
cifra | figure
dato | data
mayor | highest
mas alt@ | highest
menor | lowest
mas baj@ | lowest
mas grande | largest
mas poblad@ | largest population
menos poblad@ | smallest population
menos poblacion | smallest population
mas rapid@ | fastest
mas rapidamente | fastest
mas | most
menos | least
subir | rise
subiendo | rising
bajando | falling
endeudad@ | indebted
subio | rose
han? subido | rose
este ano | this year
subieron | rose
aumento | increase
aumentaron | increased
bajo | fell
bajaron | fell
cayo | fell
crecer | grow
crece | grow
crecen | grow
crecio | grew
crecieron | grew
crecimiento | growth
crecido | grown
cambio | change
cambiaron | changed
gan(?:o|aron) (?:mas )?(?:poblacion|habitantes|personas) | gained the most population
perd(?:io|ieron) (?:mas )?(?:poblacion|habitantes|personas) | lost the most population
perdi(?:o|eron) | lost
nacional | national
federal | federal
estatal | state
gobierno | government
persona | people
por persona | per person
por (?:habitante|cabeza) | per person
principales | main
creciendo | growing
educacion | education
energia | energy
gente | people
hombre | men
mujer | women
mujeres | women
nino | children
ninos | children

# Prices
inflacion | inflation
inflacion de (?:los )?alimentos | food inflation
costo de (?:la )?vida | cost of living
coste de (?:la )?vida | cost of living
indice de precios (?:al|del) consumidor | consumer price index
precios? (?:al|del) consumidor | consumer prices
precios? (?:al|del) consumo | consumer prices
ipc | CPI
indice de precios (?:al|del) productor | producer price index
precios? (?:al|del) productor | producer prices
precios? (?:al por mayor|mayorista) | wholesale prices
ipp | PPI
indice de precios | price index
nivel de precios | price level
niveles de precios | price levels
precio | price
barat@ | cheap
mas barat@ | cheaper
abarat(?:an|ando|aron) | cheaper
car@ | expensive
mas car@ | more expensive
encarec(?:en|iendo|ieron) | more expensive
canasta basica | cost of living

# Industry
produccion industrial | industrial production
produccion (?:manufacturera|de las? fabricas?) | manufacturing production
produccion miner@ | mining output
produccion de (?:autos|automoviles|carros|coches|vehiculos) | vehicle production
(?:utilizacion|uso) de (?:la )?capacidad (?:instalada|industrial)? | capacity utilization
capacidad (?:instalada|industrial) | industrial capacity
productividad | productivity
costos? laboral(?:es)? | labor costs
costos? de (?:la )?mano de obra | labor costs
indice de costos? (?:de|del) empleo | employment cost index
industria | industry
manufactura | manufacturing
manufacturer@ | manufacturing
fabrica | factory
construccion | construction
mineria | mining
comercio (?:minorista|al por menor) | retail
transporte | transportation
hoteles | hotels
restaurante | restaurant
seguros | insurance

# Credit
credito (?:al|de) consumo | consumer credit
prestamos? (?:estudiantil|estudiantiles|para estudiantes) | student loans
deudas? (?:estudiantil|estudiantiles) | student debt
deudas? (?:en|de|con)(?: las?)? tarjetas? de credito | credit card debt
tarjeta de credito | credit card
deudas? de (?:los )?(?:hogares|hogar|consumidores|familias) | household debt
prestamos? (?:para|de) (?:autos|automoviles|carros|coches|vehiculos) | auto loans
prestamos? personal(?:es)? | personal loans
credito | credit
prestamo | loan
hipoteca | mortgage
hipotecari@ | mortgage
(?:prestamos?|creditos?) hipotecari[oa]s? | mortgages
prestamos? (?:para|de) (?:la |una )?(?:vivienda|casa)s? | home loans
(?:tasas? de )?(?:rechazo|denegacion) | denial rate
(?:rechazad|negad|denegad)[oa]s? | denied
(?:rechazan|rechazaron|niegan|negaron|deniegan|denegaron) | denied
solicitud(?:es)? de (?:hipotecas?|prestamos? hipotecarios?) | mortgage applications

# Jobs and pay
desempleo | unemployment
tasas? de (?:desempleo|desocupacion|paro) | unemployment rate
desocupacion | unemployment
paro | unemployment
desemplead@ | unemployed
desocupad@ | unemployed
fuerza (?:laboral|de trabajo) | labor force
poblacion activa | labor force
(?:tasa de )?participacion (?:laboral|en la fuerza (?:laboral|de trabajo)) | labor force participation rate
empleo | jobs
puestos? de trabajo | jobs
trabajo | jobs
(?:se )?cre(?:o|aron) | added
agreg(?:o|aron) | added
nomina | payroll
contratacion | hires
contrataron | hired
vacante | job openings
renuncia | quits
renunci(?:o|aron) | quit
despido | layoffs
despid(?:io|ieron) | laid off
despedid@ | laid off
rotacion (?:laboral|de personal) | labor turnover
trabajador(?:a|as|es)? | worker
trabajan? | work
negocios | businesses
empresas | businesses
establecimientos | establishments
emplead(?:or|ores|ora|oras) | employers
solicitud(?:es)? (?:de|por) (?:seguro|subsidio|beneficios?) (?:de|por) desempleo | unemployment insurance claims
(?:solicit|pid)(?:an|aron|ieron) (?:el |la )?(?:seguro|subsidio|beneficios?|prestacion) (?:de|por) desempleo | filed for unemployment
(?:seguro|subsidio|beneficios?|prestacion) (?:de|por) desempleo | unemployment benefits
emplead@ | employed
salario | wages
sueldo | wages
(?:salarios?|sueldos?) real(?:es)? | real wages
ajustad@ (?:por|a) (?:la )?inflacion | adjusted for inflation
descontad[oa]s? (?:de )?la inflacion | adjusted for inflation
en terminos reales | in real terms
poder (?:adquisitivo|de compra) | purchasing power
ganar(?:on|le)? a la inflacion | outpaced inflation
gan(?:o|an) a la inflacion | outpaced inflation
(?:gente|personas?) pobres? sum(?:a|an) | people in poverty add up to
en conjunto | combined
remuneracion | earnings
(?:salario|sueldo) minimo | minimum wage
gana | earn
ganan | earn
ganar | earn
cobra | earn
cobran | earn
paga | pay
pagan | pay
pago | pay
pagar | pay
horas trabajadas | hours worked
por hora | hourly
ocupacion | occupation
profesion | occupation

# Occupations
enfermer@ | nurse
enfermer@ registrad@ | registered nurse
medic@ | doctor
maestr@ | teacher
profesor(?:a|as|es)? | teacher
abogad@ | lawyer
policia | police officer
camioner@ | truck driver
ingenier@ de software | software engineer
ingenier@ civil(?:es)? | civil engineer
programador(?:a|as|es)? | computer programmer
carpinter@ | carpenter
electricista | electrician
plomer@ | plumber
fontaner@ | plumber
albanil | construction worker
(?:obreros?|trabajador(?:es)?) de (?:la )?construccion | construction worker
trabajador(?:es)? agricolas? | farm worker
cociner@ | cook
mesero | waiter
camarero | waiter
mesera | waitress
camarera | waitress
cajer@ | cashier
contador(?:a|as|es)? | accountant
economista | economist
dentista | dentist
farmaceutic@ | pharmacist
bombero | firefighter
ninera | nanny
arquitect@ | architect
veterinari@ | veterinarian

# Interest rates and money
tasas? de interes | interest rate
intereses | interest rates
tipos? de interes | interest rate
tasas? de (?:los )?fondos federales | federal funds rate
tasas? de (?:la )?(?:fed|reserva federal) | fed rate
(?:reserva federal|fed) de nueva york | New York Fed
reserva federal | Federal Reserve
politica monetaria | monetary policy
(?:recort|baj)(?:o|e|a|aron|ar|ara) (?:las tasas|los tipos|la tasa)(?! hipotec) | cut rates
(?:recorte|baja|reduccion) (?:de|en) (?:las? )?tasas? | rate cut
(?:sub|aument)(?:o|e|a|io|ieron|aron|ir|ar) (?:las tasas|los tipos|la tasa)(?! hipotec) | raised rates
(?:alza|aumento|subida) (?:de|en) (?:las? )?tasas? | rate hike
tasa preferencial | prime rate
curva de rendimientos? | yield curve
letras? del tesoro | Treasury bill
notas? del tesoro | Treasury note
bonos? corporativos? | corporate bond
bonos? de empresas? | corporate bond
papel comercial | commercial paper
tasa de descuento | discount rate
rendimientos? de(?:l| los) (?:bonos? del )?tesoro | Treasury yield
bonos? del tesoro | Treasury bond
rinden? | yield

# Trade
comercio | trade
comerci(?:a|an|o|aron) | trade
balanza comercial | trade balance
deficit comercial | trade deficit
superavit comercial | trade surplus
soci@ comercial(?:es)? | trading partner
exportacion | exports
export(?:a|an|o|aron) | export
importacion | imports
import(?:a|an|aron) | import
arancel | tariffs
comercio de servicios | trade in services
exportaciones de servicios | services exports
importaciones de servicios | services imports
bienes | goods
mercancia | goods
vend(?:e|en|io|ieron|er) | sell
vendemos | we sell
compr(?:a|an|o|aron|ar) | buy
compramos | we buy

# Income
(?:ingresos?|renta) (?:median@s?|promedio|medio) (?:de los hogares|por hogar|del hogar|familiar(?:es)?|de las familias) | median household income
(?:ingresos?|renta) (?:de los hogares|por hogar|del hogar|familiar(?:es)?|de las familias) | household income
(?:ingresos? median@s?|mediana de(?:l| los) ingresos?) | median income
desigualdad(?: (?:de|en) (?:los )?ingresos?)? | income inequality
(?:indice|coeficiente) de gini | Gini index
ingresos? personal(?:es)? | personal income
ingreso | income
hogar | household
familia | family
pobreza | poverty
tasas? de pobreza | poverty rate
lineas? de (?:la )?pobreza | poverty line
umbral(?:es)? de (?:la )?pobreza | poverty threshold
pobres? | people in poverty
(?:que )?tan ric@ es | how rich is

# Population
poblacion | population
habitante | population
viv(?:e|en|ia|ian|ieron) | live
personas (?:que )? viv(?:e|en|ia|ian|ieron) | people live
viv(?:e|en|ian|ieron) mas(?: tiempo| anos)? | live longer
gente (?:que )?viv(?:e|en|ia|ian|ieron) | people live
origen | origin
ascendencia | ancestry
diaspora | diaspora
hispan@ | Hispanic
latin@ | Latino
nacid@s? en el (?:extranjero|exterior) | foreign-born
nacid@ | born
demografic@ | demographic
edad | age

# Moves between states
migracion | migration
migracion (?:interna|entre (?:los )?estados) | state-to-state migration
(?:se )?(?:mudan|mudando) (?:a|hacia) | moving to
(?:se )?(?:mudan|mudando) (?:de|desde) | moving from
(?:se )?(?:mudaron|mudo) (?:a|hacia) | people moved to
(?:se )?(?:mudaron|mudo) (?:de|desde) | moved from
(?:se )?(?:mudan|mudaron|mudo|mudando) | people moved
(?:se )?mud(?:a|an) la gente | people move
se (?:van|fueron|estan yendo|va|fue) (?:de|desde) | people leaving
abandon(?:an|aron|o|a) | people leaving
dejan | people leaving
dej(?:o|aron) | left

# Debt and budget
deuda (?:nacional|publica|soberana|externa) | national debt
deuda federal | federal debt
deuda del gobierno(?: federal)? | government debt
deuda (?:de|en) (?:los )?(?:estados unidos|ee\\.? ?uu\\.?) | US debt
deuda del tesoro | Treasury debt
deuda en manos del publico | debt held by the public
(?:techo|limite|tope) de (?:la )?deuda | debt ceiling
debe(?:n)? (?:el gobierno(?: federal)?|(?:los )?estados unidos|ee\\.? ?uu\\.?) | government owe
interes(?:es)? (?:de|sobre|por) (?:la|su) deuda(?: nacional| publica| federal)? | interest on the national debt
tasas? de interes (?:promedio )?(?:de|sobre|por) (?:la|su) deuda(?: nacional| publica| federal)? | interest rate on the national debt
pagos? de intereses | interest payments
servicio de (?:la )?deuda | debt service
deuda | debt
deficit(?: fiscal| presupuestario| publico)? | deficit
superavit(?: fiscal| presupuestario)? | budget surplus
presupuesto(?: federal| publico)? | federal budget
gastos? (?:federal|federales) | federal spending
gastos? (?:publicos?|del gobierno(?: federal)?) | government spending
gast(?:a|o|an|aron) (?:el|del) gobierno(?: federal)? | government spend
gasto | spending
gast(?:a|an|aron) | spend
(?:recaudacion|ingresos?) (?:fiscal(?:es)?|tributari[oa]s?|de impuestos|por impuestos) | tax revenue
ingresos? del gobierno(?: federal)? | government revenue
(?:recaudacion|recaud(?:a|o|aron)|ingresos?) (?:por |de |con |en )?(?:los )?aranceles | tariff revenue
derechos de aduana | customs duties
recaudacion | tax revenue
recaud(?:a|o|aron) | tax revenue
impuestos? (?:sobre|a) (?:la renta|el ingreso|los ingresos) | income tax
impuestos? (?:corporativos?|de sociedades|a las (?:empresas|corporaciones)) | corporate tax
impuesto | tax
declaracion(?:es)? de (?:impuestos|la renta) | tax returns
ingresos? brut[oa]s? ajustad[oa]s? | adjusted gross income
contribuyente | taxpayer
declar(?:an|o|aron) | report
millonari@ | millionaires
ric@ | rich

# Federal awards
contrato | federal contract
contratos? (?:federal|federales|del gobierno(?: federal)?) | federal contract
contratos? de defensa | defense contract
contratista | contractor
subvencion | grant
subvencion(?:es)? federal(?:es)? | federal grant
fondos? federal(?:es)? | federal money
dinero federal | federal money
ayuda (?:exterior|externa|internacional) | foreign aid
ayuda | aid
asistencia exterior | foreign assistance
otorg(?:a|an|o|aron) | award
recib(?:e|en|io|ieron) | get
agencia | agency
departamento de agricultura | Department of Agriculture
departamento de comercio | Department of Commerce
departamento de defensa | Department of Defense
departamento de educacion | Department of Education
departamento de energia | Department of Energy
departamento de salud(?: y servicios (?:humanos|sociales))? | Department of Health and Human Services
departamento de seguridad nacional | Department of Homeland Security
departamento de vivienda(?: y desarrollo urbano)? | Department of Housing and Urban Development
departamento de justicia | Department of Justice
departamento de(?:l)? trabajo | Department of Labor
departamento de estado | Department of State
departamento de transporte | Department of Transportation
departamento de(?: asuntos de)?(?: los)? veteranos | Department of Veterans Affairs
departamento del interior | Department of the Interior
departamento del tesoro | Department of the Treasury
pentagono | Pentagon
tesoro | Treasury

# Housing
precios? de (?:la |las |una |los )?(?:vivienda|viviendas|casa|casas|hogares|inmuebles) | house prices
(?:cuesta|cuestan|costaba|vale|valen) (?:una |las |la |comprar una )?(?:casa|casas|vivienda|viviendas) | price of a house
(?:sub(?:e|en|io|ieron)|han? subido) (?:mas )?(?:de precio )?(?:la|las|una) (?:vivienda|viviendas|casa|casas) | rose house prices
(?:baj(?:a|an|o|aron)|han? bajado) (?:de precio )?(?:la|las|una) (?:vivienda|viviendas|casa|casas) | fell house prices
(?:es |son )?duen[oa]s? de (?:su|una|la) (?:vivienda|casa) | own their home
valor(?:es)? de (?:la |las |una )?(?:vivienda|viviendas|casa|casas) | home values
mercado (?:inmobiliario|de (?:la )?vivienda) | housing market
bienes raices | real estate
sector inmobiliario | real estate
vivienda | housing
casa | house
alquiler | rent
alquiler bruto | gross rent
brut@ | gross
(?:propietarios?|duenos?) de (?:su |una )?(?:vivienda|casa)s? | homeowners
(?:casa|vivienda) propia | homeownership

# Births and deaths
nacimiento | births
natalidad | birth rate
tasas? de natalidad | birth rate
nac(?:en|io|ieron) | born
fecundidad | fertility
fertilidad | fertility
tasas? de (?:fertilidad|fecundidad) | fertility rate
embarazos? (?:adolescentes?|en adolescentes) | teen pregnancy
madres? adolescentes? | teen births
prematur@ | premature
cesarea | cesarean
bajo peso al nacer | low birthweight
bebe | babies
muerte | deaths
mat(?:a|an|o|aron) | killed
accidentes? (?:de|en) (?:transito|trafico|carretera|auto|carro|coche)s? | traffic accidents
(?:precio|costo)s? (?:de la |del? )?(?:gasolina|nafta) | gasoline prices
(?:precio|costo)s? (?:del? )?diesel | diesel prices
(?:precio|costo)s? (?:de los |del? )?combustibles? | fuel prices
gasolina | gasoline
galon | gallon
(?:pasajer[oa]s|viajer[oa]s) (?:aere[oa]s|de (?:avion|aerolineas?|vuelos?)) | air passengers
(?:viajes|trafico|transporte) aereos? | air travel
vol(?:o|aron|aba|aban) | flew
vuela[n]? | fly
vuelos? | flights
(?:se )?retras(?:o|os|ado|ados|an|aron) | delayed
a tiempo | on time
transporte publico | public transit
millas (?:que )?(?:recorridas|recorren|manejadas|manejan|manejaron|conducidas|conducen) | miles driven
(?:manej|conduc)(?:a|e|an|en|o|io|aron|ieron) | drove
transporte de carga | freight transportation
muertes? (?:de|en) (?:bebes?|infantes?) | infant deaths
defuncion | deaths
fallecimiento | deaths
muert[oa]s | deaths
(?:se )?mueren? | die
naciendo | born
(?:gasta|gastan) | spend
(?:aumentaron|crecieron) (?:los )?precios | prices rose
(?:esta )?subiendo (?:de precio )?(?:la comida|los alimentos) | rising food prices
(?:en )?que gasta (?:el |su )?(?:dinero )?(?:el )?gobierno | federal spending of the government
crimen | crime
calidad del aire | air quality
contaminacion (?:del aire|atmosferica) | air pollution
aire (?:mas )?contaminado | polluted air
aire (?:mas )?limpio | clean air
esmog | smog
(?:emision(?:es)? de )?gases de efecto invernadero | greenhouse gas emissions
emision(?:es)? de carbono | carbon emissions
obesidad | obesity
obes[oa]s? | obese
sobrepeso | overweight
adult[oa]s? | adults
fumador | smoker
fumador(?:es|as?) | smokers
fuman? | smoke
tabaquismo | smoking
vapean? | vape
diabetes | diabetes
diabetic[oa]s? | people with diabetes
(?:presion|tension) (?:arterial )?alta | high blood pressure
hipertension(?: arterial)? | hypertension
colesterol(?: alto)? | high cholesterol
depresion | depression
asma | asthma
artritis | arthritis
mala salud | poor health
salud mental | mental health
puntajes? de (?:los )?examenes | test scores
(?:puntajes?|notas|calificaciones|resultados) (?:de|en) (?:las )?matematicas | math scores
(?:puntajes?|notas|calificaciones|resultados) (?:de|en) (?:la )?lectura | reading scores
resultados de (?:los )?examenes | test scores
rendimiento escolar | student achievement
matematicas | math
lectura | reading
estudiantes | students
alumnos | students
cuarto grado | fourth grade
octavo grado | eighth grade
tasas? de graduacion | graduation rate
matricula escolar | school enrollment
crimenes | crimes
delito | crime
delincuencia | crime
(?:delitos?|crimen(?:es)?) violentos? | violent crime
delitos? contra la propiedad | property crime
victimas? (?:de|del) (?:un )?(?:delito|crimen|crimenes)s? | victims of crime
violencia domestica | domestic violence
violencia | violence
asalto | robbery
robo | robbery
robos? (?:de|en) (?:casas?|viviendas?|domicilios?) | burglary
robos? de (?:autos?|carros?|coches?|vehiculos?) | car theft
hurto | theft
violaciones? sexual(?:es)? | rape
agresion sexual | sexual assault
agresiones sexuales | sexual assaults
vandalismo | vandalism
(?:denunciad@s?|reportad@s?|denuncian|denuncia) a la policia | reported to police
carcel(?:es)? | prison
prision(?:es)? | prison
(?:obtuvieron|obtienen|consiguieron) (?:la )?ciudadania | became citizens
mur(?:io|ieron) | died
fallec(?:en|io|ieron) | died
mortalidad | mortality
tasas? de mortalidad | death rate
mortalidad infantil | infant mortality
tasas? de mortalidad infantil | infant mortality rate
mortalidad materna | maternal mortality
tasas? de mortalidad materna | maternal mortality rate
muertes? maternas? | maternal deaths
causas? de (?:la )?muerte | causes of death
enfermedad(?:es)? (?:del corazon|cardiacas?|cardiovascular(?:es)?) | heart disease
cancer | cancer
sobredosis | overdose
suicidio | suicide
se suicid(?:an|aron) | suicide
homicidio | homicide
asesinato | homicide
muertes? (?:por|con) armas? de fuego | gun deaths
esperanza de vida | life expectancy
cuantos anos viv(?:e|en) | how long live
cuanto (?:tiempo )?viv(?:e|en) | how long live

# Immigration
inmigracion | immigration
inmigrante | immigrants
migrante | migrants
tarjetas? (?:verde|de residencia)s? | green cards
residentes? (?:permanentes?|legales) | permanent residents
residencia(?: permanente| legal)? | permanent residence
naturalizacion | naturalizations
naturaliz(?:an|o|aron) | naturalized
(?:se )?(?:hicieron|hacen|convirtieron en) ciudadanos | became citizens
(?:se )?(?:hicieron|hacen|volvieron|convirtieron en) estadounidenses | became Americans
nuev@ ciudadan@ | new citizens
ciudadan@ | citizens
ciudadania(?: estadounidense)? | US citizenship
encuentros? (?:en la frontera|fronterizos?) | border encounters
encuentro | encounters
detencion(?:es)? en la frontera | apprehensions at the border
patrulla fronteriza | Border Patrol
cruces? (?:de la frontera|fronterizos?) | border crossings
cruz(?:an|o|aron) la frontera | crossed the border
lleg(?:an|o|aron) a la frontera | arrived at the border
cruz(?:an|o|aron) la frontera (?:sur|suroeste|con mexico) | crossed the southwest border
cruz(?:an|o|aron) la frontera (?:norte|con canada) | crossed the northern border
frontera (?:sur|suroeste|con mexico|mexicana) | southwest border
frontera (?:norte|con canada|canadiense) | northern border
deportacion | deportations
deport(?:a|an|o|aron) | deported
deportad@ | deported
asilo | asylum
refugiad@ | refugees
asilad@ | asylees
solicitantes? de asilo | asylum seekers
repatriacion | repatriations
indocumentad@ | undocumented
inmigrantes? (?:ilegal|ilegales|irregulares|sin papeles) | undocumented immigrants

# Disasters
desastre | disasters
desastres? naturales? | disasters
ayudas? (?:por|para|ante) (?:los )?(?:desastres?|catastrofes?) | disaster aid
huracan | hurricane
tormentas? tropicales? | tropical storm
incendios? (?:forestal|forestales) | wildfires
tornado | tornado
inundacion | floods
terremoto | earthquakes
sismo | earthquakes
declaraciones? de emergencia | emergency declarations
pandemia | pandemic

# Banks
quiebras? (?:bancarias?|de (?:los )?bancos) | bank failures
bancos? (?:que )?(?:quebraron|quebro|fallaron|fallo|cerraron|cerro|han quebrado) | banks failed
(?:quebraron|quebro|fallaron|fallo|cerraron|cerro|ha quebrado|han quebrado) (?:algun |algunos |muchos )?bancos? | banks failed
crisis bancaria | banking crisis
bancos? en quiebra | failed banks
cuantos bancos | how many banks
cuantos bancos (?:han )?(?:quebraron|quebrado|cerraron|cerrado) | how many banks failed
numero de bancos | number of banks
bancos? mas grandes? | largest banks
(?:mayores|principales) bancos | largest banks
(?:ganan|ganaron) (?:dinero )?los bancos | banks earned
(?:sector|sistema|industria) bancari[oa] | banking industry
bancos? comercial(?:es)? | commercial banks
(?:ganancias|utilidades|beneficios) de (?:los )?bancos | bank profits
activos? (?:de (?:los )?bancos|bancarios) | bank assets
depositos? (?:bancarios?|en (?:los )?bancos) | bank deposits
sucursal(?:es)? (?:bancarias?|de (?:los )?bancos) | bank branches
cooperativas? de (?:ahorro y )?credito | credit unions
uniones de credito | credit unions
union de credito | credit union
(?:socios|miembros|afiliados) (?:de|en) (?:las )?(?:cooperativas de (?:ahorro y )?credito|uniones de credito) | credit union members
banco | bank
deposito | deposits

# The economy as a whole
pib | GDP
producto (?:interno|interior) bruto | gross domestic product
crecimiento economico | economic growth
economia | economy
crec(?:e|io) la economia | economy grew
recesion | recession
(?:gasto|consumo) (?:de los consumidores|personal|privado) | consumer spending

# Revisions and definitions
revision | revisions
revisad@ | revised
revis(?:o|aron) | revised
public(?:o|ado|ada|aron) (?:originalmente|inicialmente) | originally published
(?:originalmente|inicialmente) public(?:o|ado|ada|aron) | originally published
public(?:o|ado|ada|aron) por primera vez | first published
primera (?:publicacion|estimacion) | first published
primer (?:calculo|dato|informe) | first estimate
(?:dijo|dijeron|informo|informaron|anuncio|anunciaron|reporto|reportaron) (?:primero|al principio|inicialmente) | first said
(?:primero|al principio|inicialmente) (?:se )?(?:dijo|dijeron|informo|informaron|anuncio|anunciaron|reporto|reportaron) | first said
publicad@ | published
definicion | definition
(?:se )?define | defined
que (?:significa|quiere decir) | what is mean by
metodologia | methodology
como se (?:calcula|calculan) | how is calculated
como se (?:mide|miden) | how is measured
como (?:cuenta|cuentan|se cuenta|se cuentan) | how does the count as
glosario | glossary

# Weather, food and farms
temperatura | temperature
precipitacion | precipitation
lluvia | rain
llov(?:io|er) | rain
llueve | rain
lluvios@ | rainy
clima | climate
cambio climatico | climate change
calentamiento global | global warming
olas? de calor | heat wave
(?:que tan (?:calid@|caliente|calur@s@)|cuanto calor) | how hot
(?:que tan fri@|cuanto frio) | how cold
mas calid@ | warmest
mas caliente | hottest
mas calur@s@ | hottest
mas fri@ | coldest
mas sec@ | driest
mas lluvios@ | rainiest
sequia | drought
sequia severa | severe drought
sequia extrema | extreme drought
sequia excepcional | exceptional drought
peor sequia | worst drought
anormalmente sec@ | abnormally dry
nieve | snow
pronostico | forecast
precios? de (?:los )?(?:alimentos|comida)s? | food prices
precios? de la comida | food prices
alimento | food
comida | food
supermercado | grocery
(?:precios? de )?(?:los )?huevos | egg prices
(?:precios? de )?(?:la )?carne de res | beef prices
(?:precios? de )?(?:la )?leche | milk prices
inseguridad alimentaria | food insecurity
hambre | hunger
(?:permitirse|pagar|comprar) (?:la )?(?:comida|alimentos) | afford food
(?:comida|alimentos) suficientes? | enough food
suficientes? (?:comida|alimentos) | enough food
cupones? (?:de|para) (?:alimentos|comida) | food stamps
ayudas? para (?:la |comprar )?(?:alimentos|comida) | food stamps
estampillas? (?:de|para) (?:alimentos|comida) | food stamps
# Medicare, Medicaid and CHIP
beneficiari@ | beneficiary
(?:inscrit|afiliad)@s? (?:en|a) | enrolled in
inscripcion(?:es)? (?:en|a|de) (?:medicare) | medicare enrollment
inscripcion(?:es)? (?:en|a|de) (?:medicaid) | medicaid enrollment
(?:elegible|inscrit@)s? (?:para|en) ambos programas | dually eligible
programa de seguro (?:medico|de salud) (?:infantil|para ninos) | children's health insurance program
asistencia (?:alimentaria|nutricional) | food assistance
agricultura | agriculture
agricola | farm
agricultor(?:es)? | farmers
granja | farm
cultivo | crop
cosecha | harvest
ganado | livestock

# Education
titulos? universitarios? | college degree
(?:graduad@s?|licenciad@s?) universitari@s? | college graduates
maestria | master's degree
doctorado | doctorate
(?:diploma de )?(?:secundaria|bachillerato|preparatoria) | high school diploma

# Health insurance, retail sales, construction and release dates
seguros? (?:de salud|medicos?) | health insurance
(?:esta|estan|estaban) sin seguro(?: de salud| medico)? | are uninsured
sin seguro(?: de salud| medico)? | uninsured
atencion medica | health care
salud | health care
ventas? (?:minoristas?|al por menor|al detalle) | retail sales
ventas? (?:de|en) (?:las |los )?(?:tiendas?|comercios?|minoristas?) | retail sales
las ventas(?! de) | retail sales
ventas? de (?:casas?|viviendas?) | home sales
(?:ventas?|se vende|vende|comercio) (?:por internet|en linea|electronic[oa]s?) | e-commerce sales
venta | sales
permisos? de construccion | building permits
(?:viviendas? iniciadas?|inicios? de (?:viviendas?|construccion)) | housing starts
(?:casas|viviendas) nuevas | new homes
(?:se )?(?:empez|comenz)(?:o|aron) a construir | started
(?:se )?construy(?:o|en|eron) | built
gastos? (?:en|de) construccion | construction spending
calendario | calendar
calendario de publicaciones | release calendar
reunion(?:es)? | meeting
cuando (?:sale|salen|se publica|se publican|publican) | when is the release of
proxim@ | next
que dia (?:sale|salen|se publica|se publican|publican) | when is the release of
"""

# Words that only tie the others together.
SMALL_WORDS = {
    "a": "to", "al": "to the", "como": "how", "con": "with", "cual": "what",
    "cuales": "what", "cuando": "when", "cuanto": "how much", "cuanta": "how much",
    "cuantos": "how many", "cuantas": "how many", "de": "of", "del": "of the",
    "donde": "where", "e": "and", "el": "the", "en": "in", "es": "is", "esta": "is",
    "fue": "was", "fueron": "were", "ha": "has", "han": "have", "hay": "are there",
    "hubo": "were there", "la": "the", "las": "the", "lo": "the", "los": "the",
    "o": "or", "para": "for", "por": "by", "que": "that", "quien": "who", "se": "",
    "segun": "by", "quienes": "who", "sin": "without", "son": "are", "su": "its", "sus": "its",
    "tiene": "has", "tienen": "have", "un": "a", "una": "a", "y": "and",
}  # fmt: skip

PLACES = """
nueva york | New York
nueva jersey | New Jersey
nuev[oa] hampshire | New Hampshire
nuev[oa] mexico | New Mexico
carolina del norte | North Carolina
carolina del sur | South Carolina
dakota del norte | North Dakota
dakota del sur | South Dakota
virginia (?:occidental|del oeste) | West Virginia
luisiana | Louisiana
pensilvania | Pennsylvania
mis+is+ip+i | Mississippi
mis+uri | Missouri
tejas | Texas
hawai | Hawaii
filadelfia | Philadelphia
nueva orleans | New Orleans
californian@s | people in California
neoyorquin@s | people in New York
te[xj]an@s | people in Texas
floridan@s | people in Florida
distrito de columbia | District of Columbia
washington,? d\\. ?c\\. | Washington, DC
ciudad de nueva york | New York City
puerto rico | Puerto Rico
costa rica | Costa Rica
america latina | Latin America
islas virgenes(?: estadounidenses)? | U.S. Virgin Islands
afganistan | Afghanistan
alemania | Germany
arabia saudi(?:ta)? | Saudi Arabia
argelia | Algeria
azerbaiyan | Azerbaijan
bahrein | Bahrain
banglades(?:h)? | Bangladesh
belgica | Belgium
belice | Belize
bielorrusia | Belarus
birmania | Burma
bosnia y herzegovina | Bosnia and Herzegovina
brasil | Brazil
camboya | Cambodia
camerun | Cameroon
chipre | Cyprus
corea del norte | North Korea
corea del sur | South Korea
costa de marfil | Ivory Coast
croacia | Croatia
dinamarca | Denmark
egipto | Egypt
el salvador | El Salvador
emiratos arabes unidos | United Arab Emirates
eslovaquia | Slovakia
eslovenia | Slovenia
espana | Spain
etiopia | Ethiopia
filipinas | Philippines
finlandia | Finland
francia | France
grecia | Greece
groenlandia | Greenland
hungria | Hungary
irak | Iraq
irlanda | Ireland
islandia | Iceland
islas caiman | Cayman Islands
italia | Italy
japon | Japan
jordania | Jordan
kazajistan | Kazakhstan
kenia | Kenya
kirguistan | Kyrgyzstan
letonia | Latvia
libano | Lebanon
libia | Libya
lituania | Lithuania
luxemburgo | Luxembourg
macao | Macau
malasia | Malaysia
marruecos | Morocco
mauricio | Mauritius
moldavia | Moldova
noruega | Norway
nueva zelanda | New Zealand
paises bajos | Netherlands
holanda | Netherlands
papua nueva guinea | Papua New Guinea
polonia | Poland
reino unido | United Kingdom
inglaterra | United Kingdom
republica checa | Czech Republic
republica democratica del congo | Democratic Republic of Congo
republica dominicana | Dominican Republic
ruanda | Rwanda
rumania | Romania
rusia | Russia
sierra leona | Sierra Leone
singapur | Singapore
siria | Syria
sudafrica | South Africa
sudan del sur | South Sudan
suecia | Sweden
suiza | Switzerland
surinam | Suriname
tailandia | Thailand
tayikistan | Tajikistan
trinidad y tobago | Trinidad and Tobago
tunez | Tunisia
turquia | Turkey
ucrania | Ukraine
union europea | European Union
argentin(?:os?|as) | Argentinean
bolivian@ | Bolivian
brasilen@ | Brazilian
chilen@ | Chilean
chinos? | Chinese
colombian@ | Colombian
costarricense | Costa Rican
cuban@ | Cuban
dominican@ | Dominican
ecuatorian@ | Ecuadorian
filipinos? | Filipino
guatemaltec@ | Guatemalan
haitian@ | Haitian
honduren@ | Honduran
indios? | Indian
mexican@ | Mexican
nicaraguense | Nicaraguan
panamen@ | Panamanian
paraguay@ | Paraguayan
peruan@ | Peruvian
puertorriquen@ | Puerto Rican
salvadoren@ | Salvadoran
uruguay@ | Uruguayan
venezolan@ | Venezuelan
"""

# Spanish words here that are also English words or common in names.
ALSO_ENGLISH = {"a", "federal", "mayo", "mayor", "tornado", "cancer", "son"}
ENGLISH_SMALL_WORDS = {
    "and", "are", "by", "did", "do", "does", "for", "from", "how", "in", "is", "many",
    "much", "of", "on", "the", "to", "was", "were", "what", "which", "who", "with",
}  # fmt: skip

_NAME = r"[A-Z][\w'.-]*(?: [A-Z][\w'.-]*){0,2}"
# "Which county of Texas" names no county.
COUNTY = re.compile(
    rf"(?<!\b[Qq]ue )\b(?:[Ee]l )?[Cc]ondado de ({_NAME})"
    r"(?:(?:,? (?:en|de)|,)(?: el)?(?: estado de)? (?=[A-Z]))?"
)
COUNTIES = re.compile(
    rf"\b(?:[Ll]os )?[Cc]ondados de ({_NAME}(?:(?:, | [yeo] ){_NAME})+)"
)


class _Entry(NamedTuple):
    pattern: str
    english: str


def _any_form(word: str) -> str:
    """The word or its plural: 'tasa' and 'tasas', 'hogar' and 'hogares'."""
    if not re.fullmatch(r"[a-z]{4,}|[a-z]{3,}@", word):
        return word.replace("@", "[oa]")
    plural = "s?" if word[-1] in "aeio@" else "(?:es)?"
    return word.replace("@", "[oa]") + plural


def _read(table: str) -> list[_Entry]:
    entries = []
    for line in table.splitlines():
        # " | " divides the entry: the bars inside a pattern have no spaces.
        spanish, bar, english = line.partition(" | ")
        if bar:
            words = [_any_form(word) for word in spanish.split(" ")]
            entries.append(_Entry(" ".join(words), english))
    return entries


def _required(pattern: str) -> tuple[int, int]:
    """Words and letters a match must have: optional parts do not count."""
    while (shorter := re.sub(r"\(\?:[^()]*\)\?", "", pattern)) != pattern:
        pattern = shorter
    return pattern.count(" "), len(pattern)


# The first entry that fits is used, so the ones that ask for more come first.
_ENTRIES = sorted(
    [
        *_read(WORDS),
        *_read(PLACES),
        *(_Entry(word, english) for word, english in SMALL_WORDS.items()),
    ],
    key=lambda entry: _required(entry.pattern),
    reverse=True,
)
_KNOWN = re.compile(
    r"(?<!\w)(?:" + "|".join(f"({e.pattern})" for e in _ENTRIES) + r")(?!\w)"
)
_ENGLISH = ENGLISH_SMALL_WORDS | {
    word
    for entry in _read(WORDS)
    for word in re.findall(r"[a-z]{4,}", entry.english.lower())
    if not _KNOWN.fullmatch(word)
}


def _without_accents(text: str) -> str:
    """'población' -> 'poblacion'. It keeps ñ, which some names of counties have."""
    marked = unicodedata.normalize("NFD", text)
    return unicodedata.normalize("NFC", re.sub("[\u0300\u0301\u0308]", "", marked))


def is_spanish(question: str) -> bool:
    if re.search("[¿¡]", question):
        return True
    text = _without_accents(question).lower().replace("ñ", "n")
    found = [m[0] for m in _KNOWN.finditer(text) if m[0] not in ALSO_ENGLISH]
    if all(word in SMALL_WORDS for word in found):
        return False
    spanish = sum(len(match.split()) for match in found)
    english = sum(word in _ENGLISH for word in re.findall(r"[a-z]+", text))
    return spanish > english


def _translate(text: str, *, starts: bool, shouting: bool) -> str:
    lowered = text.lower().replace("ñ", "n")
    if len(lowered) != len(text):
        return text
    parts: list[str] = []
    end = 0
    for match in _KNOWN.finditer(lowered):
        found = text[match.start() : match.end()]
        if match[0] in SMALL_WORDS:
            # "LA" is Louisiana, and the "Los" of "Los Angeles" is part of a name.
            first = starts and not re.search(r"\w", text[: match.start()])
            if found[0].isupper() and not (first or shouting):
                continue
            if len(found) > 1 and found.isupper() and not shouting:
                continue
        english = _ENTRIES[(match.lastindex or 1) - 1][1]
        # The same word in both languages keeps its capital: "Navy Federal" is a name.
        parts += [text[end : match.start()], found if english == match[0] else english]
        end = match.end()
    return "".join([*parts, text[end:]])


def to_english(question: str) -> str:
    """The question in the planner's words, or as it is when it is not in Spanish."""
    if not is_spanish(question):
        return question
    text = _without_accents(question)
    shouting = text.isupper()
    # "desde el año 2018" is "desde 2018".
    text = re.sub(r"\b(?:(el|del|al) )?año (?=(?:19|20)\d\d)", r"\1 ", text)
    text = re.sub(
        r"\b(desde|hasta|en) +el +(?=(?:19|20)\d\d)", r"\1 ", text, flags=re.IGNORECASE
    )
    # "de 2008 a 2010" is a span, and "los 10 estados" asks for a ranking.
    text = re.sub(
        r"\b[Dd]el? +((?:19|20)\d\d) al? ((?:19|20)\d\d)", r"from \1 to \2", text
    )
    text = re.sub(
        r"\b[Ll]os (\d+|tres|cinco|diez|veinte) (?=estados|condados)", r"top \1 ", text
    )
    text = COUNTIES.sub(
        lambda match: re.sub(r" (?:y|e|o) ", " and ", match[1]) + " counties", text
    )
    parts: list[str] = []
    end = 0
    # The name of a county stays as it is: "El Paso" is not "the Paso".
    for county in COUNTY.finditer(text):
        before = text[end : county.start()]
        parts.append(_translate(before, starts=not parts, shouting=shouting))
        comma = ", " if not county[0].endswith(county[1]) else ""
        parts.append(f"{county[1]} County{comma}")
        end = county.end()
    parts.append(_translate(text[end:], starts=not parts, shouting=shouting))
    return " ".join("".join(parts).replace("¿", "").replace("¡", "").split())
