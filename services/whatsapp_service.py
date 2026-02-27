import logging
import httpx
from typing import Optional, Dict, Any, List
from core.logging_config import logger
from core.config import settings

async def send_message(data: Dict[str, Any], phone_number_id: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje a través de la API de WhatsApp.
    
    Args:
        data: Diccionario con los datos del mensaje a enviar según el formato de la API de WhatsApp
        phone_number_id: ID del número de teléfono específico a usar (opcional)
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    logger.info(f"Enviando mensaje: {data}")
    
    used_phone_id = phone_number_id or settings.PHONE_NUMBER_ID
    logger.info(f"📱 Enviando desde (ID: {used_phone_id})")
    
    headers = {
        "Content-type": "application/json",
        "Authorization": f"Bearer {settings.ACCESS_TOKEN}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/"
    }
    url = f"https://graph.facebook.com/{settings.VERSION}/{used_phone_id}/messages"
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(url, json=data, headers=headers)
            if response.status_code >= 400:
                logger.error(f"Error al enviar mensaje: Status {response.status_code}, Error: {response.text}")
                return None
            
            logger.info(f"Mensaje enviado con éxito. Status: {response.status_code}")
            response_data = response.json()
            return response_data
    except httpx.TimeoutException:
        logger.error("Timeout ocurrido al enviar mensaje")
        return None
    except httpx.HTTPError as e:
        logger.error(f"Error en la solicitud HTTP: {e}")
        return None
    except Exception as e:
        logger.error(f"Error inesperado al enviar mensaje: {e}")
        return None

async def send_text_message(wa_id: str, content: str, phone_number_id: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje de texto simple a través de la API de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        content: Texto del mensaje
        phone_number_id: ID del número de teléfono específico a usar (opcional)
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        data = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": wa_id,
            "type": "text",
            "text": {
                "body": content
            }
        }
        return await send_message(data, phone_number_id)
    except Exception as e:
        logger.error(f"Error en send_text_message: {str(e)}")
        return None

async def send_media_message(wa_id: str, media_url: str, media_type: str, filename: str = None, caption: str = None, phone_number_id: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje con media (imagen, documento, video, audio) a través de la API de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        media_url: URL del archivo multimedia
        media_type: Tipo de media (image, document, video, audio)
        caption: Texto opcional que acompaña al media
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        data = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": wa_id,
            "type": media_type,
            media_type: {
                "link": media_url
            }
        }
        
        if filename:
            data["document"]["filename"] = filename
            
        # Agregar caption si está disponible y el tipo de media lo soporta
        if caption and media_type in ["image", "video", "document"]:
            data[media_type]["caption"] = caption
            
        return await send_message(data, phone_number_id)
    except Exception as e:
        logger.error(f"Error en send_media_message: {str(e)}")
        return None

async def send_location_message(wa_id: str, latitude: float, longitude: float, name: str = None, address: str = None, phone_number_id: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje de ubicación a través de la API de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        latitude: Latitud de la ubicación
        longitude: Longitud de la ubicación
        name: Nombre opcional de la ubicación
        address: Dirección opcional de la ubicación
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        location_data = {
            "latitude": latitude,
            "longitude": longitude
        }
        
        if name:
            location_data["name"] = name
        
        if address:
            location_data["address"] = address
            
        data = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": wa_id,
            "type": "location",
            "location": location_data
        }
        
        return await send_message(data, phone_number_id)
    except Exception as e:
        logger.error(f"Error en send_location_message: {str(e)}")
        return None

async def send_template_message(wa_id: str, template_name: str, language: str = "es", components: List[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje de plantilla a través de la API de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        template_name: Nombre de la plantilla
        language: Código de idioma de la plantilla
        components: Componentes de la plantilla (parámetros, botones, etc.)
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        template_data = {
            "name": template_name,
            "language": {
                "code": language
            }
        }
        
        if components:
            template_data["components"] = components
            
        data = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": wa_id,
            "type": "template",
            "template": template_data
        }
        
        return await send_message(data)
    except Exception as e:
        logger.error(f"Error en send_template_message: {str(e)}")
        return None

async def mark_message_as_read(message_id: str, phone_number_id: str = None) -> bool:
    """
    Marca un mensaje como leído en WhatsApp.
    
    Args:
        message_id: ID del mensaje a marcar como leído
        phone_number_id: ID del número de teléfono específico a usar (opcional)
        
    Returns:
        True si se marcó correctamente, False en caso contrario
    """
    logger.info(f"Marcando mensaje como leído: {message_id}")
    
    used_phone_id = phone_number_id or settings.PHONE_NUMBER_ID
    logger.info(f"📱 Marcando como leído desde (ID: {used_phone_id})")
    
    url = f"https://graph.facebook.com/{settings.VERSION}/{used_phone_id}/messages"
    
    payload = {
        "messaging_product": "whatsapp",
        "message_id": message_id,
        "status": "read"
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.ACCESS_TOKEN}"
    }
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            if response.status_code >= 400:
                logger.error(f"Error al marcar mensaje como leído: {message_id}. Status: {response.status_code}, Error: {response.text}")
                return False
            logger.info(f"Mensaje {message_id} marcado como leído.")
            return True
    except httpx.TimeoutException:
        logger.error(f"Timeout al marcar mensaje como leído: {message_id}")
        return False
    except httpx.HTTPError as e:
        logger.error(f"Error al marcar mensaje como leído: {message_id}. Error: {e}")
        return False
    except Exception as e:
        logger.error(f"Error inesperado al marcar mensaje como leído: {message_id}. Error: {e}")
        return False

async def get_media_url(media_id: str) -> Optional[str]:
    """
    Obtiene la URL temporal de descarga para un archivo multimedia.
    
    Args:
        media_id: ID del archivo multimedia
        
    Returns:
        URL temporal del archivo multimedia o None en caso de error
    """
    media_endpoint = f"https://graph.facebook.com/{settings.VERSION}/{media_id}"
    headers = {
        "Authorization": f"Bearer {settings.ACCESS_TOKEN}",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/115.0.0.0 Safari/537.36"
    }
    
    logger.info(f"Solicitando URL de descarga temporal para media_id: {media_id}")
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(media_endpoint, headers=headers)
            # Registro del status y texto de respuesta para debug
            response_text = response.text
            logger.debug(f"Respuesta de la API: {response.status_code} - {response_text}")
            
            if response.status_code == 200:
                try:
                    data = response.json()
                    logger.debug(f"Respuesta JSON: {data}")
                    if 'url' in data:
                        media_url = data['url']
                        if media_url:
                            logger.info(f"URL de descarga temporal obtenida: {media_url}")
                            mime_type = data.get('mime_type', '')
                            logger.info(f"Tipo de medio: {mime_type}")
                            return media_url
                        else:
                            logger.error("La URL de descarga temporal está vacía.")
                            return None
                    else:
                        logger.error(f"No se encontró la clave 'url' en la respuesta: {data}")
                        return None
                except Exception as e:
                    logger.error(f"Error al parsear JSON: {e}")
                    return None
            else:
                logger.error(f"Fallo al obtener la URL de descarga: {response.status_code} - {response_text}")
                return None
    except httpx.HTTPError as e:
        logger.error(f"Exception durante la solicitud de media_endpoint: {e}")
        return None

async def download_media(media_url: str) -> Optional[bytes]:
    """
    Descarga un archivo multimedia desde una URL temporal.
    
    Args:
        media_url: URL temporal del archivo multimedia
        
    Returns:
        Contenido del archivo en bytes o None en caso de error
    """
    headers = {
        "Authorization": f"Bearer {settings.ACCESS_TOKEN}"
    }
    
    logger.info(f"Descargando archivo multimedia desde URL temporal")
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(media_url, headers=headers)
            if response.status_code == 200:
                content = response.content
                logger.info(f"Archivo multimedia descargado correctamente: {len(content)} bytes")
                return content
            else:
                response_text = response.text
                logger.error(f"Error al descargar archivo multimedia: {response.status_code} - {response_text}")
                return None
    except httpx.HTTPError as e:
        logger.error(f"Error al descargar archivo multimedia: {e}")
        return None
    except Exception as e:
        logger.error(f"Error inesperado al descargar archivo multimedia: {e}")
        return None 