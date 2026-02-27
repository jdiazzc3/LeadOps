from typing import Optional, Dict, Any, List
from fastapi import Response

from core.logging_config import logger
from services.whatsapp_service import send_text_message, send_media_message, send_location_message, send_template_message
from utils.whatsapp_formatter import process_text_for_whatsapp

async def send_text(wa_id: str, content: str, phone_number_id: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje de texto simple a través de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        content: Texto del mensaje
        phone_number_id: ID del número de teléfono específico a usar (opcional)
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        # Procesar el texto para asegurar que esté formateado correctamente para WhatsApp
        formatted_content = process_text_for_whatsapp(content)
        return await send_text_message(wa_id=wa_id, content=formatted_content, phone_number_id=phone_number_id)
    except Exception as e:
        logger.error(f"Error en send_text: {str(e)}")
        return None

async def send_document(wa_id: str, document_url: str, filename: str = None, caption: str = None, phone_number_id: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía un documento a través de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        document_url: URL del documento
        filename: Nombre del archivo
        caption: Texto opcional que acompaña al documento
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        # Si hay un caption y filename, los combinamos
        #effective_caption = caption
        #if filename and not caption:
            #effective_caption = filename
        #elif filename and caption:
            #effective_caption = f"{caption}\n{filename}"
            
        return await send_media_message(
            wa_id=wa_id,
            media_url=document_url,
            media_type="document",
            filename=filename,
            caption=caption,
            phone_number_id=phone_number_id
        )
    except Exception as e:
        logger.error(f"Error en send_document: {str(e)}")
        return None

async def send_image(wa_id: str, image_url: str, caption: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía una imagen a través de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        image_url: URL de la imagen
        caption: Texto opcional que acompaña a la imagen
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        return await send_media_message(
            wa_id=wa_id,
            media_url=image_url,
            media_type="image",
            caption=caption
        )
    except Exception as e:
        logger.error(f"Error en send_image: {str(e)}")
        return None

async def send_video(wa_id: str, video_url: str, caption: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía un video a través de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        video_url: URL del video
        caption: Texto opcional que acompaña al video
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        return await send_media_message(
            wa_id=wa_id,
            media_url=video_url,
            media_type="video",
            caption=caption
        )
    except Exception as e:
        logger.error(f"Error en send_video: {str(e)}")
        return None

async def send_audio(wa_id: str, audio_url: str) -> Optional[Dict[str, Any]]:
    """
    Envía un audio a través de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        audio_url: URL del audio
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        return await send_media_message(
            wa_id=wa_id,
            media_url=audio_url,
            media_type="audio"
        )
    except Exception as e:
        logger.error(f"Error en send_audio: {str(e)}")
        return None

async def send_location(wa_id: str, latitude: float, longitude: float, name: str = None, address: str = None, phone_number_id: str = None) -> Optional[Dict[str, Any]]:
    """
    Envía una ubicación a través de WhatsApp.
    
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
        return await send_location_message(
            wa_id=wa_id,
            latitude=latitude,
            longitude=longitude,
            name=name,
            address=address,
            phone_number_id=phone_number_id
        )
    except Exception as e:
        logger.error(f"Error en send_location: {str(e)}")
        return None

async def send_template(wa_id: str, template_name: str, language: str = "es", components: List[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """
    Envía un mensaje de plantilla a través de WhatsApp.
    
    Args:
        wa_id: ID de WhatsApp del destinatario
        template_name: Nombre de la plantilla
        language: Código de idioma de la plantilla
        components: Componentes de la plantilla (parámetros, botones, etc.)
        
    Returns:
        La respuesta de la API o None en caso de error
    """
    try:
        return await send_template_message(
            wa_id=wa_id,
            template_name=template_name,
            language=language,
            components=components
        )
    except Exception as e:
        logger.error(f"Error en send_template: {str(e)}")
        return None 