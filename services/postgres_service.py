import ast
from typing import List
import asyncpg
from datetime import datetime, timezone
from core.config import settings
from core.db_config import close_db_connection, get_db_connection
from core.logging_config import logger
from models.models import ConversationModel
from services.crm_service import update_deal

async def exists_conversation_in_this_month(wa_id: str, constructora_id: str):
    """
    Verifica si existe una conversación en el mes actual con el wa_id y constructora_id.
    Si existe, retorna el registro como un diccionario.
    Si no, retorna None.
    """
    conn = await get_db_connection()
    try:
        query = """
        SELECT * FROM conversations
        WHERE wa_id = $1 
        AND constructora_id = $2
        LIMIT 1;
        """
        result = await conn.fetchrow(query, wa_id, constructora_id)
        
        return dict(result) if result else None  # Devuelve el registro si existe, None si no
    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error al verificar la conversación: {e}")
        return None
    finally:
        await close_db_connection(conn)
        

async def get_token_by_name(nombre: str):
    conn = await get_db_connection()
    try:
        query = """
        SELECT valor FROM tokens WHERE nombre = $1
        """
        token = await conn.fetchval(query, nombre)  # fetchval obtiene solo el valor en vez de una fila completa
        
        if not token:
            logger.warning(f"⚠️ Token con nombre {nombre} no encontrado.")
        
        return token  # Devuelve el token si existe, None si no

    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error obteniendo token: {e}")
        return None
    finally:
        await close_db_connection(conn)

async def update_token(nombre: str, nuevo_valor: str) -> bool:

    conn = await get_db_connection()
    try:
        async with conn.transaction():  # Asegura que la transacción sea atómica
            # Bloquear la fila con FOR UPDATE para evitar condiciones de carrera
            query_lock = "SELECT valor FROM tokens WHERE nombre = $1 FOR UPDATE"
            existing_token = await conn.fetchval(query_lock, nombre)

            if existing_token is None:
                logger.warning(f"⚠️ Token con nombre {nombre} no encontrado.")
                return False
            
            # Actualizar el token
            query_update = "UPDATE tokens SET valor = $1 WHERE nombre = $2"
            await conn.execute(query_update, nuevo_valor, nombre)
            logger.info("✅ TOKEN ACTUALIZADO EN LA DB")
            return True

    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error actualizando token: {e}")
        return False
    finally:
        await close_db_connection(conn)


async def update_conversation_field(id: int, field_name: str, field_value):
    """
    Actualiza cualquier campo específico en la tabla `conversations` por su `id`.
    Retorna el registro actualizado o `None` si no existe.
    Recalcula automáticamente data_complete cuando cambia nombre_lead o email.
    """
    conn = await get_db_connection()
    try:
        # Construcción dinámica de la consulta SQL
        query = f"""
        UPDATE conversations 
        SET {field_name} = $1
        WHERE id = $2
        RETURNING *;
        """
        result = await conn.fetchrow(query, field_value, id)

        if result:
            # 🔄 Recalcular data_complete si cambió un campo relevante
            if field_name in ("nombre_lead", "email"):
                row = dict(result)
                is_complete = bool(row.get("nombre_lead")) and bool(row.get("email"))
                if row.get("data_complete") != is_complete:
                    await conn.execute(
                        "UPDATE conversations SET data_complete = $1 WHERE id = $2",
                        is_complete, id
                    )
                    logger.info(f"🔄 data_complete actualizado a {is_complete} para conversación {id}")
                    
                    # Transición automática: Contactado → Calificado (cuando tiene nombre + email)
                    if is_complete and row.get("estado_lead") in (None, "Nuevo", "Contactado"):
                        await conn.execute(
                            "UPDATE conversations SET estado_lead = 'Calificado' WHERE id = $1",
                            id
                        )
                        logger.info(f"⭐ Lead {id} movido a 'Calificado' en el pipeline (data_complete=True)")

            return dict(result)  # Retornar el registro actualizado como diccionario
        else:

            return None

    except ValueError as e:
        logger.error(f"❌ Error de validación: {e}")
        return None
    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error al actualizar la conversación: {e}")
        return None
    finally:
        await close_db_connection(conn)  # Liberar la conexión

    
# Cambiar esto cuando se integre N proyectos
# Quitar estado y proyecto de la conversación
async def creates_conversation(wa_id: str, constructora_id: str, estado: str, nombre_lead: str, crm: str, proyecto: str):
    """  
    Guarda un nuevo registro en la base de datos y devuelve el registro insertado.
    """
    conn = await get_db_connection()  
    try:
        query = """
        INSERT INTO conversations (wa_id, constructora_id, estado, crm, nombre_lead, proyecto, timestamp_created_at)
        VALUES ($1, $2, $3, $4, $5, $6, NOW())
        RETURNING *;
        """
        result = await conn.fetchrow(query, wa_id, constructora_id, estado, crm, nombre_lead, proyecto)
        
        if result:
            logger.info(f"✅ Nueva conversación creada para {wa_id}")
            return dict(result)
        else:
            logger.error("⚠️ ERROR ALMACENADO LA NUEVA CONVERSACIÓN EN DB")
            return None

    except asyncpg.UniqueViolationError:
        logger.error("❌ Error: El registro ya existe en la base de datos")
        return None
    except asyncpg.ForeignKeyViolationError:
        logger.error("❌ Error: Clave foránea inválida")
        return None
    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error en la base de datos: {e}")
        return None
    finally:
        await close_db_connection(conn)
        
async def lock_conversation(wa_id: str, constructora_id: str) -> bool:
    """
    Bloquea una conversación estableciendo is_locked = TRUE.
    
    Args:
        wa_id: ID de WhatsApp del usuario
        constructora_id: ID de la constructora
        
    Returns:
        True si se bloqueó correctamente, False si hubo un error o no existe la conversación
    """
    conn = await get_db_connection()
    try:
        async with conn.transaction():
            # Verificar si la conversación existe y bloquearla con FOR UPDATE
            query_check = """
            SELECT is_locked 
            FROM conversations
            WHERE wa_id = $1
              AND constructora_id = $2
              AND DATE_TRUNC('month', timestamp_created_at) = DATE_TRUNC('month', CURRENT_DATE)
            FOR UPDATE;
            """
            row = await conn.fetchrow(query_check, wa_id, constructora_id)
            
            if not row:
                logger.warning(f"⚠️ No se encontró conversación para bloquear: {wa_id}")
                return False
                
            # Si ya está bloqueada, no hacer nada
            if row["is_locked"]:
                logger.info(f"✓ La conversación ya estaba bloqueada: {wa_id}")
                return True
                
            # Actualizar el estado a bloqueado
            query_update = """
            UPDATE conversations
            SET is_locked = TRUE
            WHERE wa_id = $1
              AND constructora_id = $2
              AND DATE_TRUNC('month', timestamp_created_at) = DATE_TRUNC('month', CURRENT_DATE);
            """
            await conn.execute(query_update, wa_id, constructora_id)
            
            logger.info(f"🔒 Conversación bloqueada para {wa_id}")
            return True
            
    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error al bloquear conversación: {e}")
        return False
    finally:
        await close_db_connection(conn)


async def unlock_conversation(wa_id: str, constructora_id: str) -> bool:
    """
    Desbloquea una conversación estableciendo is_locked = FALSE, sin manipular pending_messages.
    
    Args:
        wa_id: ID de WhatsApp del usuario
        constructora_id: ID de la constructora
        
    Returns:
        True si se desbloqueó correctamente, False si hubo un error o no existe la conversación
    """
    conn = await get_db_connection()
    try:
        async with conn.transaction():
            # Verificar si la conversación existe y bloquearla con FOR UPDATE
            query_check = """
            SELECT is_locked 
            FROM conversations
            WHERE wa_id = $1
              AND constructora_id = $2
              AND DATE_TRUNC('month', timestamp_created_at) = DATE_TRUNC('month', CURRENT_DATE)
            FOR UPDATE;
            """
            row = await conn.fetchrow(query_check, wa_id, constructora_id)
            
            if not row:
                logger.warning(f"⚠️ No se encontró conversación para desbloquear: {wa_id}")
                return False
                
            # Si ya está desbloqueada, no hacer nada
            if not row["is_locked"]:
                logger.info(f"✓ La conversación ya estaba desbloqueada: {wa_id}")
                return True
                
            # Actualizar el estado a desbloqueado
            query_update = """
            UPDATE conversations
            SET is_locked = FALSE
            WHERE wa_id = $1
              AND constructora_id = $2
              AND DATE_TRUNC('month', timestamp_created_at) = DATE_TRUNC('month', CURRENT_DATE);
            """
            await conn.execute(query_update, wa_id, constructora_id)
            
            logger.info(f"🔓 Conversación desbloqueada para {wa_id}")
            return True
            
    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error al desbloquear conversación: {e}")
        return False
    finally:
        await close_db_connection(conn)
        
async def get_and_clear_pending_messages(wa_id: str, constructora_id: str) -> tuple:
    """
    Obtiene todos los mensajes pendientes y limpia la cola en una única transacción.
    
    Args:
        wa_id: ID de WhatsApp del usuario
        constructora_id: ID de la constructora
        
    Returns:
        Tupla con (mensajes_pendientes, éxito_al_limpiar)
    """
    conn = await get_db_connection()
    try:
        async with conn.transaction():
            # Obtener conversación y bloquear la fila
            query_get = """
            SELECT id, pending_messages 
            FROM conversations
            WHERE wa_id = $1
              AND constructora_id = $2
              AND DATE_TRUNC('month', timestamp_created_at) = DATE_TRUNC('month', CURRENT_DATE)
            FOR UPDATE;
            """
            row = await conn.fetchrow(query_get, wa_id, constructora_id)
            
            if not row:
                logger.warning(f"⚠️ No se encontró conversación para obtener mensajes pendientes: {wa_id}")
                return "[]", False
            
            pending_messages = row["pending_messages"] or "[]"
            
            # Limpiar la cola de mensajes
            query_clear = """
            UPDATE conversations
            SET pending_messages = '[]'
            WHERE id = $1
            RETURNING *;
            """
            result = await conn.fetchrow(query_clear, row["id"])
            
            success = result is not None
            
            return pending_messages, success
            
    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error al obtener/limpiar mensajes pendientes: {e}")
        return "[]", False
    finally:
        await close_db_connection(conn)
        
async def get_conversation_field(conversation_id: int, field_name: str):
    """
    Obtiene el valor de un campo específico de una conversación por su ID.
    
    Args:
        conversation_id: ID de la conversación
        field_name: Nombre del campo a obtener
        
    Returns:
        El valor del campo solicitado o None si no existe o hay un error
    """
    try:
        
        conn = await get_db_connection()
        try:
            # Construcción dinámica de la consulta SQL
            query = f"""
            SELECT {field_name}
            FROM conversations
            WHERE id = $1;
            """
            value = await conn.fetchval(query, conversation_id)
            
            return value
            
        except asyncpg.PostgresError as e:
            logger.error(f"❌ Error al obtener campo de conversación: {e}")
            return None
        finally:
            await close_db_connection(conn)  # Liberar la conexión
            
    except Exception as e:
        logger.error(f"Error en get_conversation_field: {str(e)}")
        return None
    
async def delete_conversation_by_id(conversation_id: int) -> bool:
    """
    Elimina una conversación por su ID de la base de datos.
    
    Args:
        conversation_id: ID de la conversación a eliminar
        
    Returns:
        True si la operación fue exitosa, False si hubo un error o la conversación no existe
    """
    conn = await get_db_connection()
    try:
        async with conn.transaction():
            # Verificamos primero si la conversación existe
            check_query = "SELECT id FROM conversations WHERE id = $1"
            exists = await conn.fetchval(check_query, conversation_id)
            
            if not exists:
                logger.warning(f"⚠️ No se encontró conversación para eliminar con ID: {conversation_id}")
                return False
                
            # Eliminamos la conversación
            delete_query = "DELETE FROM conversations WHERE id = $1"
            await conn.execute(delete_query, conversation_id)
            
            logger.info(f"✅ Conversación eliminada con éxito: {conversation_id}")
            return True
            
    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error al eliminar la conversación: {e}")
        return False
    finally:
        await close_db_connection(conn)
        
async def assign_advisor_to_conversation(conversation: ConversationModel) -> int:
    """
    Asigna un asesor ‘round-robin’ a la conversación:
      1) Elige el asesor con menor cantidad_conversaciones
      2) Incrementa su contador
      3) Guarda asesor_id en conversations
      4) Actualiza el deal en el CRM poniéndole owner_id = crm_id del asesor
    Devuelve el asesor_id asignado.
    """
    conn = await get_db_connection()
    try:
        async with conn.transaction():
            # 1) Seleccionar al next advisor (id + crm_id)
            row = await conn.fetchrow("""
                SELECT id, crm_id
                  FROM asesores
                 WHERE activo = TRUE
                   AND constructora_id = $1
               ORDER BY cantidad_conversaciones ASC
                  FOR UPDATE
                 LIMIT 1
            """, settings.CONSTRUCTORA_ID)
            if not row:
                raise RuntimeError(f"No hay asesores disponibles para {settings.CONSTRUCTORA_ID}")

            asesor_id  = row["id"]
            crm_user_id = row["crm_id"]

            # 2) Incrementar su contador
            await conn.execute("""
                UPDATE asesores
                   SET cantidad_conversaciones = cantidad_conversaciones + 1
                 WHERE id = $1
            """, asesor_id)

            # 3) Guardar en la conversación
            await conn.execute("""
                UPDATE conversations
                   SET asesor_id = $1
                 WHERE id = $2
            """, asesor_id, conversation.id)

        # 4) Fuera de la transacción, actualizamos el deal en el CRM
        if conversation.crm_deal_id and crm_user_id:
            # lead_data solo necesita el owner_id
            await update_deal(
                lead_id=conversation.crm_deal_id,
                lead_data={"user_id": crm_user_id}
            )
            logger.info(f"➡️ Deal {conversation.crm_deal_id} asignado a owner {crm_user_id}")
            

        return asesor_id

    finally:
        await close_db_connection(conn)

async def get_advisor_crm_id(advisor_id: int) -> int:
    """
    Obtiene el crm_id de un asesor por su ID.
    
    Args:
        advisor_id: ID del asesor en la tabla asesores
        
    Returns:
        El crm_id del asesor o None si no existe
    """
    conn = await get_db_connection()
    try:
        query = """
        SELECT crm_id FROM asesores WHERE id = $1
        """
        crm_id = await conn.fetchval(query, advisor_id)
        
        if not crm_id:
            logger.warning(f"⚠️ Asesor con ID {advisor_id} no encontrado o sin crm_id.")
        
        return crm_id

    except asyncpg.PostgresError as e:
        logger.error(f"❌ Error obteniendo crm_id del asesor: {e}")
        return None
    finally:
        await close_db_connection(conn)