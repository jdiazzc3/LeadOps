import asyncio
from fastapi import BackgroundTasks
from models.models import ConversationModel
from services.crm_service import create_deal_note, get_crm_deal, get_crm_deal_by_phone, stage_transition, update_deal
from services.message_senders_service import PROJECT_SECTOR_MAPPING, send_complementary_message
from services.postgres_service import assign_advisor_to_conversation, lock_conversation, unlock_conversation
from services.whatsapp_service import send_message
from utils.whatsapp_util import send_text
from utils.openai_util import ask_noto_for_new_notes, ask_vera_for_new_lead_states, handle_user_message
from utils.postgres_util import create_pending_message, exist_conversation_by_current_month, create_conversation, get_full_pending_message, is_conversation_locked, is_message_processed, update_conversation, update_last_message_id
from core.config import settings
from core.logging_config import logger
from utils.whatsapp_formatter import process_text_for_whatsapp
from utils.thread_util import create_thread_and_update_db

async def create_initial_message(conversation: ConversationModel) -> str:
    
    nombre_lead = conversation.nombre_lead 
    if not nombre_lead:
        message_body = "Ha llegado un cliente y esta es su información: "
    else:
        message_body = f"Ha llegado un cliente con el nombre {nombre_lead} y esta es su información: "
    if not conversation.proyecto:
        message_body += "No tiene aún proyecto de interés."
    else:
        sector = PROJECT_SECTOR_MAPPING.get(conversation.proyecto)
        if sector:
            message_body += f" Proyecto de interés es {conversation.proyecto}, ubicado en el sector {sector}, su estado está {conversation.estado_lead}."
        else:
            message_body += f" Proyecto de interés es {conversation.proyecto}, su estado está {conversation.estado_lead}."
        
    message_body += " El cliente es un lead potencial asi que debes ser amable y cordial. Inicia guion comercial."
    
    return message_body


async def update_lead_status(conversation: ConversationModel, info_current_lead: dict) -> dict:
  
    try:
        
        if not info_current_lead:
            logger.warning("No se recibió información del lead; se continúa sin actualizar CRM.")
            return None  
        
        if conversation.asesor_id is None:
                  asesor_id = await assign_advisor_to_conversation(conversation=conversation)
                  conversation.asesor_id = asesor_id
                  logger.info(f"➡️ Conversación {conversation.id} asignada a asesor {asesor_id}")
         
        info_current_lead['channel'] = 4 # ChatBot
        
        lead_data = info_current_lead 
        response = await update_deal(lead_id=conversation.crm_deal_id, lead_data=lead_data)
        
        if not response:
            logger.error(f"❌ Error al actualizar el lead en pipedrive: {response}")
            
        response = await create_deal_note(
                note_data={
                    "content": f"Trato en gestión por Laura IA (Thread ID: {conversation.thread_id})",
                    "person_id": conversation.crm_contact_id,
                    "deal_id": conversation.crm_deal_id,
                    "pinned_to_deal_flag": 1,  # Anclar la nota al trato (deal)
                    "pinned_to_person_flag": 1,  # Anclar la nota a la persona
                }
            )

        if not response:
                logger.error(f"❌ Error al crear nota en el CRM: {response}")
                
        response = await stage_transition(deal_id=conversation.crm_deal_id, stage_id=14)
        logger.info(f"Lead actualizado a etapa contactado: {response}")
        if not response:
                logger.error(f"❌ Error al actualizar el lead a etapa contactado: {response}")
                
        conversation_updated = await update_conversation(conversation_id=conversation.id, field_name="estado_lead", value="En gestión")
        if not conversation_updated:
                logger.error("❌ Error al actualizar la conversación en la DB.")
        
        return info_current_lead
            
    except Exception as e:
        logger.error(f"❌ Error al actualizar estado del lead: {str(e)}", exc_info=True)
        return None
        
async def handle_conversation(wa_id: str, content: str, message_id: str, contact_name: str, background_tasks: BackgroundTasks, phone_number_id: str = None, display_phone_number: str = None) -> str:
    
    conversation, can_continue = await check_data_policy(
        wa_id=wa_id,
        incoming_text=content,
        contact_name=contact_name,
        message_id=message_id,
        phone_number_id=phone_number_id
    )
    
    if not can_continue or not conversation:
        return None
    
    await create_pending_message(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID, text=content, message_id=message_id)
    
    if await is_conversation_locked(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID):
        logger.info(f"Conversación bloqueada para {wa_id}. Mensaje encolado. No se procesa inmediatamente.")
        return None
    
    await lock_conversation(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
    logger.info(f"🔒 Conversación bloqueada para {wa_id}")
    
    new_conversation = (conversation.thread_id is None)
    logger.info(f"Conversación encontrada: {conversation}")
    
    ia_response = None
    try:
        # Primera parte - Inicialización de nueva conversación o sincronización con CRM
        if new_conversation:
            if conversation.thread_id is None:
                conversation = await create_thread_and_update_db(conversation)
                if conversation.crm_contact_id:
                    info_current_lead = await get_crm_deal(person_id=conversation.crm_contact_id)
                    if info_current_lead:
                        updated_lead = await update_lead_status(conversation=conversation, info_current_lead=info_current_lead)
                        if not updated_lead:
                            logger.error("❌ No se pudo actualizar el lead.")
                    else:
                        logger.warning(f"⚠️ No aparece el id {conversation.crm_contact_id} en el CRM. Se continúa con la conversación.")
                else:
                    crm_response = await get_crm_deal_by_phone(phone=conversation.wa_id)
                    if crm_response and isinstance(crm_response, dict) and "data" in crm_response and crm_response["data"]:
                        lead_data = crm_response["data"][0]
                        crm_deal_id = str(lead_data.get("id"))
                        person_data = lead_data.get("person_id", {})
                        crm_contact_id = str(person_data.get("value")) if person_data else None
                        logger.info(f"IDs extraídos: contact_id={crm_contact_id}, deal_id={crm_deal_id}")
                        if crm_contact_id:
                            conversation = await update_conversation(conversation_id=conversation.id, field_name="crm_contact_id", value=crm_contact_id)
                        if crm_deal_id:
                            conversation = await update_conversation(conversation_id=conversation.id, field_name="crm_deal_id", value=crm_deal_id)
                        updated_lead = await update_lead_status(conversation=conversation, info_current_lead=crm_response)
                        if not updated_lead:
                            logger.error(f"❌ No se pudo actualizar el lead encontrado en el CRM con {wa_id}.")
                    else:
                        logger.info(f"👨🏽‍💻 El usuario {wa_id} es de origen chat")
        
        # Segunda parte - MODIFICADA: Esperar para capturar mensajes casi simultáneos
        await asyncio.sleep(3) 
        logger.info(f"Esperando 3 segundos para capturar mensajes casi simultáneos para {wa_id}")
        
        # Tercera parte - MODIFICADA: Obtener todos los mensajes pendientes de una sola vez
        message_text = await get_full_pending_message(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
        
        # Si no hay mensajes pendientes, terminar
        if not message_text:
            logger.info(f"No hay mensajes pendientes para {wa_id}")
            return None
        
        # Cuarta parte - MODIFICADA: Procesar el mensaje consolidado una sola vez
        logger.info(f"Procesando mensaje consolidado: '{message_text}'")
        
        if new_conversation:
            try:
                initial_message = await create_initial_message(conversation=conversation)
                lead_question = initial_message + f" y el mensaje del cliente es: '{message_text}'"
                logger.info(f"Nueva conversación iniciada. Enviando mensaje inicial: '{initial_message}'")
                
                ia_response = await handle_user_message(
                    message_body=lead_question,
                    conversation=conversation, 
                    assistant_id=settings.ASSISTANT_ID
                )
            except Exception as e:
                logger.error(f"Error al procesar mensaje inicial combinado: {str(e)}", exc_info=True)
                try:
                    simple_message = f"Saluda al cliente {conversation.nombre_lead} y contesta su mensaje: '{message_text}'"
                    logger.info(f"Reintentando con mensaje simplificado: '{simple_message}'")
                    ia_response = await handle_user_message(
                        message_body=simple_message,
                        conversation=conversation, 
                        assistant_id=settings.ASSISTANT_ID
                    )
                except Exception as e2:
                    logger.error(f"Error también en mensaje simplificado: {str(e2)}", exc_info=True)
                    ia_response = None
        else:
            try:
                    ia_response = await handle_user_message(
                        message_body=message_text,
                        conversation=conversation, 
                        assistant_id=settings.ASSISTANT_ID
                    )
            except Exception as e:
                    logger.error(f"Error al procesar mensaje: {str(e)}", exc_info=True)
                    ia_response = None
        
        # Quinta parte - Enviar respuesta y ejecutar tareas adicionales
        if not ia_response:
            logger.warning("🚨 No se generó respuesta de la IA.")
            return None
        
        # Transición automática: Nuevo → Contactado (primera respuesta exitosa del bot)
        if new_conversation and conversation.estado_lead in (None, "Nuevo"):
            conversation = await update_conversation(conversation_id=conversation.id, field_name="estado_lead", value="Contactado")
            logger.info(f"📞 Lead {wa_id} movido a 'Contactado' en el pipeline (primera respuesta del bot)")
            
        formatted_response = process_text_for_whatsapp(ia_response)
        await send_text(wa_id=wa_id, content=formatted_response, phone_number_id=phone_number_id)
        
        background_tasks.add_task(send_complementary_message, ia_response=ia_response, wa_id=wa_id, conversation=conversation, phone_number_id=phone_number_id, user_message=message_text)
        if not new_conversation:
            background_tasks.add_task(ask_noto_for_new_notes, wa_id=wa_id, lead_input_message=message_text, ai_generated_response=ia_response)
            background_tasks.add_task(ask_vera_for_new_lead_states, wa_id=wa_id, lead_input_message=message_text, ai_generated_response=ia_response)
        
        await update_last_message_id(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID, message_id=message_id)
        
        return ia_response
    finally:
        await unlock_conversation(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
        logger.info(f"🔓 Conversación desbloqueada para {wa_id}")
        
        pending_messages = await get_full_pending_message(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
        if pending_messages:
            logger.info(f"🔄 Se encontraron mensajes pendientes adicionales para {wa_id}. Procesando recursivamente.")
            background_tasks.add_task(
                handle_conversation, 
                wa_id=wa_id, 
                content=pending_messages, 
                message_id=message_id, 
                contact_name=contact_name, 
                background_tasks=background_tasks
        )
        

async def send_policy_acceptance_message(wa_id: str, phone_number_id: str = None) -> None:
    """
    Envía un mensaje de WhatsApp con botones interactivos para que el usuario
    acepte o rechace la política de tratamiento de datos.
    """
    acceptance_text = (
        "¡Hola! 😊 Soy Bot. Tu asistente virtual.\n\n"
        "Antes de continuar, por favor acepta nuestra política de tratamiento de datos "
        "que puedes consultar en https://constructorahorizonte.com/politica-de-tratamiento-de-datos-personales"
        "\n\n¿Aceptas la política para seguir conversando?"
    )

    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual", 
        "to": wa_id,
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": { "text": acceptance_text },
            "action": {
                "buttons": [
                    { "type": "reply", "reply": { "id": "Acepto", "title": "Acepto"}},
                    { "type": "reply", "reply": { "id": "No acepto", "title": "No acepto"}}
                ]
            }
        }
    }

    logger.info(f"Enviando mensaje de aceptación de políticas a {wa_id}")
    await send_message(payload, phone_number_id)

async def check_data_policy(
    wa_id: str,
    incoming_text: str,
    contact_name: str,
    message_id: str = None,
    phone_number_id: str = None
) -> tuple[ConversationModel, bool]:
    """
    Verifica y gestiona la aceptación de la política de datos.
    
    Args:
        wa_id: ID de WhatsApp del usuario
        incoming_text: Texto del mensaje entrante
        contact_name: Nombre del contacto
        message_id: ID del mensaje actual
        
    Returns:
        tuple: (ConversationModel, bool) - La conversación (o None) y si puede continuar
    """
    # Verificar si ya existe una conversación
    conversation = await exist_conversation_by_current_month(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
    mensaje = incoming_text.strip().lower()
    
    # Lista de mensajes que indican aceptación
    aceptados = {
        "acepto", "sí acepto", "si acepto",
        "acepto la política", "acepto la politica"
    }
    rechazados = {"no acepto", "no aceptar", "rechazo", "no"}
    
    # CASO 1: Conversación ya existe
    if conversation:
        # Si ya aceptó las políticas antes, continuar directamente
        if conversation.is_data_policy_accepted:
            return conversation, True
            
        # Si está aceptando ahora
        if mensaje in aceptados:
            conversation = await update_conversation(
                conversation_id=conversation.id,
                field_name="is_data_policy_accepted",
                value=True
            )
            logger.info(f"{wa_id} aceptó la política de datos ✅")
            
            # Limpiar la cola de mensajes pendientes para evitar reprocesar "acepto"
            await update_conversation(
                conversation_id=conversation.id,
                field_name="pending_messages",
                value="[]"
            )
            logger.info(f"Cola de mensajes pendientes limpiada para {wa_id} después de aceptar política")
            
            await asyncio.sleep(3)
            await send_text(wa_id=wa_id, content="¡Gracias por aceptar nuestra política de datos! ✅\n\nPermiteme validar un momento...", phone_number_id=phone_number_id)
            
            # Actualizar ID del último mensaje procesado
            if message_id:
                await update_last_message_id(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID, message_id=message_id)
            return conversation, True
            
        # Si rechaza explícitamente
        if mensaje in rechazados:
            await send_text(
                wa_id,
                "Entiendo tu decisión. Sin tu autorización no podemos continuar. "
                "Si en algún momento deseas continuar, envía 'Acepto'.",
                phone_number_id=phone_number_id
            )
            # Actualizar ID del último mensaje procesado
            if message_id:
                await update_last_message_id(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID, message_id=message_id)
            return conversation, False
            
        # No hay decisión clara, enviar mensaje de políticas
        await send_policy_acceptance_message(wa_id, phone_number_id)
        # Actualizar ID del último mensaje procesado
        if message_id:
            await update_last_message_id(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID, message_id=message_id)
        return conversation, False
        
    # CASO 2: Conversación no existe
    else:
        # Si está aceptando, creamos conversación y marcamos como aceptada
        if mensaje in aceptados:
            conversation = await create_conversation(
                wa_id=wa_id, 
                constructora_id=settings.CONSTRUCTORA_ID, 
                nombre_lead=contact_name
            )
            conversation = await update_conversation(
                conversation_id=conversation.id,
                field_name="is_data_policy_accepted",
                value=True
            )
            logger.info(f"Usuario nuevo {wa_id} aceptó políticas - Creando conversación nueva")
            
            # Limpiar la cola de mensajes pendientes para evitar reprocesar "acepto"
            await update_conversation(
                conversation_id=conversation.id,
                field_name="pending_messages",
                value="[]"
            )
            logger.info(f"Cola de mensajes pendientes limpiada para {wa_id} después de crear conversación")
            
            await asyncio.sleep(3)
            await send_text(wa_id=wa_id, content="¡Gracias por aceptar nuestra política de datos! ✅\n\nPermiteme validar un momento...", phone_number_id=phone_number_id)
            
            return conversation, True
            
        # Si rechaza, respondemos sin crear conversación
        if mensaje in rechazados:
            await send_text(
                wa_id,
                "Entiendo tu decisión. Sin tu autorización no podemos continuar. "
                "Si en algún momento deseas continuar, envía 'Acepto'.",
                phone_number_id=phone_number_id
            )
            return None, False
            
        # Primer contacto: enviar políticas sin crear conversación todavía
        await send_policy_acceptance_message(wa_id, phone_number_id)
        logger.info(f"Usuario nuevo {wa_id} - Enviando políticas de privacidad")
        return None, False