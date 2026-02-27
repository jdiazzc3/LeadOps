import inspect
import re
import pytz
import phonenumbers
import unicodedata

from datetime import  datetime

def limpiar_numero(phone_number: str):

    try:
        # Asegurar que el número comienza con '+'
        if not phone_number.startswith("+"):
            phone_number = f"+{phone_number}"

        # Parsear el número
        parsed_number = phonenumbers.parse(phone_number, None)

        # Validar si es un número real
        if not phonenumbers.is_valid_number(parsed_number):
            return None

        # Extraer solo el número sin el código de país
        numero_limpio = str(parsed_number.national_number)

        return numero_limpio
    except phonenumbers.NumberParseException:
        return None

def obtener_nombre_variable(var):
    frame = inspect.currentframe().f_back  # Accede al marco de ejecución anterior
    variables = {k: v for k, v in frame.f_locals.items() if v is var}
    return list(variables.keys())[0] if variables else None

def get_weekday():
    dias = ['lunes', 'martes', 'miércoles', 'jueves', 'viernes', 'sábado', 'domingo']
    meses = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre']

    # Configurar la zona horaria de Bogotá
    timezone = pytz.timezone('America/Bogota')
    ahora = datetime.now(timezone)

    # Obtener el número del día de la semana
    numero_dia = ahora.weekday()
    
    # Formatear la fecha completa con hora
    fecha_formateada = f"{dias[numero_dia]} {ahora.day} de {meses[ahora.month - 1]} de {ahora.year} - {ahora.strftime('%I:%M %p')}"

    return fecha_formateada


def extract_numeric(text: str) -> int | None:
    """
    Extrae un valor numérico de un texto que puede contener:
      - Separadores de miles (puntos, comas, espacios)
      - Sufijos indicando millones: 'M', 'm', 'mill', 'millns', etc.
      - Palabras para números del 0 al 20
      - Texto 'millón', 'millones' con o sin tilde
      - Expresiones 'y medio' para 0.5
      - Símbolos monetarios o letras (COP, $, etc.)
    Devuelve un entero con el valor en COP, o None si no logra parsear.
    """
    if not isinstance(text, str):
        return None

    txt = text.strip().lower()
    # eliminar acentos para facilitar matching
    txt = unicodedata.normalize('NFD', txt)
    txt = re.sub(r'[\u0300-\u036f]', '', txt)
    
    # Diccionario de palabras a números extendido
    words_to_num = {
        "un": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4,
        "cinco": 5, "seis": 6, "siete": 7, "ocho": 8,
        "nueve": 9, "diez": 10, "once": 11, "doce": 12, 
        "trece": 13, "catorce": 14, "quince": 15,
        "dieciseis": 16, "diecisiete": 17, "dieciocho": 18,
        "diecinueve": 19, "veinte": 20, "veintiun": 21,
        "veintiuno": 21, "veintidos": 22
    }

    # 1) Detectar patrones de 'millón(es)' con palabra o dígito
    match = re.search(
        r'(?P<base>\d+[\d\.,]*|(?:' + '|'.join(words_to_num.keys()) + r'))'
        r'(?:\s+y\s+medio)?\s+mill(?:one?s?|\.?)?',
        txt
    )
    if match:
        base = match.group("base")
        # detectar si 'medio'
        medio = "y medio" in match.group(0)
        # si base es palabra, convertir
        if base in words_to_num:
            value = words_to_num[base] + (0.5 if medio else 0)
        else:
            # limpiar puntos/comas pero preservar decimal coma
            cleaned = base.replace('.', '').replace(',', '.')
            try:
                value = float(cleaned)
            except:
                value = None
        if value is None:
            return None
        return int(value * 1_000_000)

    # 2) Patrones de abreviaciones de millones: 5M, 5 mill, 5 millns, etc.
    # Buscar cualquier abreviatura común de millones
    match_abbr = re.search(r'(\d+[\d\.,]*)\s*(?:m|mill|millns|millones|m\.)\b', txt, re.IGNORECASE)
    if match_abbr:
        num = match_abbr.group(1).replace('.', '').replace(',', '.')
        try:
            value = float(num)
        except:
            return None
        return int(value * 1_000_000)

    # 3) Patrón sufijo 'm' abreviado (e.g. "2m" o "1.5m")
    match_m = re.search(r'(\d+[\d\.,]*)\s*m\b', txt)
    if match_m:
        num = match_m.group(1).replace('.', '').replace(',', '.')
        try:
            value = float(num)
        except:
            return None
        return int(value * 1_000_000)
    
    # 4) Detectar notación científica: 1.5e6, 1e7, etc.
    match_sci = re.search(r'(\d+[\d\.,]*e[+-]?\d+)', txt, re.IGNORECASE)
    if match_sci:
        try:
            value = float(match_sci.group(1).replace(',', '.'))
            return int(value)
        except:
            pass

    # 5) Extraer número directo (sin millones)
    # Quitar todo excepto dígitos, puntos y comas
    cleaned = re.sub(r'[^0-9\.,]', '', text)
    if not cleaned:
        return None
    
    # Manejar casos con múltiples puntos/comas
    # Asumimos que el último separador es decimal si hay múltiples
    if cleaned.count('.') > 1 or cleaned.count(',') > 1:
        last_dot = cleaned.rfind('.')
        last_comma = cleaned.rfind(',')
        
        # El separador más a la derecha probablemente es decimal
        if last_dot > last_comma:
            # Eliminar todos los puntos excepto el último
            cleaned = cleaned.replace('.', '', cleaned.count('.') - 1)
            # Eliminar todas las comas
            cleaned = cleaned.replace(',', '')
        else:
            # Eliminar todos los puntos
            cleaned = cleaned.replace('.', '')
            # Eliminar todas las comas excepto la última
            cleaned = cleaned.replace(',', '', cleaned.count(',') - 1)
            # Convertir la última coma en punto decimal
            cleaned = cleaned.replace(',', '.')
    else:
        # Caso simple: un único separador
        cleaned = cleaned.replace('.', '').replace(',', '.')
    
    try:
        return int(float(cleaned))
    except ValueError:
        return None