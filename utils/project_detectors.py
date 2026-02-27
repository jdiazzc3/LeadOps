import re

def is_jardines_project(response: str) -> bool:
    keywords = ['jardines del valle', 'jardines']
    return any(keyword in response.lower() for keyword in keywords)

def is_sala_ventas(response: str) -> bool:
    keywords = ['sala de ventas', 'sala', 'ventas']
    return any(keyword in response.lower() for keyword in keywords)

def is_brochure_request(response: str) -> bool:
    keywords = ['brochure', 'folleto', 'planos', 'adjunto', 'presentaci', 'pdf', 'catalogo', 'catálogo', 'ficha técnica', 'ficha tecnica']
    return any(keyword in response.lower() for keyword in keywords)

def is_location_request(response):
    keywords = ['mapa', 'map', 'ubicación', 'ubicacion', 'donde queda', 'donde está', 'donde esta', 'dirección', 'direccion', 'cómo llego', 'como llego', 'cómo llegar', 'como llegar']
    return any(keyword in response.lower() for keyword in keywords)

def is_virtual_request(text: str) -> bool:
    trigger_phrases = [
        "te comparto el link de agendamiento para tu videollamada",
        "a continuación te comparto el link de agendamiento para tu videollamada"
    ]
    return any(phrase in text.lower() for phrase in trigger_phrases)

def is_presencial_request(text: str) -> bool:
    trigger_phrases = [
        "te comparto el link de agendamiento para tu visita presencial",
        "a continuación te comparto el link de agendamiento para tu visita presencial"
    ]
    return any(phrase in text.lower() for phrase in trigger_phrases)

def is_asesor_request(text: str) -> str:
    text = text.lower()
    text = re.sub(r'\s+', ' ', text)
    text = text.strip()
    trigger_phrases = [
        "¡gracias por comunicarte con nosotros!",
        "Un asesor de nuestro equipo te llamará muy pronto para darte atención personalizada."
    ]
    return any(phrase in text for phrase in trigger_phrases)
