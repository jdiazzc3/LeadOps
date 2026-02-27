from fastapi import BackgroundTasks, Request
from fastapi.responses import PlainTextResponse
from utils.conversation_util import handle_conversation
from utils.postgres_util import create_pending_message, exist_conversation_by_current_month, is_conversation_locked, is_message_processed, update_last_message_id
from utils.whatsapp_util import send_text
from utils.whatsapp_formatter import get_contact_name, is_valid_whatsapp_message, get_message_body
from services.whatsapp_service import mark_message_as_read
from core.logging_config import logger
from core.config import settings

async def whatsapp_webhook(request: Request, background_tasks: BackgroundTasks) -> PlainTextResponse:
   
    # Verificación GET
    if request.method == "GET":
        params = dict(request.query_params)
        mode = params.get("hub.mode")
        token = params.get("hub.verify_token")
        challenge = params.get("hub.challenge")
        logger.info(f"Verificación GET: mode={mode}, token={token}, challenge={challenge}")
        if mode == "subscribe" and token == settings.VERIFY_TOKEN:
            logger.info("Verificación exitosa")
            return PlainTextResponse(content=challenge)
        else:
            logger.error("Error de verificación en GET")
            return PlainTextResponse(content="Error de verificación", status_code=403)
    
    try:
        data = await request.json()
        if not is_valid_whatsapp_message(data):
            logger.warning("❗ Estructura de mensaje inválida")
            return PlainTextResponse(content="Estructura de mensaje inválida", status_code=400)
        
        if data.get('object') != 'whatsapp_business_account':
            return PlainTextResponse(content="Objeto no soportado", status_code=400)
        
        contact_name = get_contact_name(data)
        
        # Procesar cada mensaje recibido
        for entry in data.get('entry', []):
            for change in entry.get('changes', []):
                if 'value' in change and 'messages' in change['value']:
                    # Extraer información del número de WhatsApp Business
                    value = change.get('value', {})
                    metadata = value.get('metadata', {})
                    display_phone_number = metadata.get('display_phone_number', '')
                    phone_number_id = metadata.get('phone_number_id', '')
                    
                    logger.info(f"📱 Mensaje recibido en número: {display_phone_number} (ID: {phone_number_id})")
                    
                    for message in change['value']['messages']:
                        if 'from' not in message:
                            continue
                        wa_id = message['from']
                        message_id = message.get('id', '')
                        
                        # Marcar el mensaje como leído usando el phone_number_id correcto
                        await mark_message_as_read(message_id, phone_number_id)
                        
                        # Verificar si este mensaje ya ha sido procesado anteriormente
                        if await is_message_processed(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID, message_id=message_id):
                            logger.warning(f"Mensaje duplicado detectado, ID: {message_id}. No se procesará nuevamente.")
                            return PlainTextResponse(content="OK - Duplicado", status_code=200)
                        
                        # Extraer contenido del mensaje (texto, audio, etc.) usando get_message_body
                        content = await get_message_body(message)
                        logger.info(f"Mensaje recibido de {wa_id}: {content}")
                        
                        # Si get_message_body devuelve un error, se informa al usuario
                        if content.startswith("Error"):
                            await send_text(wa_id=wa_id, content=content, phone_number_id=phone_number_id)
                            continue
                        
                        result = await handle_conversation(
                            wa_id=wa_id, 
                            content=content, 
                            message_id=message_id, 
                            contact_name=contact_name, 
                            background_tasks=background_tasks,
                            phone_number_id=phone_number_id,
                            display_phone_number=display_phone_number
                        )
                        
                        if result is not None:
                            await update_last_message_id(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID, message_id=message_id)
                            logger.info(f"✅ Mensaje procesado correctamente")
                            
        return PlainTextResponse(content="OK", status_code=200)
    
    except Exception as e:
        logger.error(f"❌ Error procesando mensaje de WhatsApp: {e}")
        return PlainTextResponse(content="Error procesando mensaje", status_code=500)
