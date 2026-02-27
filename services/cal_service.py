import httpx
from datetime import datetime, timedelta, timezone, date
import pytz
from core.logging_config import logger
from services.postgres_service import get_db_connection, close_db_connection

class CalComServiceManager:
    def __init__(self, base_url: str = "https://api.cal.com/v1"):
        self.base_url = base_url
    
    async def get_advisor_calcom_config(self, advisor_id: int) -> dict:
        """
        Obtiene la configuración de Cal.com para un asesor específico
        """
        conn = await get_db_connection()
        try:
            query = """
            SELECT calcom_api_key, calcom_user_id, calcom_event_type_id, 
                calcom_virtual_event_type_id, nombre
            FROM asesores 
            WHERE id = $1 AND calcom_api_key IS NOT NULL
            """
            
            result = await conn.fetchrow(query, advisor_id)
            
            if not result:
                logger.error(f"❌ No se encontró configuración de Cal.com para asesor {advisor_id}")
                return None
            
            return {
                "api_key": result["calcom_api_key"],
                "user_id": result["calcom_user_id"],
                "event_type_id": result["calcom_event_type_id"],  # Presencial
                "virtual_event_type_id": result["calcom_virtual_event_type_id"],  # Virtual
                "advisor_name": result["nombre"]
            }
            
        except Exception as e:
            logger.error(f"❌ Error obteniendo config Cal.com: {str(e)}")
            return None
        finally:
            await close_db_connection(conn)

    def _get_event_type_id(self, config: dict, meeting_type: str) -> int:
        """
        Selecciona el event type ID correcto según el tipo de reunión
        """
        if meeting_type == "virtual" and config.get("virtual_event_type_id"):
            return config["virtual_event_type_id"]
        else:
            return config["event_type_id"]  # Presencial por defecto

    async def create_booking_for_advisor(self, advisor_id: int, attendee_data: dict, start_time: str, meeting_type: str = "presencial", time_zone: str = "America/Bogota"):
        """
        Crear una reserva usando la API v1 de Cal.com del asesor específico
        """
        # Obtener configuración del asesor
        config = await self.get_advisor_calcom_config(advisor_id)
        if not config:
            return None
        
        # Seleccionar el event type según el tipo de reunión
        event_type_id = self._get_event_type_id(config, meeting_type)
        logger.info(f"🟢 Usando evento {meeting_type} (ID: {event_type_id}) para asesor {advisor_id}")
        
        # Convertir horario a formato correcto
        try:
            logger.info(f"🕐 Hora recibida: {start_time}")
            
            if start_time.endswith('Z') or '+' in start_time:
                cal_start_time = start_time.replace('.000Z', 'Z') if '.000Z' in start_time else start_time
            else:
                # Convertir de Colombia a UTC
                colombia_tz = pytz.timezone('America/Bogota')
                utc_tz = pytz.UTC
                
                local_dt = datetime.fromisoformat(start_time)
                
                if local_dt.tzinfo is None:
                    colombia_dt = colombia_tz.localize(local_dt)
                    utc_dt = colombia_dt.astimezone(utc_tz)
                    cal_start_time = utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                else:
                    utc_dt = local_dt.astimezone(utc_tz)
                    cal_start_time = utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            
            logger.info(f"🕐 Hora para Cal.com: {cal_start_time}")
            
        except Exception as e:
            logger.error(f"❌ Error convirtiendo horario: {str(e)}")
            cal_start_time = start_time.replace('.000Z', 'Z') if '.000Z' in start_time else f"{start_time}Z"
        
        # ✅ PAYLOAD PARA API v1 CON API KEY COMO QUERY PARAMETER
        booking_data = {
            "userId": config["user_id"], 
            "eventTypeId": event_type_id,
            "start": cal_start_time,
            "timeZone": time_zone,
            "language": "es",
            "responses": {
                "name": attendee_data.get("name"),
                "email": attendee_data.get("email"),
                "phone": f"+{attendee_data.get('wa_id')}"
            },
            "metadata": {
                "crm_deal_id": str(attendee_data.get("crm_deal_id")),
                "crm_contact_id": str(attendee_data.get("crm_contact_id")),
                "wa_id": f"+{attendee_data.get('wa_id')}",
                "source": "bot_chatbot",
                "advisor_id": str(advisor_id),
                "advisor_name": config["advisor_name"],
                "meeting_type": meeting_type
            }
        }
        
        # ✅ AÑADIR LOCATION SOLO PARA VIRTUALES (API v1 usa objeto)
        if meeting_type == "virtual":
            booking_data["responses"]["location"] = {
                "value": "integrations:google:meet",
                "optionValue": ""
            }
        
        try:
            # ✅ API KEY COMO QUERY PARAMETER (no header Authorization)
            params = {
                "apiKey": config["api_key"]
            }
            
            headers = {
                "Content-Type": "application/json"
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                logger.info(f"📤 Enviando booking data a API v1: {booking_data}")
                
                response = await client.post(
                    f"{self.base_url}/bookings",
                    headers=headers,
                    params=params,  # ✅ API key como query parameter
                    json=booking_data
                )
                
                if response.status_code in [200, 201]:
                    result = response.json()
                    logger.info(f"✅ Booking {meeting_type} creado en Cal.com para asesor {config['advisor_name']}")
                    logger.info(f"📋 Booking response: {result}")
                    
                    # ✅ EXTRAER URL DE VIDEOLLAMADA DIRECTAMENTE DE LA RESPUESTA
                    video_url = None
                    
                    # Buscar en videoCallUrl (campo principal en API v1)
                    if result.get("videoCallUrl"):
                        video_url = result["videoCallUrl"]
                        logger.info(f"🎉 URL de videollamada encontrada en videoCallUrl: {video_url}")
                    
                    # Buscar en references[].meetingUrl como alternativa
                    elif result.get("references"):
                        for ref in result["references"]:
                            if ref.get("meetingUrl"):
                                video_url = ref["meetingUrl"]
                                logger.info(f"🎉 URL de videollamada encontrada en references: {video_url}")
                                break
                    
                    # ✅ NORMALIZAR: inyectar videoCallUrl en el resultado para que downstream siempre lo encuentre
                    if video_url and not result.get("videoCallUrl"):
                        result["videoCallUrl"] = video_url
                        logger.info(f"✅ videoCallUrl normalizado en resultado: {video_url}")
                    
                    return result
                else:
                    logger.error(f"❌ Error creando booking en Cal.com: Status {response.status_code}")
                    logger.error(f"❌ Response: {response.text}")
                    return None
                            
        except Exception as e:
            logger.error(f"❌ Excepción creando booking: {str(e)}")
            return None



    async def get_advisor_availability(self, advisor_id: int, date_from: str, date_to: str, meeting_type: str = "presencial"):
        """
        Obtener disponibilidad del asesor específico
        """
        config = await self.get_advisor_calcom_config(advisor_id)
        if not config:
            logger.error(f"❌ No hay configuración Cal.com para asesor {advisor_id}")
            return None
        
        headers = {
            "Authorization": f"Bearer {config['api_key']}",
            "Content-Type": "application/json"
        }
        
        # ✅ CORRECCIÓN: Convertir fechas a formato ISO 8601 completo
        start_datetime = f"{date_from}T00:00:00.000Z"
        end_datetime = f"{date_to}T23:59:59.999Z"
        
        # ✅ CORRECCIÓN: Usar el event type correcto según el tipo de reunión
        event_type_id = self._get_event_type_id(config, meeting_type)
        
        params = {
            "startTime": start_datetime,
            "endTime": end_datetime,
            "timeZone": "America/Bogota",
            "eventTypeId": event_type_id  # ✅ Usar el event type correcto
        }
        
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    f"https://api.cal.com/v2/slots/available",
                    headers=headers,
                    params=params
                )
                
                if response.status_code == 200:
                    availability_data = response.json()
                    logger.info(f"✅ Disponibilidad obtenida para asesor {advisor_id}")
                    logger.debug(f"🔍 Datos de disponibilidad: {availability_data}")
                    return availability_data
                else:
                    logger.error(f"❌ Error obteniendo disponibilidad: {response.status_code} - {response.text}")
                    return None
                    
        except Exception as e:
            logger.error(f"❌ Excepción obteniendo disponibilidad: {str(e)}")
            return None


    async def get_available_times_for_date(self, advisor_id: int, date: str, meeting_type: str = "presencial") -> list:
        """
        Obtener horarios específicos disponibles para una fecha
        """
        availability = await self.get_advisor_availability(advisor_id, date, date, meeting_type=meeting_type)

        if not availability or not availability.get("data"):
            logger.warning(f"⚠️ No hay data de disponibilidad para {advisor_id} en {date}")
            return []
        
        available_times = []
        
        # 🔍 DEBUGGING: Ver la estructura real de los datos
        logger.debug(f"🔍 Estructura completa de availability: {availability}")
        
        data = availability.get("data", {})
        logger.debug(f"🔍 Data section: {data}")
        
        slots = data.get("slots", [])
        logger.debug(f"🔍 Slots encontrados: {slots}")
        logger.debug(f"🔍 Tipo de slots: {type(slots)}")
        
        # ✅ CORRECCIÓN: Manejar diferentes estructuras de Cal.com API v2
        if isinstance(slots, dict):
            # Estructura: {"2025-06-19": [{"time": "..."}, ...]}
            logger.debug(f"🔍 Slots es un diccionario con fechas como keys")
            date_slots = slots.get(date, [])
            logger.debug(f"🔍 Slots para fecha {date}: {date_slots}")
            
            for slot in date_slots:
                try:
                    if isinstance(slot, dict):
                        # Slot es un objeto: {"time": "2025-06-19T09:00:00-05:00"}
                        start_time_str = slot.get("time", "")
                        logger.debug(f"🔍 Procesando slot dict: {slot}")
                    elif isinstance(slot, str):
                        # Slot es un string: "2025-06-19T09:00:00-05:00"
                        start_time_str = slot
                        logger.debug(f"🔍 Procesando slot string: {slot}")
                    else:
                        logger.warning(f"⚠️ Tipo de slot desconocido: {type(slot)} - {slot}")
                        continue
                    
                    if start_time_str:
                        # Extraer solo la hora del timestamp
                        if "T" in start_time_str:
                            # Formato: "2025-06-19T09:00:00-05:00" -> "09:00"
                            time_part = start_time_str.split("T")[1]
                            if "-" in time_part:
                                time_part = time_part.split("-")[0]
                            elif "+" in time_part:
                                time_part = time_part.split("+")[0]
                            
                            # Extraer HH:MM
                            if ":" in time_part:
                                hour_min = ":".join(time_part.split(":")[:2])
                                available_times.append(hour_min)
                                logger.debug(f"✅ Hora extraída: {hour_min}")
                        else:
                            # Si no tiene formato timestamp, usar tal como está
                            available_times.append(start_time_str)
                            logger.debug(f"✅ Hora directa: {start_time_str}")
                            
                except Exception as e:
                    logger.warning(f"⚠️ Error parseando slot {slot}: {str(e)}")
                    continue
        
        elif isinstance(slots, list):
            # Estructura: [{"time": "..."}, ...] o ["2025-06-19T09:00:00-05:00", ...]
            logger.debug(f"🔍 Slots es una lista directa")
            
            for slot in slots:
                try:
                    if isinstance(slot, dict):
                        # Slot es un objeto
                        start_time_str = slot.get("time", "") or slot.get("start", "")
                        logger.debug(f"🔍 Procesando slot dict: {slot}")
                    elif isinstance(slot, str):
                        # Slot es un string
                        start_time_str = slot
                        logger.debug(f"🔍 Procesando slot string: {slot}")
                    else:
                        logger.warning(f"⚠️ Tipo de slot desconocido: {type(slot)} - {slot}")
                        continue
                    
                    if start_time_str:
                        # Extraer solo la hora del timestamp
                        if "T" in start_time_str:
                            time_part = start_time_str.split("T")[1]
                            if "-" in time_part:
                                time_part = time_part.split("-")[0]
                            elif "+" in time_part:
                                time_part = time_part.split("+")[0]
                            
                            if ":" in time_part:
                                hour_min = ":".join(time_part.split(":")[:2])
                                available_times.append(hour_min)
                                logger.debug(f"✅ Hora extraída: {hour_min}")
                        else:
                            available_times.append(start_time_str)
                            logger.debug(f"✅ Hora directa: {start_time_str}")
                            
                except Exception as e:
                    logger.warning(f"⚠️ Error parseando slot {slot}: {str(e)}")
                    continue
        
        else:
            logger.warning(f"⚠️ Estructura de slots no reconocida: {type(slots)} - {slots}")
        
        # Ordenar y eliminar duplicados
        available_times = sorted(list(set(available_times)))
        logger.info(f"✅ Horarios disponibles para {date}: {available_times}")
        
        return available_times


    async def check_advisor_has_calcom(self, advisor_id: int) -> bool:
        """
        Verifica si un asesor tiene configuración de Cal.com
        """
        config = await self.get_advisor_calcom_config(advisor_id)
        return config is not None

    async def get_availability_for_lead(self, advisor_id: int, date_requested: str = None, meeting_type: str = "presencial") -> dict:
        """
        Obtener disponibilidad para mostrar al lead sin agendar
        Si no se proporciona fecha, muestra disponibilidad para los próximos 7 días
        """
        try:
            # Si no se proporciona fecha, usar los próximos 7 días
            if not date_requested:
                start_date = date.today()
                end_date = start_date + timedelta(days=7)
                date_from = start_date.strftime("%Y-%m-%d")
                date_to = end_date.strftime("%Y-%m-%d")
            else:
                date_from = date_requested
                date_to = date_requested
            
            logger.info(f"🔍 Consultando disponibilidad para asesor {advisor_id} del {date_from} al {date_to}")
            
            # Verificar si el asesor tiene Cal.com configurado
            has_calcom = await self.check_advisor_has_calcom(advisor_id)
            
            if not has_calcom:
                logger.info(f"🟡 Asesor {advisor_id} sin Cal.com, retornando horarios estándar")
                return {
                    "has_calcom": False,
                    "availability": {
                        "message": "Nuestros horarios de atención son de lunes a sábado de 9:00 AM a 4:00 PM. ¿Qué día y hora prefieres para tu cita?"
                    }
                }
            
            # Obtener disponibilidad real de Cal.com
            availability_data = await self.get_advisor_availability(
                advisor_id=advisor_id,
                date_from=date_from,
                date_to=date_to,
                meeting_type=meeting_type
            )
            
            if not availability_data or not availability_data.get("data"):
                logger.warning(f"⚠️ No se pudo obtener disponibilidad para asesor {advisor_id}")
                return {
                    "has_calcom": True,
                    "availability": {
                        "message": "No pude verificar la disponibilidad en este momento. Nuestros horarios regulares son de 9:00 AM a 4:00 PM. ¿Qué día y hora prefieres?"
                    }
                }
            
            # Procesar slots disponibles
            slots_data = availability_data["data"].get("slots", {})
            available_days = {}
            
            if isinstance(slots_data, dict):
                for date_key, date_slots in slots_data.items():
                    available_times = []
                    
                    for slot in date_slots:
                        slot_time = slot.get("time", "")
                        try:
                            # Extraer solo la hora del slot
                            slot_time_clean = slot_time.split('.')[0]
                            slot_dt = datetime.fromisoformat(slot_time_clean.replace("-05:00", ""))
                            time_str = slot_dt.strftime("%H:%M")
                            available_times.append(time_str)
                        except Exception as e:
                            logger.warning(f"⚠️ Error procesando slot {slot_time}: {str(e)}")
                            continue
                    
                    if available_times:
                        # Ordenar horarios y tomar los primeros 6
                        available_times.sort()
                        available_days[date_key] = available_times[:6]
            
            logger.info(f"✅ Disponibilidad procesada para asesor {advisor_id}: {len(available_days)} días con slots")
            
            return {
                "has_calcom": True,
                "availability": available_days,
                "meeting_type": meeting_type
            }
            
        except Exception as e:
            logger.error(f"❌ Error consultando disponibilidad: {str(e)}")
            return {
                "has_calcom": False,
                "availability": {
                    "message": "Nuestros horarios de atención son de lunes a sábado de 9:00 AM a 4:00 PM. ¿Qué día y hora prefieres para tu cita?"
                }
            }
            
    async def reschedule_booking(self, advisor_id: int, booking_id: str, new_start_time: str, time_zone: str = "America/Bogota"):
        """
        Reagendar una cita existente en Cal.com
        """
        config = await self.get_advisor_calcom_config(advisor_id)
        if not config:
            logger.error(f"❌ No hay configuración Cal.com para asesor {advisor_id}")
            return None
        
        # Convertir horario a formato correcto
        try:
            logger.info(f"🕐 Nueva hora recibida: {new_start_time}")
            
            if new_start_time.endswith('Z') or '+' in new_start_time:
                cal_start_time = new_start_time.replace('.000Z', 'Z') if '.000Z' in new_start_time else new_start_time
            else:
                # Convertir de Colombia a UTC
                colombia_tz = pytz.timezone('America/Bogota')
                utc_tz = pytz.UTC
                
                local_dt = datetime.fromisoformat(new_start_time)
                
                if local_dt.tzinfo is None:
                    colombia_dt = colombia_tz.localize(local_dt)
                    utc_dt = colombia_dt.astimezone(utc_tz)
                    cal_start_time = utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                else:
                    utc_dt = local_dt.astimezone(utc_tz)
                    cal_start_time = utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            
            logger.info(f"🕐 Nueva hora para Cal.com: {cal_start_time}")
            
        except Exception as e:
            logger.error(f"❌ Error convirtiendo horario: {str(e)}")
            cal_start_time = new_start_time.replace('.000Z', 'Z') if '.000Z' in new_start_time else f"{new_start_time}Z"
        
        # Payload para reagendar
        reschedule_data = {
            "start": cal_start_time,
            "timeZone": time_zone
        }
        
        try:
            # API KEY como query parameter
            params = {
                "apiKey": config["api_key"]
            }
            
            headers = {
                "Content-Type": "application/json"
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                logger.info(f"📤 Reagendando booking {booking_id} con data: {reschedule_data}")
                
                response = await client.patch(
                    f"{self.base_url}/bookings/{booking_id}",
                    headers=headers,
                    params=params,
                    json=reschedule_data
                )
                
                if response.status_code in [200, 201]:
                    result = response.json()
                    logger.info(f"✅ Booking {booking_id} reagendado exitosamente")
                    logger.info(f"📋 Reschedule response: {result}")
                    return result
                else:
                    logger.error(f"❌ Error reagendando booking: Status {response.status_code}")
                    logger.error(f"❌ Response: {response.text}")
                    return None
                            
        except Exception as e:
            logger.error(f"❌ Excepción reagendando booking: {str(e)}")
            return None

    async def cancel_booking(self, advisor_id: int, booking_id: str, reason: str = "Cancelado por el cliente"):
        """
        Cancelar una cita existente en Cal.com
        """
        config = await self.get_advisor_calcom_config(advisor_id)
        if not config:
            logger.error(f"❌ No hay configuración Cal.com para asesor {advisor_id}")
            return None
        
        try:
            # API KEY como query parameter
            params = {
                "apiKey": config["api_key"],
                "reason": reason  # Enviar razón como query parameter
            }
            
            headers = {
                "Content-Type": "application/json"
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                logger.info(f"📤 Cancelando booking {booking_id} con razón: {reason}")
                
                response = await client.delete(
                    f"{self.base_url}/bookings/{booking_id}",
                    headers=headers,
                    params=params
                )
                
                if response.status_code in [200, 204]:
                    logger.info(f"✅ Booking {booking_id} cancelado exitosamente")
                    return {"success": True, "message": "Cita cancelada correctamente"}
                else:
                    logger.error(f"❌ Error cancelando booking: Status {response.status_code}")
                    logger.error(f"❌ Response: {response.text}")
                    return None
                            
        except Exception as e:
            logger.error(f"❌ Excepción cancelando booking: {str(e)}")
            return None

    async def get_booking_details(self, advisor_id: int, booking_id: str):
        """
        Obtener detalles de una cita específica
        """
        config = await self.get_advisor_calcom_config(advisor_id)
        if not config:
            logger.error(f"❌ No hay configuración Cal.com para asesor {advisor_id}")
            return None
        
        try:
            # API KEY como query parameter
            params = {
                "apiKey": config["api_key"]
            }
            
            headers = {
                "Content-Type": "application/json"
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    f"{self.base_url}/bookings/{booking_id}",
                    headers=headers,
                    params=params
                )
                
                if response.status_code == 200:
                    result = response.json()
                    logger.info(f"✅ Detalles obtenidos para booking {booking_id}")
                    return result
                else:
                    logger.error(f"❌ Error obteniendo booking: Status {response.status_code}")
                    logger.error(f"❌ Response: {response.text}")
                    return None
                            
        except Exception as e:
            logger.error(f"❌ Excepción obteniendo booking: {str(e)}")
            return None

    async def find_booking_by_metadata(self, advisor_id: int, email: str = None):
        """
        Buscar una cita por metadata (deal_id, wa_id) o por email del attendee
        Útil para encontrar citas de un lead específico
        """
        config = await self.get_advisor_calcom_config(advisor_id)
        if not config:
            logger.error(f"❌ No hay configuración Cal.com para asesor {advisor_id}")
            return None
        
        try:
            # API KEY como query parameter
            params = {
                "apiKey": config["api_key"],
                "userId": config["user_id"]
            }
            
            headers = {
                "Content-Type": "application/json"
            }
            
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    f"{self.base_url}/bookings",
                    headers=headers,
                    params=params
                )
                
                if response.status_code == 200:
                    result = response.json()
                    bookings = result.get("bookings", [])  # ✅ CORRECTO: usar "bookings" 
                    logger.info(f"🔍 Total de bookings encontrados: {len(bookings)}")
                    logger.debug(f"🔍 Response structure: {list(result.keys())}")

                    # ✅ BUSCAR SOLO POR EMAIL (más específico y confiable)
                    matching_bookings = []
                    for booking in bookings:
                        attendees = booking.get("attendees", [])
                        booking_status = booking.get("status", "unknown")
                        
                        # ✅ FILTRAR SOLO CITAS ACTIVAS (no canceladas)
                        if booking_status.lower() in ['cancelled', 'canceled']:
                            logger.debug(f"⏭️ Saltando booking {booking.get('id')} - ya está cancelado")
                            continue
                        
                        # ✅ BUSCAR SOLO POR EMAIL EN ATTENDEES
                        if email:
                            for attendee in attendees:
                                if attendee.get("email", "").lower() == email.lower():
                                    logger.info(f"✅ Match por email: {email} (estado: {booking_status})")
                                    matching_bookings.append(booking)
                                    break
                    
                    # ✅ FILTRAR SOLO CITAS FUTURAS (no pasadas)
                    now = datetime.now(timezone.utc)
                    future_bookings = []
                    
                    for booking in matching_bookings:
                        start_time_str = booking.get("startTime", "")
                        try:
                            # Parsear fecha de inicio
                            if start_time_str:
                                # Remover .000Z si existe y parsear
                                clean_time = start_time_str.replace('.000Z', 'Z').replace('Z', '+00:00')
                                booking_start = datetime.fromisoformat(clean_time.replace('Z', '+00:00'))
                                
                                if booking_start > now:
                                    future_bookings.append(booking)
                                    logger.info(f"📋 Cita futura válida - ID: {booking.get('id')}, Inicio: {start_time_str}")
                                else:
                                    logger.debug(f"⏭️ Cita pasada ignorada - ID: {booking.get('id')}, Inicio: {start_time_str}")
                        except Exception as e:
                            logger.warning(f"⚠️ Error parseando fecha {start_time_str}: {str(e)}")
                            # Si no podemos parsear la fecha, incluir la cita por seguridad
                            future_bookings.append(booking)
                    
                    logger.info(f"✅ Encontradas {len(future_bookings)} citas futuras para el email: {email}")
                    return future_bookings
                
                else:
                    logger.error(f"❌ Error obteniendo bookings: Status {response.status_code}")
                    logger.error(f"❌ Response: {response.text}")
                    return None
                            
        except Exception as e:
            logger.error(f"❌ Excepción buscando bookings: {str(e)}")
            return None
