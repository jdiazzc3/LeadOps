import time
import json
from fastapi import HTTPException
from models.models import ConversationModel
from services.postgres_service import creates_conversation, exists_conversation_in_this_month, get_and_clear_pending_messages, get_conversation_field, get_token_by_name, update_conversation_field, update_token
from core.logging_config import logger


async def exist_conversation_by_current_month(wa_id:str,constructora_id:str):
    try:
        dict_conversation = await exists_conversation_in_this_month (wa_id=wa_id,constructora_id=constructora_id)
        
        if dict_conversation:
            return ConversationModel.model_validate(dict_conversation) 
        else:
            return dict_conversation
        
    except Exception as e:
        logger.error(f"Error en exist_conversation_by_current_month: {str(e)}")
        return None

async def get_token (nombre: str) -> str:
    try:

        return await get_token_by_name(nombre=nombre)
        
    except Exception as e:
        logger.error(f"Unexpected error in get_token: {str(e)}")
        raise HTTPException(status_code=500, detail="An unexpected error occurred")

async def update_token_by_name (nombre: str, nuevo_valor: str) -> bool:
    try:

        return await update_token (
            nombre=nombre,
            nuevo_valor=nuevo_valor
        )
        
    except Exception as e:
        logger.error(f"Unexpected error in update_token: {str(e)}")
        raise HTTPException(status_code=500, detail="An unexpected error occurred")
 
async def update_conversation (conversation_id: int, field_name: str, value) -> ConversationModel:
    try:

        dict_conversation = await update_conversation_field (id=conversation_id,field_name=field_name,field_value=value)
        
        if dict_conversation:
            return ConversationModel.model_validate(dict_conversation) 
        else:
            logger.info(f"❌ no se actualizo la conversacion {dict_conversation}")
            return dict_conversation
        
    except Exception as e:
        logger.error(f"Unexpected error in update_conversation: {str(e)}")
        return None
    
# Cambiar esto cuando se integre N proyectos
# Quitar estado y proyecto de la conversación
async def create_conversation (wa_id:str,constructora_id:str,nombre_lead:str):
    try:
        
        dict_conversation = await creates_conversation (wa_id=wa_id,constructora_id=constructora_id, estado="Jardines del Valle", nombre_lead=nombre_lead, crm="pipedrive", proyecto="Jardines del Valle")

        if dict_conversation:
            conv = ConversationModel.model_validate(dict_conversation)
            # Asignar estado_lead "Nuevo" automáticamente al crear
            updated = await update_conversation(conv.id, "estado_lead", "Nuevo")
            if updated:
                conv = updated
            logger.info(f"🆕 Lead {wa_id} asignado como 'Nuevo' en el pipeline")
            return conv
        else:
            return dict_conversation
        
    except Exception as e:
        logger.error(f"Unexpected error in create_conversation: {str(e)}")
        return None

    
    except Exception as e:
        logger.error(f"Error en try_unlock_conversation: {str(e)}")
        return None    
  
    
    
#----------------------------------------------

async def create_pending_message(wa_id: str, constructora_id: str, text: str, message_id: str = None) -> ConversationModel:
    """
    Encola un mensaje para un número de WhatsApp específico.
    
    Args:
        wa_id: Número de WhatsApp del usuario
        constructora_id: ID de la constructora
        text: Texto del mensaje a encolar
        message_id: ID único del mensaje (generalmente proporcionado por WhatsApp)
        
    Returns:
        ConversationModel actualizado o None en caso de error
    """
    try:
        # Obtener la conversación actual
        dict_conversation = await exists_conversation_in_this_month(wa_id=wa_id, constructora_id=constructora_id)
        
        if not dict_conversation:
            logger.warning(f"No se encontró conversación para encolar mensaje: {wa_id}")
            return None
        
        # Cargar los mensajes pendientes actuales
        try:
            conversation = ConversationModel.model_validate(dict_conversation)
            pending = json.loads(conversation.pending_messages or "[]")
        except json.JSONDecodeError:
            # Si hay un error al parsear, iniciar con lista vacía
            pending = []
        except Exception as e:
            logger.error(f"Error al procesar mensajes pendientes: {str(e)}")
            pending = []
        
        # Verificar si ya existe un mensaje con este ID
        if message_id:
            for msg in pending:
                if isinstance(msg, dict) and msg.get("message_id") == message_id:
                    logger.warning(f"Mensaje duplicado detectado por ID: {message_id}. No se añadirá a la cola.")
                    # Devolvemos la conversación sin cambios
                    return conversation
        
        # Agregar el nuevo mensaje con timestamp y message_id
        new_message = {
            "text": text,
            "timestamp": time.time(),
            "message_id": message_id or f"internal_{int(time.time()*1000)}"  # Usar ID proporcionado o generar uno
        }
        pending.append(new_message)
        
        # Actualizar la conversación en la base de datos
        updated_dict = await update_conversation_field(
            id=conversation.id, 
            field_name="pending_messages", 
            field_value=json.dumps(pending)
        )
        
        if updated_dict:
            return ConversationModel.model_validate(updated_dict)
        else:
            logger.error("No se pudo actualizar los mensajes pendientes en la base de datos")
            return None
        
    except Exception as e:
        logger.error(f"Error en create_pending_message: {str(e)}")
        return None
    
async def is_conversation_locked(wa_id: str, constructora_id: str) -> bool:
    """
    Verifica si una conversación está bloqueada.
    
    Args:
        wa_id: Número de WhatsApp del usuario
        constructora_id: ID de la constructora
        
    Returns:
        True si la conversación está bloqueada, False si no lo está o si no existe
    """
    try:
        dict_conversation = await exists_conversation_in_this_month(wa_id=wa_id, constructora_id=constructora_id)
        
        if not dict_conversation:
            logger.warning(f"No se encontró conversación para verificar bloqueo: {wa_id}")
            return False
        
        conversation = ConversationModel.model_validate(dict_conversation)
        return bool(conversation.is_locked)
        
    except Exception as e:
        logger.error(f"Error en is_conversation_locked: {str(e)}")
        return False
    
async def get_full_pending_message(wa_id: str, constructora_id: str) -> str:
    """
    Obtiene y limpia todos los mensajes pendientes para un usuario.
    
    Args:
        wa_id: ID de WhatsApp
        constructora_id: ID de la constructora
        
    Returns:
        String con todos los mensajes pendientes concatenados
    """
    try:
        # 1. Obtener conversación
        conversation = await exist_conversation_by_current_month(wa_id=wa_id, constructora_id=constructora_id)
        if not conversation:
            logger.warning(f"No se encontró conversación para obtener mensajes pendientes: {wa_id}")
            return ""
        
        # 2. Cargar mensajes pendientes
        try:
            pending = json.loads(conversation.pending_messages or "[]")
        except:
            pending = []
        
        if not pending:
            logger.info(f"No hay mensajes pendientes para {wa_id}")
            return ""
        
        # 3. Extraer solo los textos
        texts = []
        for msg in pending:
            try:
                if isinstance(msg, dict) and "text" in msg:
                    texts.append(msg["text"])
            except:
                continue
        
        # 4. Limpiar la cola
        await update_conversation(
            conversation_id=conversation.id,
            field_name="pending_messages",
            value="[]"
        )
        
        # 5. Devolver mensaje concatenado
        return " ".join(texts).strip()
        
    except Exception as e:
        logger.error(f"Error en get_full_pending_message: {str(e)}", exc_info=True)
        return ""
    
async def update_last_message_id(wa_id: str, constructora_id: str, message_id: str) -> bool:
    """
    Actualiza el ID del último mensaje procesado para una conversación.
    
    Args:
        wa_id: ID de WhatsApp del usuario
        constructora_id: ID de la constructora
        message_id: ID del mensaje a registrar como último procesado
        
    Returns:
        True si la actualización fue exitosa, False en caso contrario
    """
    try:
        # Obtener la conversación actual
        conversation = await exist_conversation_by_current_month(wa_id=wa_id, constructora_id=constructora_id)
        if not conversation:
            logger.warning(f"No se encontró conversación para actualizar last_message_id: {wa_id}")
            return False
        
         # Primero verificamos si este mensaje ya está registrado como último (posible condición de carrera)
        if conversation.last_message == message_id:
            logger.info(f"El mensaje {message_id} ya está registrado como último para {wa_id}")
            return True
        
        # Actualizar el campo last_message
        result = await update_conversation(
            conversation_id=conversation.id,
            field_name="last_message",
            value=message_id
        )
        
        if result:
            logger.info(f"ID de último mensaje actualizado para {wa_id}: {message_id}")
        else:
            logger.error(f"No se pudo actualizar el ID del último mensaje para {wa_id}")
        
        return result
        
    except Exception as e:
        logger.error(f"Error en update_last_message_id: {e}", exc_info=True)
        return False
    
async def is_message_processed(wa_id: str, constructora_id: str, message_id: str) -> bool:
   
    try:
        conversation = await exist_conversation_by_current_month(wa_id=wa_id, constructora_id=constructora_id)
        if not conversation:
            return False
            
        # Si el message_id coincide con el último procesado, devolver True
        return conversation.last_message == message_id
        
    except Exception as e:
        logger.error(f"Error en is_message_processed: {e}")
        return False
    
async def delete_conversation(conversation_id: int) -> bool:
    """
    Elimina una conversación por su ID.
    
    Args:
        conversation_id: ID de la conversación a eliminar
        
    Returns:
        True si la operación fue exitosa, False si hubo un error o la conversación no existe
    """
    try:
        from services.postgres_service import delete_conversation_by_id
        
        success = await delete_conversation_by_id(conversation_id)
        
        if success:
            logger.info(f"Conversación con ID {conversation_id} eliminada correctamente")
        else:
            logger.warning(f"No se pudo eliminar la conversación con ID {conversation_id}")
            
        return success
        
    except Exception as e:
        logger.error(f"Error en delete_conversation: {str(e)}")
        return False
    
async def get_advisor_crm_id_by_conversation(conversation_id: int) -> int:
    """
    Obtiene el crm_id del asesor asignado a una conversación.
    
    Args:
        conversation_id: ID de la conversación
        
    Returns:
        El crm_id del asesor o None si no tiene asesor asignado
    """
    try:
        from services.postgres_service import get_advisor_crm_id
        
        # Primero obtenemos el asesor_id de la conversación
        asesor_id = await get_conversation_field(conversation_id, "asesor_id")
        
        if not asesor_id:
            logger.warning(f"⚠️ Conversación {conversation_id} no tiene asesor asignado")
            return None
        
        # Luego obtenemos el crm_id del asesor
        crm_id = await get_advisor_crm_id(asesor_id)
        
        return crm_id
        
    except Exception as e:
        logger.error(f"Error en get_advisor_crm_id_by_conversation: {str(e)}")
        return None