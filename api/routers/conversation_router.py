from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
import re
from typing import List
from datetime import datetime, timedelta, timezone
from core.openai_config import client as openai_client
from core.logging_config import logger

router = APIRouter()

# Meses en abreviatura en español
MONTH_SHORT_ES = {
    1: 'Ene.', 2: 'Feb.', 3: 'Mar.', 4: 'Abr.', 5: 'May.', 6: 'Jun.',
    7: 'Jul.', 8: 'Ago.', 9: 'Sep.', 10: 'Oct.', 11: 'Nov.', 12: 'Dic.'
}

def process_text_for_whatsapp(text: str) -> str:
    """Procesa el texto para formato HTML con estilos de WhatsApp"""
    # Eliminar patrones entre corchetes 【 】 si existieran
    pattern_brackets = r"\【.*?\】"
    text = re.sub(pattern_brackets, "", text).strip()

    # Convertir links del formato [texto](url) a <a href="url">texto</a>
    pattern_links = r"\[(.*?)\]\((.*?)\)"
    text = re.sub(pattern_links, r'<a href="\2" target="_blank">\1</a>', text)

    # Convertir **texto** a <b>texto</b>
    text = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', text)
    # Convertir *texto* a <b>texto</b>
    text = re.sub(r'\*(.*?)\*', r'<b>\1</b>', text)

    return text

async def get_all_chatbot_messages(thread_id: str) -> List:
    """Obtiene todos los mensajes de un thread de OpenAI"""
    all_messages = []
    limit = 100  # Máximo permitido por solicitud
    after = None

    while True:
        try:
            if after:
                response = await openai_client.beta.threads.messages.list(
                    thread_id=thread_id,
                    limit=limit,
                    after=after
                )
            else:
                response = await openai_client.beta.threads.messages.list(
                    thread_id=thread_id,
                    limit=limit
                )

            fetched_messages = response.data
            all_messages.extend(fetched_messages)

            if not getattr(response, 'has_more', False):
                break

            after = fetched_messages[-1].id if fetched_messages else None

        except Exception as e:
            logger.error(f"⚠️ Error al obtener mensajes: {e}")
            break

    return all_messages

def get_full_text_content(message) -> str:
    """Extrae el contenido de texto completo de un mensaje"""
    if message.content:
        texts = [block.text.value.strip() for block in message.content if block.type == 'text']
        return "\n".join(texts) if texts else "[Mensaje sin contenido de texto]"
    return "[Mensaje vacío]"

def format_timestamp(timestamp):
    # Convertir timestamp a datetime en UTC
    dt_utc = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    # Ajustar a GMT-5
    dt_colombia = dt_utc.astimezone(timezone(timedelta(hours=-5)))
    
    day = dt_colombia.day
    month_name_es = MONTH_SHORT_ES[dt_colombia.month]
    year = dt_colombia.year
    hour_24 = dt_colombia.hour
    minute = dt_colombia.minute
    ampm = "am" if hour_24 < 12 else "pm"
    hour_12 = hour_24 % 12
    if hour_12 == 0:
        hour_12 = 12
    formatted_time = f"{month_name_es} {day} de {year} - {hour_12}:{minute:02d} {ampm}"
    return formatted_time

def format_conversation_html(messages: List) -> str:
    """Genera HTML formateado estilo WhatsApp para la conversación"""
    # Ordenar cronológicamente
    sorted_messages = sorted(messages, key=lambda msg: msg.created_at)

    html = """
<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<style>
    body {
        font-family: sans-serif;
        background-color: #ECE5DD;
        margin: 0;
        padding: 0;
    }
    .chat-container {
        max-width: 600px;
        margin: 0 auto;
        background-color: #FFFFFF;
        display: flex;
        flex-direction: column;
        height: 100vh;
    }
    .header {
        background-color: #075E54;
        color: #FFFFFF;
        padding: 10px;
        text-align: center;
        font-weight: bold;
    }
    .messages {
        flex: 1;
        overflow-y: auto;
        padding: 20px;
        display: flex;
        flex-direction: column;
    }
    .message-row {
        display: flex;
        align-items: flex-start;
        margin-bottom: 10px;
        max-width: 100%;
    }
    .message-lead {
        background-color: #FFFFFF;
        border: 1px solid #ccc;
        border-radius: 8px;
        padding: 8px 10px;
        max-width: 70%;
        font-size: 14px;
        line-height: 1.3;
        word-wrap: break-word;
    }
    .message-laura {
        background-color: #DCF8C6;
        border-radius: 8px;
        padding: 8px 10px;
        max-width: 70%;
        font-size: 14px;
        line-height: 1.3;
        word-wrap: break-word;
    }
    .time-stamp {
        font-size: 11px;
        color: #555;
        margin-top: 5px;
    }

    .avatar-container {
        display: flex;
        flex-direction: column;
        align-items: center;
    }

    .avatar {
        width: 30px;
        height: 30px;
        border-radius: 50%;
        background-color: #ddd;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 18px;
        margin: 0 5px;
    }

    .avatar-name {
        font-size: 11px;
        margin-top: 2px;
        color: #333;
    }

    /* Lead (Izquierda) */
    .lead-row {
        justify-content: flex-start;
    }

    .lead-row .avatar-container {
        order: 1;
        margin-right: 5px;
    }

    .lead-row .message-lead {
        order: 2;
    }

    /* Laura (Derecha) */
    .laura-row {
        justify-content: flex-end;
    }

    .laura-row .message-laura {
        order: 1;
        text-align: left;
    }

    .laura-row .avatar-container {
        order: 2;
        margin-left: 5px;
    }

    a {
        color: #007AFF;
        text-decoration: none;
    }
    a:hover {
        text-decoration: underline;
    }

</style>
<title>Conversación entre Laura (IA) y el Lead</title>
</head>
<body>
<div class="chat-container">
    <div class="header">Conversación entre Laura (IA) y el Lead</div>
    <div class="messages">
"""

    for message in sorted_messages:
        text_value = get_full_text_content(message)
        processed_text = process_text_for_whatsapp(text_value)
        timestamp_formatted = format_timestamp(message.created_at)

        if message.role == "assistant":
            # Mensaje de Laura (IA) a la derecha
            html += f"""
            <div class="message-row laura-row">
                <div class="message-laura">
                    {processed_text}
                    <div class="time-stamp">{timestamp_formatted}</div>
                </div>
                <div class="avatar-container">
                    <div class="avatar">🤖</div>
                    <div class="avatar-name">Laura</div>
                </div>
            </div>
            """
            # Si menciona "mapa" o "adjunto"
            text_lower = text_value.lower()
            if "mapa" in text_lower:
                html += f"""
                <div class="message-row laura-row">
                    <div class="message-laura">
                        <b>[🗺️ Mapa enviado]</b>
                        <div class="time-stamp">{timestamp_formatted}</div>
                    </div>
                    <div class="avatar-container">
                        <div class="avatar">🤖</div>
                        <div class="avatar-name">Laura</div>
                    </div>
                </div>
                """
            if "adjunto" in text_lower:
                html += f"""
                <div class="message-row laura-row">
                    <div class="message-laura">
                        <b>[📁 Folleto enviado]</b>
                        <div class="time-stamp">{timestamp_formatted}</div>
                    </div>
                    <div class="avatar-container">
                        <div class="avatar">🤖</div>
                        <div class="avatar-name">Laura</div>
                    </div>
                </div>
                """
            if "te comparto el link" in text_lower:
                html += f"""
                <div class="message-row laura-row">
                    <div class="message-laura">
                        <b>[🔗 Enlace enviado]</b>
                        <div class="time-stamp">{timestamp_formatted}</div>
                    </div>
                    <div class="avatar-container">
                        <div class="avatar">🤖</div>
                        <div class="avatar-name">Laura</div>
                    </div>
                </div>
                """

        else:
            # Mensaje del Lead (Izquierda)
            html += f"""
            <div class="message-row lead-row">
                <div class="avatar-container">
                    <div class="avatar">👤</div>
                    <div class="avatar-name">Lead</div>
                </div>
                <div class="message-lead">
                    {processed_text}
                    <div class="time-stamp">{timestamp_formatted}</div>
                </div>
            </div>
            """

    html += """
    </div>
</div>
</body>
</html>
"""
    return html

@router.get(
    "/conversation/{thread_id}",
    response_class=HTMLResponse,
    summary="Visualizar conversación",
    description="Obtiene y muestra la conversación completa de un thread de OpenAI en formato HTML estilo WhatsApp"
)
async def get_conversation(thread_id: str):
    """
    Endpoint para visualizar la conversación completa de un thread específico.
    
    Args:
        thread_id: ID del thread de OpenAI a visualizar
        
    Returns:
        HTMLResponse: Página HTML con la conversación formateada estilo WhatsApp
    """
    try:
        messages = await get_all_chatbot_messages(thread_id)
        if not messages:
            raise HTTPException(
                status_code=404, 
                detail="No se encontraron mensajes en el thread especificado"
            )

        html_conversation = format_conversation_html(messages)
        
        return HTMLResponse(content=html_conversation, status_code=200)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ Error al obtener la conversación para thread {thread_id}: {str(e)}")
        raise HTTPException(
            status_code=500, 
            detail=f"Error interno del servidor al procesar la conversación: {str(e)}"
        )
