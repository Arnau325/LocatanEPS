EU_COUNTRIES = {
    "AT": "Austria",
    "BE": "Bélgica",
    "BG": "Bulgaria",
    "CY": "Chipre",
    "CZ": "Chequia",
    "DE": "Alemania",
    "DK": "Dinamarca",
    "EE": "Estonia",
    "EL": "Grecia",
    "ES": "España",
    "FI": "Finlandia",
    "FR": "Francia",
    "HR": "Croacia",
    "HU": "Hungría",
    "IE": "Irlanda",
    "IT": "Italia",
    "LT": "Lituania",
    "LU": "Luxemburgo",
    "LV": "Letonia",
    "MT": "Malta",
    "NL": "Países Bajos",
    "PL": "Polonia",
    "PT": "Portugal",
    "RO": "Rumanía",
    "SE": "Suecia",
    "SI": "Eslovenia",
    "SK": "Eslovaquia",
}

# Países del EEE fuera de la UE incorporados de forma explícita tras revisar su cobertura NUTS.
EXTRA_COUNTRIES = {"NO": "Noruega"}

SUPPORTED_COUNTRIES = {**EU_COUNTRIES, **EXTRA_COUNTRIES}

# Agrupaciones ofrecidas antes de los países individuales, de mayor a menor alcance.
TERRITORY_GROUPS = (
    ("EU27_NO", "UE-27 + Noruega", tuple(SUPPORTED_COUNTRIES)),
    ("EU27", "Unión Europea (UE-27)", tuple(EU_COUNTRIES)),
)
