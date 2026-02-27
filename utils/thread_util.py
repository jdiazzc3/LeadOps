
from models.models import ConversationModel
from utils.openai_util import create_thread

from core.logging_config import logger
from utils.postgres_util import update_conversation
from utils.system_util import obtener_nombre_variable

async def create_thread_and_update_db(conversation: ConversationModel) -> ConversationModel:
    try:
        logger.info(f"⏳ CREANDO NUEVO THREAD PARA wa_id {conversation.wa_id}")
        thread_id:str = await create_thread ()
        if not thread_id:
            logger.info(f"🚧 SEGUNDO INTENTO DE THREAD PARA wa_id {conversation.wa_id}")          
            thread_id = await create_thread ()
        if not thread_id:
            logger.info(f"❌ FALLO CREANDO EL THREAD PARA wa_id {conversation.wa_id}")              
            return None

        column_name = obtener_nombre_variable(thread_id)
        return await update_conversation(conversation_id=conversation.id,field_name=column_name,value=thread_id)
    except Exception as e:
        logger.error(f"Error creating thread: {e}")
        return None
    

 