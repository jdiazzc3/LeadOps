import re
from typing import Dict, Any, Optional
from core.logging_config import logger
from services.openai_service import transcribe_voice_message
from services.whatsapp_service import get_media_url, download_media
import tempfile
import os

def process_text_for_whatsapp(text: str):
    """
    Procesa el texto para asegurar que esté formateado correctamente para WhatsApp.
    
    Args:
        text: Texto a procesar
        
    Returns:
        Texto formateado para WhatsApp
    """
    # Remove brackets
    text = clear_url(text)
    
    text = re.sub(r"\*", "", text)
    
    whatsapp_style_text = wrap_hash_lines_in_asterisks(text)
    return whatsapp_style_text

def clear_url(text: str) -> str:
    """
    Reemplaza cualquier cadena del tipo [Texto](https://algo)
    por la pura URL, manteniendo el resto del mensaje tal como está.
    """
    pattern = r'\[([^\]]+)\]\((https?://[^\)]+)\)'
    return re.sub(pattern, r'\2', text)

def wrap_hash_lines_in_asterisks(text: str) -> str:
    """
    Busca líneas que comiencen con uno o más caracteres '#',
    elimina dichos '#' y envuelve el resto de la línea en *asteriscos*.
    
    Args:
        text: Texto con posibles líneas que comiencen con #
        
    Returns:
        Texto con las líneas que comenzaban con # ahora envueltas en asteriscos
    """
    pattern = r'(?m)^(#+)\s*(.*)$'
    
    def replacer(match):
        # match.group(1) es la parte con # (uno o más), pero no la necesitamos
        line_content = match.group(2)  # el texto tras los # y espacios
        return f"*{line_content}*"     # lo envolvemos en un par de asteriscos
    
    return re.sub(pattern, replacer, text)

def is_valid_whatsapp_message(body: Dict[str, Any]) -> bool:
    """
    Verifica si un body de petición tiene una estructura válida de mensaje de WhatsApp.
    
    Args:
        body: Cuerpo de la petición a validar
        
    Returns:
        True si el mensaje tiene una estructura válida, False en caso contrario
    """
    try:
        # Si el body tiene mensajes, es válido
        if body.get("object") and body.get("entry"):
            entry = body["entry"][0]
            if "changes" in entry and entry["changes"][0].get("value"):
                value = entry["changes"][0]["value"]
                if "messages" in value:
                    return True
                # También puedes considerar válidos los updates de estado
                elif "statuses" in value:
                    return True
        return False
    except (IndexError, AttributeError):
        return False
    
async def get_message_body(message: Dict[str, Any]) -> str:
    """
    Extrae el contenido de un mensaje de WhatsApp según su tipo.
    
    Args:
        message: Mensaje de WhatsApp
        
    Returns:
        Contenido del mensaje como texto
    """
    message_type = message.get("type")

    if message_type == "text":
        return message["text"]["body"]
    
    elif message_type == "button":
        return message["button"]["payload"]
    
    elif message_type == "interactive":
        interactive_obj = message.get("interactive", {})
        button_reply = interactive_obj.get("button_reply", {})
        return button_reply.get("id")
    
    elif message_type == "audio":
        media_id = message["audio"]["id"]
        # Aquí se await la función asíncrona para obtener la transcripción.
        
        # Obtener la URL del audio
        media_url = await get_media_url(media_id)
        if not media_url:
            logger.error(f"❌ No se pudo obtener la URL del audio: {media_id}")
            return "Error al procesar mensaje de audio"
        
        # Descargar el audio
        audio_content = await download_media(media_url)
        if not audio_content:
            logger.error(f"❌ No se pudo descargar el audio: {media_id}")
            return "Error al descargar mensaje de audio"
        
        # Guardar el audio temporalmente
        with tempfile.NamedTemporaryFile(delete=False, suffix=".ogg") as temp_audio:
            temp_audio.write(audio_content)
            temp_audio_path = temp_audio.name
        
        try:
            transcription = await transcribe_voice_message(temp_audio_path)
            if transcription:
                logger.info(f"🎤 Audio transcrito: {transcription}")
                return transcription
            else:
                logger.error(f"❌ No se pudo transcribir el audio: {media_id}")
                return "Error al transcribir mensaje de audio"
        finally:
            # Limpiar archivos temporales
            if os.path.exists(temp_audio_path):
                os.unlink(temp_audio_path)
    
    else:
        return "Mensaje de tipo no soportado" 
    
def get_contact_name(data: dict) -> Optional[str]:
    try:
        contacts = data.get("entry", [{}])[0].get("changes", [{}])[0].get("value", {}).get("contacts", [])
        if contacts and len(contacts) > 0:
            name_client = contacts[0].get("profile", {}).get("name")
            if name_client:
                return name_client.upper()
    except Exception as e:
        logger.warning(f"Error al extraer el nombre del contacto: {e}")
        return None
    return None