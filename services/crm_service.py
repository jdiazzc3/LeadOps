import httpx
from core.config import settings
from core.logging_config import logger
from pydantic import ValidationError


async def get_crm_deal(person_id:str):
      
    try:

        async with httpx.AsyncClient(timeout=10.0) as client:   
                
            url = f"{settings.CRM_BRIDGE_URL}/persons/{person_id}/deals"

            
            
            response = await client.get(url)
            response.raise_for_status() 
            

            # Si el lead no existe, capturar el error y devolver None
            if response.status_code == 404:
                return None

            response.raise_for_status()  # Lanza error si hay otro problema 4XX o 5XX
            
            return response.json()


    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.info(f"HTTP error occurred en get_crm_lead: {http_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.info(f"Other error occurred on get_crm_lead: {err}")
        return None


async def update_deal(lead_id: str, lead_data: dict):
  
    try:
        # Validar parámetros de entrada
        if not lead_id or not lead_data:
            logger.error("❌ Error en update_deal: lead_id o lead_data no proporcionados")
            return None
            
        async with httpx.AsyncClient(timeout=10.0) as client:   
            url = f"{settings.CRM_BRIDGE_URL}/deals/{lead_id}"
            
            
            response = await client.put(url, json=lead_data)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en update_deal: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en update_deal: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en update_deal: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en update_deal: {err}")
        return None


async def create_person(lead_data: dict):
    try:
        # Validar parámetros de entrada
        if not lead_data:
            logger.error("❌ Error en create_person: lead_data no proporcionado")
            return None
        
        async with httpx.AsyncClient(timeout=10.0) as client:   
            url = f"{settings.CRM_BRIDGE_URL}/persons"
            
            response = await client.post(url, json=lead_data)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en create_person: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en create_person: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en create_person: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en create_person: {err}")
        return None

#crear deal 
async def create_deal(lead_data: dict):
    try:
        # Validar parámetros de entrada
        if not lead_data:
            logger.error("❌ Error en create_deal: lead_data no proporcionado")
            return None
        
        async with httpx.AsyncClient(timeout=10.0) as client:   
            url = f"{settings.CRM_BRIDGE_URL}/deals"
            
            response = await client.post(url, json=lead_data)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en create_deal: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en create_deal: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en create_deal: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en create_deal: {err}")
        return None
    
    
async def get_crm_deal_by_phone(phone: str):
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            url = f"{settings.CRM_BRIDGE_URL}/deals/search/phone/{phone}"

            response = await client.get(url)
            response.raise_for_status()
            
            return response.json()

    except httpx.HTTPStatusError as http_err:
        logger.error(f"Error HTTP al obtener lead: {http_err.response.status_code} - {http_err.response.text}")
        return None
    except httpx.RequestError as req_err:
        logger.error(f"Error de conexión al CRM: {str(req_err)}")
        return None
    except ValidationError as val_err:
        logger.error(f"Error de validación en la respuesta del CRM: {val_err}")
        return None
    except Exception as e:
        logger.error(f"Error inesperado en get_crm_lead_by_phone: {str(e)}")
        return None

async def create_deal_note(note_data: dict):
    """
    Crea una nota en un deal de Pipedrive CRM mediante la API del bridge.
    
    Args:
        lead_id (str): ID del lead en Pipedrive CRM
        note_data (dict): Datos de la nota a crear
        
    Returns:
        dict/Response/None: Respuesta de la API o None si ocurre un error
    """
    try:
        # Validar parámetros de entrada
        if not note_data:
            logger.error("❌ Error en create_deal_note: lead_id o note_data no proporcionados")
            return None
        
        async with httpx.AsyncClient(timeout=10.0) as client:   
            url = f"{settings.CRM_BRIDGE_URL}/deals/notes"
            
            response = await client.post(url, json=note_data)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en create_deal_note: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en create_deal_note: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en create_deal_note: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en create_deal_note: {err}")
        return None
    
async def stage_transition(deal_id: str, stage_id: int):
    """
    Cambia la etapa de un deal en Pipedrive CRM mediante la API del bridge.
    
    Args:
        lead_id (str): ID del lead en Pipedrive CRM
        stage (str): Nueva etapa a la que se desea cambiar el deal
        
    Returns:
        dict/Response/None: Respuesta de la API o None si ocurre un error
    """
    try:
        # Validar parámetros de entrada
        if not deal_id or not stage_id:
            logger.error("❌ Error en stage_transition: lead_id o stage no proporcionados")
            return None
        
        async with httpx.AsyncClient(timeout=10.0) as client:   
            url = f"{settings.CRM_BRIDGE_URL}/deals/{deal_id}/transition/{stage_id}"
            
            
            response = await client.put(url)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en stage_transition: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en stage_transition: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en stage_transition: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en stage_transition: {err}")
        return None
    
async def get_person_by_id(person_id: str):
    """
    Busca una persona en Pipedrive CRM mediante la API del bridge.
    
    Args:
        person_id (str): ID de la persona en Pipedrive CRM
        
    Returns:
        dict/Response/None: Respuesta de la API o None si ocurre un error
    """
    try:
        # Validar parámetros de entrada
        if not person_id:
            logger.error("❌ Error en get_person_by_id: person_id no proporcionado")
            return None
        
        async with httpx.AsyncClient(timeout=10.0) as client:   
            url = f"{settings.CRM_BRIDGE_URL}/persons/{person_id}"
            
            
            response = await client.get(url)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en get_person_by_id: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en get_person_by_id: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en get_person_by_id: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en get_person_by_id: {err}")
        return None
    
async def update_person(person_id: str, person_data: dict):
    """
    Actualiza una persona en Pipedrive CRM mediante la API del bridge.
    
    Args:
        person_id (str): ID de la persona en Pipedrive CRM
        person_data (dict): Datos de la persona a actualizar
        
    Returns:
        dict/Response/None: Respuesta de la API o None si ocurre un error
    """
    try:
        # Validar parámetros de entrada
        if not person_id or not person_data:
            logger.error("❌ Error en update_person: person_id o person_data no proporcionados")
            return None
        
        async with httpx.AsyncClient(timeout=10.0) as client:   
            url = f"{settings.CRM_BRIDGE_URL}/persons/{person_id}"
            
            logger.info(f"json: {person_data}")
            response = await client.put(url, json=person_data)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en update_person: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en update_person: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en update_person: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en update_person: {err}")
        return None
    
async def mark_deal_lost(deal_id: str, reason: str):
    """
    Marca un Deal como perdido en Pipedrive CRM mediante la API del bridge.
    
    Args:
        deal_id (str): ID del deal a marcar como perdido
        reason (str): Razón de pérdida (debe coincidir con una opción válida del CRM)
        
    Returns:
        dict/None: Respuesta de la API o None si ocurre un error
    """
    try:
        # Validar parámetros de entrada
        if not deal_id or not reason:
            logger.error("❌ Error en mark_deal_lost: deal_id o reason no proporcionados")
            return None
        
        # Preparar los datos para la actualización
        deal_data = {
            "status": "lost",
            "lost_reason": reason
        }
        
        async with httpx.AsyncClient(timeout=10.0) as client:
            url = f"{settings.CRM_BRIDGE_URL}/deals/{deal_id}"
            
            response = await client.put(url, json=deal_data)
            response.raise_for_status()
            
            logger.info(f"✅ Deal {deal_id} marcado como perdido, razón: '{reason}'")
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en mark_deal_lost: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en mark_deal_lost: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en mark_deal_lost: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en mark_deal_lost: {err}")
        return None
    
async def mark_deal_open(deal_id: str):
    """
    Marca un Deal como abierto en Pipedrive CRM mediante la API del bridge.
    
    Args:
        deal_id (str): ID del deal a marcar como abierto
        
    Returns:
        dict/None: Respuesta de la API o None si ocurre un error
    """
    try:
        # Validar parámetros de entrada
        if not deal_id:
            logger.error("❌ Error en mark_deal_open: deal_id no proporcionado")
            return None
        
        async with httpx.AsyncClient(timeout=10.0) as client:
            url = f"{settings.CRM_BRIDGE_URL}/deals/{deal_id}/reopen"
            
            response = await client.put(url)
            response.raise_for_status()
            
            logger.info(f"✅ Deal {deal_id} marcado como abierto")
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en mark_deal_open: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en mark_deal_open: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en mark_deal_open: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en mark_deal_open: {err}")
        return None
    
async def create_activity(activity_data: dict):
    try:
        # Validar parámetros de entrada
        if not activity_data:
            logger.error("❌ Error en create_activity: activity_data no proporcionados")
            return None

        async with httpx.AsyncClient(timeout=10.0) as client:
            url = f"{settings.CRM_BRIDGE_URL}/activities"

            response = await client.post(url, json=activity_data)
            response.raise_for_status()
            
            return response.json()
        
    except httpx.HTTPStatusError as http_err:
        # Captura errores de status HTTP
        logger.error(f"HTTP error occurred en create_activity_bot: {http_err}")
        return None
    except httpx.RequestError as req_err:
        # Captura errores de conexión
        logger.error(f"Error de conexión al CRM en create_activity_bot: {req_err}")
        return None
    except ValidationError as val_err:
        # Captura errores de validación de datos
        logger.error(f"Error de validación en create_activity_bot: {val_err}")
        return None
    except Exception as err:
        # Captura cualquier otro error inesperado
        logger.error(f"Other error occurred en create_activity_bot: {err}")
        return None

async def get_activities_by_deal(deal_id: str):
    """
    Obtiene todas las actividades asociadas a un deal específico
    """
    logger.info(f"🔍 Obteniendo actividades para deal {deal_id}")
    
    try:
        async with httpx.AsyncClient() as client:
            url = f"{settings.PIPEDRIVE_BASE_URL}/activities"
            params = {
                "api_token": settings.PIPEDRIVE_API_TOKEN,
                "deal_id": deal_id,
                "limit": 100  # Aumentar límite para obtener todas las actividades
            }
            
            response = await client.get(url)
            response.raise_for_status()
            
            result = response.json()
            if result.get("success"):
                activities = result.get("data", [])
                logger.info(f"✅ Encontradas {len(activities)} actividades para deal {deal_id}")
                return activities
            else:
                logger.error(f"❌ Error obteniendo actividades: {result}")
                return []
                
    except httpx.HTTPStatusError as http_err:
        logger.error(f"HTTP error occurred en get_activities_by_deal: {http_err}")
        return []
    except httpx.RequestError as req_err:
        logger.error(f"Error de conexión al CRM en get_activities_by_deal: {req_err}")
        return []
    except Exception as err:
        logger.error(f"Other error occurred en get_activities_by_deal: {err}")
        return []

async def update_activity(activity_id: str, activity_data: dict):
    """
    Actualiza una actividad específica en Pipedrive
    """
    logger.info(f"🔄 Actualizando actividad {activity_id}")
    
    try:
        if not activity_data:
            logger.error("❌ Error en update_activity: activity_data no proporcionados")
            return None
        
        async with httpx.AsyncClient() as client:
            url = f"{settings.PIPEDRIVE_BASE_URL}/activities/{activity_id}"
            params = {"api_token": settings.PIPEDRIVE_API_TOKEN}
            
            response = await client.put(url, json=activity_data)
            response.raise_for_status()
            
            result = response.json()
            if result.get("success"):
                logger.info(f"✅ Actividad {activity_id} actualizada exitosamente")
                return result
            else:
                logger.error(f"❌ Error actualizando actividad: {result}")
                return None
                
    except httpx.HTTPStatusError as http_err:
        logger.error(f"HTTP error occurred en update_activity: {http_err}")
        return None
    except httpx.RequestError as req_err:
        logger.error(f"Error de conexión al CRM en update_activity: {req_err}")
        return None
    except Exception as err:
        logger.error(f"Other error occurred en update_activity: {err}")
        return None

async def delete_activity(activity_id: str):
    """
    Elimina una actividad específica en Pipedrive
    """
    logger.info(f"🗑️ Eliminando actividad {activity_id}")
    
    try:
        async with httpx.AsyncClient() as client:
            url = f"{settings.PIPEDRIVE_BASE_URL}/activities/{activity_id}"
            params = {"api_token": settings.PIPEDRIVE_API_TOKEN}
            
            response = await client.delete(url)
            response.raise_for_status()
            
            result = response.json()
            if result.get("success"):
                logger.info(f"✅ Actividad {activity_id} eliminada exitosamente")
                return result
            else:
                logger.error(f"❌ Error eliminando actividad: {result}")
                return None
                
    except httpx.HTTPStatusError as http_err:
        logger.error(f"HTTP error occurred en delete_activity: {http_err}")
        return None
    except httpx.RequestError as req_err:
        logger.error(f"Error de conexión al CRM en delete_activity: {req_err}")
        return None
    except Exception as err:
        logger.error(f"Other error occurred en delete_activity: {err}")
        return None

async def delete_activities_by_deal_and_types(deal_id: str, activity_types: list, meeting_type: str = None):
    """
    Elimina actividades específicas de un deal por tipo y títulos relacionados con citas
    """
    logger.info(f"🗑️ Eliminando actividades del deal {deal_id} de tipos: {activity_types} para meeting_type: {meeting_type}")
    
    try:
        # Obtener todas las actividades del deal
        activities = await get_activities_by_deal(deal_id)
        
        if not activities:
            logger.info(f"⚠️ No se encontraron actividades para deal {deal_id}")
            return 0
        
        deleted_count = 0
        for activity in activities:
            activity_type = activity.get("type")
            activity_id = activity.get("id")
            activity_subject = activity.get("subject", "").lower()
            
            # 🔍 LOGGING DETALLADO PARA DEBUG
            logger.info(f"🔍 Analizando actividad ID {activity_id}: tipo='{activity_type}', subject='{activity_subject}'")
            
            should_delete = False
            
            # Eliminar si coincide con los tipos especificados y títulos específicos de citas
            if activity_type in activity_types and activity_id:
                logger.info(f"✅ Actividad {activity_id} coincide con tipos permitidos")
                
                if meeting_type:
                    # Filtrar por títulos específicos relacionados con citas (convertir patrones a lowercase)
                    if activity_type == "meeting":
                        pattern = f"reunión {meeting_type} con cliente"
                        if pattern in activity_subject:
                            should_delete = True
                            logger.info(f"🎯 MATCH meeting: '{pattern}' encontrado en '{activity_subject}'")
                    elif activity_type == "call":
                        pattern = f"llamada de confirmación - {meeting_type}"
                        if pattern in activity_subject:
                            should_delete = True
                            logger.info(f"🎯 MATCH call: '{pattern}' encontrado en '{activity_subject}'")
                    elif activity_type == "whatsapp":
                        pattern1 = "enviar ubicación por whatsapp"
                        pattern2 = f"confirmación de cita {meeting_type} enviada"
                        if pattern1 in activity_subject or pattern2 in activity_subject:
                            should_delete = True
                            logger.info(f"🎯 MATCH whatsapp: patrón encontrado en '{activity_subject}'")
                else:
                    # Sin meeting_type específico, buscar cualquier actividad de cita por patrones generales
                    if activity_type == "meeting" and "reunión" in activity_subject and "con cliente" in activity_subject:
                        should_delete = True
                        logger.info(f"🎯 MATCH meeting general: patrones encontrados en '{activity_subject}'")
                    elif activity_type == "call" and "llamada de confirmación" in activity_subject:
                        should_delete = True
                        logger.info(f"🎯 MATCH call general: patrón encontrado en '{activity_subject}'")
                    elif activity_type == "whatsapp" and ("enviar ubicación" in activity_subject or "confirmación de cita" in activity_subject):
                        should_delete = True
                        logger.info(f"🎯 MATCH whatsapp general: patrón encontrado en '{activity_subject}'")
                
                if not should_delete:
                    logger.warning(f"❌ NO MATCH para actividad {activity_id} ({activity_type}): '{activity_subject}'")
            else:
                logger.warning(f"❌ Actividad {activity_id} no está en tipos permitidos {activity_types} o sin ID")
                
            if should_delete:
                delete_result = await delete_activity(str(activity_id))
                if delete_result:
                    deleted_count += 1
                    logger.info(f"✅ Actividad {activity_id} ({activity_type}) - '{activity.get('subject', '')}' eliminada")
            
        logger.info(f"✅ Total actividades eliminadas: {deleted_count}")
        return deleted_count
        
    except Exception as err:
        logger.error(f"❌ Error eliminando actividades por tipo: {err}")
        return 0