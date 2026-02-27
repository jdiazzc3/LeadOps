import json
from fastapi import HTTPException
from openai.types.beta.thread import Thread
from openai.types.beta.threads.run import Run
from datetime import datetime, timezone, timedelta
import pytz

from core.logging_config import logger
from core.config import settings
from models.models import ConversationModel, DealModel, PersonModel
from services.crm_service import create_deal, create_deal_note, create_person, get_crm_deal, get_crm_deal_by_phone, mark_deal_lost, mark_deal_open, stage_transition, update_deal, update_person
from services.openai_service import add_message_user_in_thread, cancel_run_by_thread_and_run, create_new_thread, create_run_in_thread, get_all_message_by_thread, get_all_runs_by_thread, retrive_run, submit_tool_outputs_and_poll_in_run_by_thread

from services.postgres_service import assign_advisor_to_conversation
from utils.postgres_util import exist_conversation_by_current_month, update_conversation
from utils.prompts_util import build_final_prompt, infer_project_name
from utils.system_util import get_weekday, obtener_nombre_variable
from services.crm_service import create_activity, delete_activities_by_deal_and_types, get_activities_by_deal, update_activity
from utils.postgres_util import get_advisor_crm_id_by_conversation
from utils.whatsapp_util import send_text
from services.cal_service import CalComServiceManager  

async def update_lead_status(conversation: ConversationModel) -> dict:
  
    try:
            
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
        
        return response
            
    except Exception as e:
        logger.error(f"❌ Error al actualizar estado del lead: {str(e)}", exc_info=True)
        return None
    
async def ask_vera_for_new_lead_states(wa_id:str, lead_input_message:str, ai_generated_response:str):
    try:
        
        logger.info(f"🚀Iniciando Vera de {wa_id}")
        
        conversation_exchange = f'''
        Estos son los mensajes más recientes entre Laura y el Lead:

        Mensaje entrante del Lead: {lead_input_message}

        Respuesta de Laura: {ai_generated_response}
        '''

        run:Run = None
        conversation:ConversationModel = await exist_conversation_by_current_month(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
        
        if not conversation.vera_thread_id:
            logger.info(f"⏳ CREANDO NUEVO THREAD VERA PARA wa_id {conversation.wa_id}")            
            vera_thread_id = await create_thread()
            column_name = obtener_nombre_variable(vera_thread_id)
            conversation: ConversationModel = await update_conversation(conversation_id=conversation.id,field_name=column_name,value=vera_thread_id)            

            
        if (await cancel_any_run_in_thread (thread_id=conversation.vera_thread_id)):
            if (await add_message_client_in_thread(thread_id=conversation.vera_thread_id,message_client=conversation_exchange)):
                run = await create_new_run_in_thread (thread_id = conversation.vera_thread_id,assistant_id = settings.DISCART_ASSISTANT_ID)

                while True:
                    run = await recuperar_run (thread_id=conversation.vera_thread_id, run_id=run.id)
                                        
                    if run.status == 'completed':
                        
                        new_message = await get_response_ia(thread_id=conversation.vera_thread_id)
                        
                        if new_message:
                            logger.info("✅ Vera ha completado el procesamiento de los mensajes.")
                            return
                        else:
                            logger.error("⚠️ No se encontraron mensajes por parte de la IA en el thread.")
                            return new_message                       
                        
                    elif run.status == 'requires_action' and run.required_action.type == 'submit_tool_outputs':
                        logger.info("🔧 El Vera requiere acciones con tools.")
                    
                        tool_outputs = []

                        for tool_call in run.required_action.submit_tool_outputs.tool_calls:
                            name = tool_call.function.name
                            try:
                                args = json.loads(tool_call.function.arguments or "{}")
                            except json.JSONDecodeError:
                                args = {}
                            reason = args.get("reason", "").strip()
                            
                            logger.info(f"🛠️ Procesando tool_call: {name} con args: {args}")
                            
                            # Manejo de las diferentes herramientas
                            output_message = ""
                                
                            if name.startswith("mark_lead_as_discarded"):
                                
                                logger.info("ENTRANDO A MANEJAR DESCARTADO EN IRIS")
                                
                                # Si tiene CRM, marcar deal como perdido
                                if conversation.crm_deal_id:
                                    await mark_deal_lost(conversation.crm_deal_id, reason)
                                    logger.info(f"Deal {conversation.crm_deal_id} marcado como perdido")
                                
                                # Siempre actualizar estado y motivo en DB
                                discard_label = name.replace('mark_lead_as_discarded_', '').replace('_', ' ').title()
                                await update_conversation(
                                    conversation_id=conversation.id,
                                    field_name="estado_lead",
                                    value=f"Descartado"
                                )
                                await update_conversation(
                                    conversation_id=conversation.id,
                                    field_name="motivo_descarte",
                                    value=f"{discard_label}: {reason}"
                                )
                                logger.info(f"✅ Lead descartado ({discard_label}): {reason}")
                                output_message = f"Prospecto descartado ({discard_label}): {reason}"
                            else: 
                                output_message = f"Tool {name} no está implementado en Iris."
                                logger.error(output_message)                                   

                            tool_outputs.append({
                                "tool_call_id": tool_call.id,
                                "output": output_message
                            })
                                
                        # Submit the tool outputs and poll for the next run status
                        if tool_outputs:
                            
                            run = await enviar_resultado_herramientas (thread_id=conversation.vera_thread_id,run_id=run.id,tool_outputs=tool_outputs)
                            logger.info("✅ Salidas de herramientas enviadas exitosamente.")
                            
                        else:
                            logger.error("⚠️ No hay salidas de herramientas para enviar.")

        
                    elif run.status in ['cancelling', 'cancelled','failed']:
                        logger.error("🛑 El run de vera falló")
                        return None
        
        return None              
        
    except Exception as e:
        logger.info(f"Error en ask_vera_for_new_notes: {e}")    


async def ask_noto_for_new_notes(wa_id:str, lead_input_message:str, ai_generated_response:str):
    try:
        
        logger.info(f"🚀Iniciando Dante de {wa_id}")
        
        conversation_exchange = f'''
        Estos son los mensajes más recientes entre Laura y el Lead:

        Mensaje entrante del Lead: {lead_input_message}

        Respuesta de Laura: {ai_generated_response}

        IMPORTANTE - ADEMÁS de ejecutar herramientas si detectas datos, SIEMPRE genera una nota breve (1-2 líneas máximo) con información útil para que el asesor comercial sepa qué quiere o necesita el cliente. Si no hay nada relevante, responde exactamente "Sin actualizaciones".
        Ejemplo de nota: "Cliente interesado en apartamento de 2 habitaciones, pregunta por financiación VIP"
        Ejemplo de nota: "Quiere agendar cita virtual, trabaja de lunes a viernes"
        '''
        run:Run = None
        conversation:ConversationModel = await exist_conversation_by_current_month(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
        
        if not conversation.noto_thread_id:
            logger.info(f"⏳ CREANDO NUEVO THREAD NOTO PARA wa_id {conversation.wa_id}")            
            noto_thread_id=await create_thread()
            column_name = obtener_nombre_variable(noto_thread_id)
            conversation: ConversationModel = await update_conversation(conversation_id=conversation.id,field_name=column_name,value=noto_thread_id)
            
        if (await cancel_any_run_in_thread (thread_id=conversation.noto_thread_id)):
            if (await add_message_client_in_thread(thread_id=conversation.noto_thread_id,message_client=conversation_exchange)):
                run = await create_new_run_in_thread (thread_id = conversation.noto_thread_id,assistant_id = settings.NOT_ASSISTANT_ID)
                
                while True:
                    run = await recuperar_run (thread_id = conversation.noto_thread_id, run_id = run.id)
                                        
                    if run.status == 'completed':
                        
                        new_message = await get_response_ia(thread_id = conversation.noto_thread_id)
                        
                        if new_message:
                            logger.info("✅ Dante ha completado el procesamiento de los mensajes.")
                            # 📝 Guardar nota si es relevante
                            if new_message and "sin actualizaciones" not in new_message.lower() and "sin actualización" not in new_message.lower():
                                # Refrescar conversación para obtener notas existentes
                                conv_fresh = await exist_conversation_by_current_month(wa_id=wa_id, constructora_id=settings.CONSTRUCTORA_ID)
                                existing_notes = conv_fresh.notas_asesor or ""
                                # Agregar nueva nota con timestamp
                                from datetime import datetime as dt_notes
                                import pytz as pytz_notes
                                now_col = dt_notes.now(pytz_notes.timezone('America/Bogota')).strftime('%d/%m %H:%M')
                                new_note_line = f"[{now_col}] {new_message.strip()}"
                                updated_notes = f"{existing_notes}\n{new_note_line}".strip() if existing_notes else new_note_line
                                await update_conversation(
                                    conversation_id=conv_fresh.id,
                                    field_name="notas_asesor",
                                    value=updated_notes
                                )
                                logger.info(f"📝 Nota de Dante guardada: {new_note_line}")
                            return
                        else:
                            logger.error("⚠️ No se encontraron mensajes por parte de la IA en el thread.")
                            return new_message                       
                        
                    elif run.status == 'requires_action' and run.required_action.type == 'submit_tool_outputs':
                        logger.info("🔧 El asistente requiere acciones con tools.")
    
                        tool_outputs = []

                        for tool_call in run.required_action.submit_tool_outputs.tool_calls:
                            tool_name = tool_call.function.name
                            try:
                                function_args = json.loads(tool_call.function.arguments)
                            except json.JSONDecodeError as e:
                                logger.error(f"⚠️ Error al parsear arguments de la tool {tool_name}: {e}")
                                continue
                            logger.info(f"🛠️ Procesando tool_call: {tool_name} con args: {function_args}")
                            
                            # Manejo de las diferentes herramientas
                            output_message = ""
                                
                            if conversation.crm_contact_id:

                                if tool_name == "update_contact_email":
                                    logger.info("ENTRANDO A MANEJAR ACTUALIZACIÓN DE EMAIL EN DANTE")
                                    contact_email = function_args.get("email") or function_args.get("contact_email")
                                    logger.info(f"obteniendo contacto {contact_email}")
                                    try:
                                        logger.info (f"dentro del try update_contac_email {contact_email}")
                                        
                                        new_email = PersonModel(
                                            email=contact_email
                                        )
                                        
                                        logger.info (f"entrando a update pipedrive person con email actualizado: {new_email}")
                                        await update_person(person_id=conversation.crm_contact_id, person_data=new_email.model_dump(exclude_none=True))
                                        conversation_exist = await exist_conversation_by_current_month(wa_id=conversation.wa_id, constructora_id=settings.CONSTRUCTORA_ID)
                                        await update_conversation(conversation_id=conversation_exist.id, field_name="email", value=contact_email)
                                        logger.info(f"Correo electrónico actualizado en la persona: {conversation.crm_contact_id} con {contact_email}")
                                        output_message = "Correo electrónico del contacto actualizado exitosamente."
                                        logger.info("CORREO ACTUALIZADO USANDO DANTE")
                                    except Exception as e:
                                        logger.error(f"ERROR ACTUALIZANDO EL CORREO EN DANTE: {str(e)}")
                                        output_message = f"Error al actualizar el correo electrónico del contacto: {e}"

                                elif tool_name == "update_contact_name":
                                    logger.info("ENTRANDO A MANEJAR ACTUALIZACIÓN DEL NOMBRE")
                                    contact_name = function_args.get("contact_name")

                                    try:
                                        new_name = PersonModel(name=contact_name)
                                        await update_person(person_id=conversation.crm_contact_id, person_data=new_name.model_dump(exclude_none=True))
                                        
                                        conversation_exist = await exist_conversation_by_current_month(wa_id=conversation.wa_id, constructora_id=settings.CONSTRUCTORA_ID)
                                        await update_conversation(conversation_id=conversation_exist.id, field_name="nombre_lead", value=contact_name)
                                        
                                        if conversation.crm_deal_id:
                                            deal_info = await get_crm_deal(person_id=conversation.crm_contact_id)
                                            if deal_info and "data" in deal_info and deal_info["data"]:
                                                deal_data = deal_info["data"][0]
                                                current_title = deal_data.get("title", "")
                                                if conversation.nombre_lead and conversation.nombre_lead in current_title:
                                                    new_title = current_title.replace(conversation.nombre_lead, contact_name)
                                                else:
                                                    project_name = conversation.proyecto or conversation.estado or "Lead"
                                                    new_title = f"{project_name}: {contact_name}"
                                                await update_deal(lead_id=conversation.crm_deal_id, lead_data={"title": new_title})
                                                logger.info(f"✅ Título del trato actualizado a: {new_title}")
                                        
                                        output_message = "Nombre del contacto actualizado exitosamente."
                                        logger.info("NOMBRE ACTUALIZADO USANDO DANTE")
                                    except Exception as e:
                                        logger.error(f"ERROR ACTUALIZANDO EL NOMBRE EN DANTE: {str(e)}")
                                        output_message = f"Error al actualizar el nombre del contacto: {e}"
                                        
                                else:
                                    output_message = f"Tool {tool_name} no está implementado en Dante."
                                    logger.error(output_message)

                            else:
                                # ✅ Sin CRM: igual actualizamos la DB local
                                if tool_name == "update_contact_email":
                                    contact_email = function_args.get("email") or function_args.get("contact_email")
                                    if contact_email:
                                        conversation_exist = await exist_conversation_by_current_month(wa_id=conversation.wa_id, constructora_id=settings.CONSTRUCTORA_ID)
                                        await update_conversation(conversation_id=conversation_exist.id, field_name="email", value=contact_email)
                                        output_message = f"Email actualizado en DB: {contact_email}"
                                        logger.info(f"✅ Dante actualizó email sin CRM: {contact_email}")
                                    else:
                                        output_message = "No se detectó email válido."
                                elif tool_name == "update_contact_name":
                                    contact_name = function_args.get("contact_name")
                                    if contact_name:
                                        conversation_exist = await exist_conversation_by_current_month(wa_id=conversation.wa_id, constructora_id=settings.CONSTRUCTORA_ID)
                                        await update_conversation(conversation_id=conversation_exist.id, field_name="nombre_lead", value=contact_name)
                                        output_message = f"Nombre actualizado en DB: {contact_name}"
                                        logger.info(f"✅ Dante actualizó nombre sin CRM: {contact_name}")
                                    else:
                                        output_message = "No se detectó nombre válido."
                                else:
                                    output_message = f"Tool {tool_name} no implementado."
                                    logger.error(output_message)

                            tool_outputs.append({
                                "tool_call_id": tool_call.id,
                                "output": output_message
                            })
                                
                        # Submit the tool outputs and poll for the next run status
                        if tool_outputs:
                            
                            run = await enviar_resultado_herramientas (thread_id=conversation.noto_thread_id,run_id=run.id,tool_outputs=tool_outputs)
                            logger.info("✅ Salidas de herramientas enviadas exitosamente.")
                            
                        else:
                            logger.error("⚠️ No hay salidas de herramientas para enviar.")

        
                    elif run.status in ['cancelling', 'cancelled','failed']:
                        logger.error("🛑 El run de noto falló")
                        return None
        
        return None              
        
    except Exception as e:
        logger.info(f"Error en ask_noto_for_new_notes: {e}")    
        
async def create_contact_and_deal_in_crm(conversation: ConversationModel, project_name: str) -> bool:
    try:
        new_person = PersonModel(
            name=conversation.nombre_lead,
            phone="+" + conversation.wa_id
        )
        
        logger.info(f"🟢 CONTACTO A CREAR: {new_person}")
        person_response = await create_person(lead_data=new_person.model_dump(exclude_none=True))
        
        if not person_response:
            logger.error("❌ Error al crear el contacto en el CRM.")
            return False
            
        person_id = person_response["data"]["id"]
        
        conversation = await update_conversation(conversation_id=conversation.id, field_name="crm_contact_id", value=str(person_id))
        logger.info(f"🟢 Se ha creado un nuevo contacto en el CRM: {person_id} origen chat")
        
        deal_data = DealModel(
            title=f"{project_name}: {conversation.nombre_lead}",
            person_id=person_id,
            channel=4,  # ChatBot
            custom_fields={                  
                "099864831ce777a78374070e810ed7ce79b96c07": 53,   # Medio                       
                "cff4f22a4368a2c3813838057bb26035951b786d": 108,   # Fuente
            }
        )
        
        deal_data_dict = deal_data.model_dump(exclude_none=True)
        if "custom_fields" in deal_data_dict:
            for key, value in deal_data_dict.pop("custom_fields").items():
                deal_data_dict[key] = value
                
        deal_response = await create_deal(lead_data=deal_data_dict)
        
        if not deal_response:
            logger.error("❌ Error al crear el trato en el CRM.")
            return False
            
        deal_id = deal_response["data"]["id"]
            
        conversation = await update_conversation(conversation_id=conversation.id, field_name="crm_deal_id", value=str(deal_id))
        
        if conversation.asesor_id is None:
            asesor_id = await assign_advisor_to_conversation(conversation=conversation)
            conversation.asesor_id = asesor_id
            logger.info(f"➡️ Conversación {conversation.id} asignada a asesor {asesor_id}")
        
        conversation = await update_conversation(conversation_id=conversation.id, field_name="estado", value=project_name)
        conversation = await update_conversation(conversation_id=conversation.id, field_name="proyecto", value=project_name)
        
        updated_lead = await update_lead_status(conversation=conversation)
        if not updated_lead:
            logger.error("❌ No se pudo actualizar el estado del lead en la base de datos.")
            return False
        
        logger.info(f"🟢 Se ha creado un nuevo trato en el CRM: {deal_id} origen chat")
        return True
        
    except Exception as e:
        logger.error(f"❌ Error al crear contacto y trato en CRM: {str(e)}", exc_info=True)
        return False

async def handle_user_message(conversation: ConversationModel, assistant_id: str, message_body: str = None) -> str:
    try:
        timestamp_last_message = datetime.now(timezone.utc)
        field_name = obtener_nombre_variable(timestamp_last_message)
        conversation = await update_conversation(conversation_id=conversation.id, field_name=field_name, value=timestamp_last_message)
        
        project_name = infer_project_name(message_body)
        if not project_name:
            if not conversation.estado and conversation.proyecto:
                conversation = await update_conversation(conversation_id=conversation.id, field_name="estado", value=conversation.proyecto)
                project_name = conversation.estado            
            elif not conversation.estado and not conversation.proyecto:
                project_name = "No tiene un proyecto específico asociado"
            else:
                project_name = conversation.estado  
        else:
            if conversation.proyecto and not conversation.crm_contact_id and not conversation.crm_deal_id:
                success = await create_contact_and_deal_in_crm(conversation, project_name)
                if not success:
                    logger.error("❌ No se pudo crear el contacto y trato en el CRM")
            else:
                conversation.estado = project_name  
                conversation = await update_conversation(conversation_id=conversation.id, field_name="estado", value=project_name)
        
        # 🎯 FALLBACK: Asignar asesor si aún no tiene (incluso sin CRM)
        if conversation.asesor_id is None:
            try:
                asesor_id = await assign_advisor_to_conversation(conversation=conversation)
                if asesor_id:
                    conversation.asesor_id = asesor_id
                    logger.info(f"➡️ Asesor {asesor_id} asignado a conversación {conversation.id} (fallback sin CRM)")
                else:
                    logger.warning(f"⚠️ No se pudo asignar asesor a conversación {conversation.id}")
            except Exception as e:
                logger.error(f"❌ Error asignando asesor (fallback): {str(e)}")
        
        logger.info(f"Inyectando instrucciones del proyecto {project_name} en el main prompt.")
        final_prompt = build_final_prompt(project_name)
        prompt_size = len(final_prompt)
        logger.info(f"Tamaño del prompt final: {prompt_size} caracteres")
        
        # Advertencia si el prompt es muy grande (>100k caracteres ≈ 25k tokens)
        if prompt_size > 100000:
            logger.warning(f"⚠️ Prompt muy grande ({prompt_size} caracteres). Podría causar errores.")
        
        if await add_message_client_in_thread(thread_id=conversation.thread_id, message_client=message_body):
            run = await create_new_run_in_thread(
                thread_id=conversation.thread_id,
                assistant_id=assistant_id,
                instructions=final_prompt
            )
            
            if not run:
                return None
            
            while True:
                run = await recuperar_run(thread_id=conversation.thread_id, run_id=run.id)
                               
                if run.status == 'completed':
                    new_message = await get_response_ia(thread_id=conversation.thread_id)
                    
                    if new_message:
                        logger.info(f"💬 NUEVA RESPUESTA DEL ASSISTANT A {conversation.wa_id}")
                        return new_message
                    else:
                        logger.error("⚠️ No se encontraron mensajes por parte de la IA en el thread.")
                        return None
                    
                elif run.status == 'requires_action' and run.required_action.type == 'submit_tool_outputs':
                    logger.info("🔧 El asistente requiere acciones con tools.")
                    
                    tool_outputs = []
                    
                    for tool_call in run.required_action.submit_tool_outputs.tool_calls:
                        tool_name = tool_call.function.name
                        try:
                            function_args = json.loads(tool_call.function.arguments)
                        except json.JSONDecodeError as e:
                            logger.error(f"⚠️ Error al parsear arguments de la tool {tool_name}: {e}")
                            continue
                        
                        logger.info(f"🛠️ Procesando tool_call: {tool_name} con args: {function_args}")
                        
                        output_message = ""
                        
                        #---------------------------------------------------------------------------------------------------------------#
                        
                        if tool_name == "calculate_today":
                            output_message = f"Hoy es {get_weekday()}"
                            
                        #---------------------------------------------------------------------------------------------------------------#  
                            

                        elif tool_name == "check_availability":
                            logger.info("ENTRANDO A MANEJAR CONSULTA DE DISPONIBILIDAD")
                            
                            # Obtener parámetros de la consulta
                            requested_date = function_args.get("date", None)  # Opcional
                            meeting_type = function_args.get("meeting_type", "presencial")  # Virtual o presencial
                            
                            logger.info(f"📅 Fecha solicitada: {requested_date}")
                            logger.info(f"📍 Tipo de reunión: {meeting_type}")
                            
                            # ✅ VALIDACIÓN DE CORRESPONDENCIA DÍA-FECHA
                            if requested_date:
                                try:
                                    date_obj = datetime.strptime(requested_date, "%Y-%m-%d")
                                    actual_day = date_obj.strftime("%A")
                                    
                                    # Traducir día a español
                                    days_spanish = {
                                        "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                                        "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado", "Sunday": "domingo"
                                    }
                                    day_spanish = days_spanish.get(actual_day, actual_day)
                                    
                                    logger.info(f"🗓️ {requested_date} corresponde a {day_spanish}")
                                    
                                except Exception as e:
                                    logger.warning(f"⚠️ Error validando fecha {requested_date}: {str(e)}")
                            
                            try:
                                if conversation.asesor_id:
                                    # Inicializar el servicio de Cal.com
                                    cal_manager = CalComServiceManager()
                                    
                                    # ✅ USAR LA FUNCIÓN CORRECTA SEGÚN EL CASO
                                    if requested_date:
                                        # Fecha específica - usar get_available_times_for_date
                                        logger.info(f"🎯 Consultando horarios específicos para fecha: {requested_date}")
                                        available_times = await cal_manager.get_available_times_for_date(
                                            advisor_id=conversation.asesor_id,
                                            date=requested_date,
                                            meeting_type=meeting_type
                                        )
                                        
                                        if available_times:
                                            # Formatear fecha para mostrar
                                            try:
                                                date_obj = datetime.strptime(requested_date, "%Y-%m-%d")
                                                formatted_date = date_obj.strftime("%A %d de %B")
                                                
                                                # Traducir día a español
                                                days_spanish = {
                                                    "Monday": "Lunes", "Tuesday": "Martes", "Wednesday": "Miércoles",
                                                    "Thursday": "Jueves", "Friday": "Viernes", "Saturday": "Sábado", "Sunday": "Domingo"
                                                }
                                                day_name = date_obj.strftime("%A")
                                                day_spanish = days_spanish.get(day_name, day_name)
                                                formatted_date = formatted_date.replace(day_name, day_spanish)
                                            except:
                                                formatted_date = requested_date
                                            
                                            # Mostrar máximo 6 horarios
                                            times_display = available_times[:6]
                                            times_text = " • ".join(times_display)
                                            
                                            meeting_desc = "videollamada" if meeting_type == "virtual" else "cita presencial"
                                            output_message = (
                                                f"✅ Disponibilidad para {meeting_desc} el *{formatted_date}*:\n\n"
                                                f"🕐 *Horarios disponibles:* {times_text}\n\n"
                                                f"¿Te funciona alguno de estos horarios? 😊"
                                            )
                                        else:
                                            meeting_desc = "videollamada" if meeting_type == "virtual" else "cita presencial"
                                            output_message = f"❌ No hay horarios disponibles para {meeting_desc} el {requested_date}. ¿Te gustaría revisar otra fecha? 📅"
                                            
                                    else:
                                        # Sin fecha específica - usar get_availability_for_lead para rango general
                                        logger.info("🎯 Consultando disponibilidad general (próximos días)")
                                        availability_result = await cal_manager.get_availability_for_lead(
                                            advisor_id=conversation.asesor_id,
                                            date_requested=None,  # Próximos días
                                            meeting_type=meeting_type
                                        )
                                        
                                        if availability_result and availability_result.get("has_calcom"):
                                            # Procesar disponibilidad de Cal.com
                                            availability_data = availability_result["availability"]
                                            
                                            if isinstance(availability_data, dict) and availability_data:
                                                # Formatear respuesta con horarios disponibles
                                                available_info = []
                                                
                                                for date_key, times in availability_data.items():
                                                    try:
                                                        # Formatear fecha
                                                        date_obj = datetime.strptime(date_key, "%Y-%m-%d")
                                                        formatted_date = date_obj.strftime("%A %d de %B")
                                                        
                                                        # Traducir día a español
                                                        days_spanish = {
                                                            "Monday": "Lunes", "Tuesday": "Martes", "Wednesday": "Miércoles",
                                                            "Thursday": "Jueves", "Friday": "Viernes", "Saturday": "Sábado", "Sunday": "Domingo"
                                                        }
                                                        day_name = date_obj.strftime("%A")
                                                        day_spanish = days_spanish.get(day_name, day_name)
                                                        formatted_date = formatted_date.replace(day_name, day_spanish)
                                                        
                                                        # Formatear horarios (máximo 4 por día)
                                                        times_display = times[:4]
                                                        times_text = " • ".join(times_display)
                                                        
                                                        available_info.append(f"📅 *{formatted_date}*: {times_text}")
                                                        
                                                    except Exception as e:
                                                        logger.warning(f"⚠️ Error formateando fecha {date_key}: {str(e)}")
                                                        continue
                                                
                                                if available_info:
                                                    meeting_desc = "videollamada" if meeting_type == "virtual" else "cita presencial"
                                                    output_message = (
                                                        f"✅ Horarios disponibles para {meeting_desc} en los próximos días:\n\n"
                                                        f"{chr(10).join(available_info[:3])}\n\n"
                                                        f"¿Te funciona alguno de estos horarios? 😊"
                                                    )
                                                else:
                                                    output_message = "No encontré horarios disponibles para los próximos días. ¿Te gustaría revisar fechas específicas? 📅"
                                            else:
                                                # Respuesta de error o sin Cal.com
                                                output_message = availability_data.get("message", "Nuestros horarios de atención son de lunes a sábado de 9:00 AM a 4:00 PM. ¿Qué día y hora prefieres para tu cita?")
                                        else:
                                            # Sin Cal.com configurado
                                            output_message = availability_result.get("availability", {}).get("message", "Nuestros horarios de atención son de lunes a sábado de 9:00 AM a 4:00 PM. ¿Qué día y hora prefieres para tu cita?")
                                else:
                                    output_message = "Para consultar horarios específicos necesito asignarte un asesor. Nuestros horarios generales son de lunes a sábado de 9:00 AM a 4:00 PM. ¿Qué día y hora prefieres?"
                                    
                            except Exception as e:
                                logger.error(f"❌ Error consultando disponibilidad: {str(e)}")
                                output_message = "Nuestros horarios de atención son de lunes a sábado de 9:00 AM a 4:00 PM. ¿Qué día y hora prefieres para tu cita?"

                        
                        #---------------------------------------------------------------------------------------------------------------#
                                
                        elif tool_name == "schedule_appointment":
                            # 🔄 Refrescar conversación desde DB para tener email y asesor_id actualizados
                            conversation = await exist_conversation_by_current_month(wa_id=conversation.wa_id, constructora_id=settings.CONSTRUCTORA_ID)
                            
                            if conversation.estado_lead == "Cita Agendada":
                                output_message = f"Lead ya tiene cita agendada previamente"
                                logger.info("ℹ️ Lead ya tenía cita agendada, omitiendo duplicado")
                            else:
                                logger.info("ENTRANDO A MANEJAR INTENCIÓN DE AGENDAR CITA")
                                appointment_date = function_args.get("appointment_date")
                                logger.info(f"📅 Fecha de cita: {appointment_date}")
                                appointment_time = function_args.get("appointment_time")
                                logger.info(f"⏰ Hora de cita: {appointment_time}")
                                meeting_type = function_args.get("meeting_type", "presencial")  # 🎯 Obtener del function_args
                                logger.info(f"📍 Tipo de cita: {meeting_type}")
                                
                                # ✅ VALIDACIÓN DE CORRESPONDENCIA DÍA-FECHA PARA AGENDAMIENTO
                                if appointment_date:
                                    try:
                                        date_obj = datetime.strptime(appointment_date, "%Y-%m-%d")
                                        actual_day = date_obj.strftime("%A")
                                        
                                        # Traducir día a español
                                        days_spanish = {
                                            "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                                            "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado", "Sunday": "domingo"
                                        }
                                        day_spanish = days_spanish.get(actual_day, actual_day)
                                        
                                        logger.info(f"🗓️ AGENDAMIENTO: {appointment_date} corresponde a {day_spanish}")
                                        
                                    except Exception as e:
                                        logger.warning(f"⚠️ Error validando fecha de agendamiento {appointment_date}: {str(e)}")
                                
                                # Convertir a zona horaria de Colombia (UTC-5)
                                if appointment_date and appointment_time:
                                    try:
                                        # Crear datetime con la fecha y hora proporcionadas
                                        datetime_str = f"{appointment_date} {appointment_time}"
                                        appointment_datetime = datetime.strptime(datetime_str, "%Y-%m-%d %H:%M")
                                        
                                        # Establecer zona horaria de Colombia
                                        colombia_tz = pytz.timezone('America/Bogota')
                                        appointment_datetime_colombia = colombia_tz.localize(appointment_datetime)
                                        
                                        # Convertir a UTC para Pipedrive (porque Pipedrive interpreta due_time como UTC)
                                        appointment_datetime_utc = appointment_datetime_colombia.astimezone(pytz.UTC)
                                        
                                        # Extraer fecha y hora en formato UTC para Pipedrive
                                        appointment_date_colombia = appointment_datetime_colombia.strftime("%Y-%m-%d")
                                        appointment_time_utc = appointment_datetime_utc.strftime("%H:%M")
                                        
                                        logger.info(f"🇨🇴 Cita en hora de Colombia: {appointment_date_colombia} {appointment_datetime_colombia.strftime('%H:%M')}")
                                        logger.info(f"🌍 Cita convertida a UTC para Pipedrive: {appointment_time_utc}")
                                        
                                    except Exception as e:
                                        logger.error(f"❌ Error al convertir a zona horaria de Colombia: {str(e)}")
                                        appointment_date_colombia = appointment_date
                                        appointment_time_utc = appointment_time
                                else:
                                    appointment_date_colombia = appointment_date
                                    appointment_time_utc = appointment_time

                                try:
                                    # ✅ VALIDACIÓN OBLIGATORIA DE EMAIL ANTES DE AGENDAR
                                    if not conversation.email or conversation.email.strip() == "":
                                        output_message = "Para agendar tu cita necesito tu correo electrónico. ¿Podrías compartírmelo? 📧 Es obligatorio para confirmar la cita."
                                        logger.warning(f"⚠️ Intento de agendamiento sin email para conversación {conversation.id}")
                                    elif conversation.crm_deal_id:
                                        
                                        # Verificar si el deal está perdido y reabrirlo antes de continuar
                                        deals = await get_crm_deal(person_id=conversation.crm_contact_id)
                                        
                                        if not deals or not deals.get("data") or not deals["data"]:
                                            logger.error("❌ No se encontró el deal asociado al contacto")
                                            output_message = "No se encontró el deal asociado al contacto"
                                        else:
                                            deal_data = deals["data"][0]
                                            deal_status = deal_data.get("status", "").lower()
                                            
                                            if deal_status == "lost":
                                                logger.info(f"🔄 Deal {conversation.crm_deal_id} está perdido, reabriendo...")
                                                reopen_result = await mark_deal_open(deal_id=conversation.crm_deal_id)
                                                
                                                if reopen_result:
                                                    logger.info(f"✅ Deal {conversation.crm_deal_id} reabierto exitosamente")
                                                else:
                                                    logger.error(f"❌ Error al reabrir deal {conversation.crm_deal_id}")
                                                    output_message = "Error al reabrir el deal perdido"
                                            else:
                                                logger.info(f"✅ Deal {conversation.crm_deal_id} está abierto (status: {deal_status})")
                                            
                                            # Proceder solo si el deal está disponible (abierto o reabierto)
                                            if deal_status != "lost" or reopen_result:
                                                # Obtener el crm_id del asesor asignado
                                                advisor_crm_id = await get_advisor_crm_id_by_conversation(conversation.id)
                                                
                                                if not advisor_crm_id:
                                                    logger.error("❌ No se encontró asesor CRM asignado para crear actividades")
                                                    output_message = "No se encontró asesor CRM asignado para crear actividades"
                                                else:
                                                    logger.info(f"🟢 Asesor CRM asignado: {advisor_crm_id}")
                                                    
                                                    # Validar fecha y hora antes de proceder
                                                    if not appointment_date or not appointment_time:
                                                        output_message = "Fecha y hora de la cita no proporcionadas"
                                                        logger.error("❌ Fecha y hora de la cita no proporcionadas")
                                                    else:
                                                        # Inicializar el servicio de Cal.com
                                                        cal_manager = CalComServiceManager()
                                                        
                                                        # Verificar si el asesor tiene Cal.com configurado
                                                        has_calcom = await cal_manager.check_advisor_has_calcom(conversation.asesor_id)
                                                        
                                                        cal_booking_success = False
                                                        cal_booking_data = None
                                                        
                                                        if has_calcom:
                                                            # ✅ USAR get_available_times_for_date PARA VERIFICACIÓN PRECISA
                                                            logger.info(f"🔍 Verificando disponibilidad para asesor {conversation.asesor_id}")
                                                            
                                                            available_times = await cal_manager.get_available_times_for_date(
                                                                advisor_id=conversation.asesor_id,
                                                                date=appointment_date,
                                                                meeting_type=meeting_type
                                                            )
                                                            
                                                            # Verificar si hay disponibilidad general
                                                            if not available_times:
                                                                logger.warning(f"⚠️ No hay horarios disponibles el {appointment_date}")
                                                                should_proceed_with_booking = False
                                                                output_message = f"❌ Lo siento, no hay horarios disponibles el {appointment_date}. ¿Te gustaría revisar otra fecha? 📅"
                                                            else:
                                                                # Verificar si la hora específica está disponible
                                                                requested_time = appointment_time  # Formato HH:MM (ej: "14:30")
                                                                
                                                                if requested_time not in available_times:
                                                                    # Sugerir horarios alternativos
                                                                    logger.warning(f"⚠️ Hora {appointment_time} no disponible el {appointment_date}")
                                                                    should_proceed_with_booking = False
                                                                    
                                                                    alternative_times = available_times[:3]  # Primeros 3 horarios
                                                                    alternatives_text = " • ".join(alternative_times)
                                                                    
                                                                    try:
                                                                        date_obj = datetime.strptime(appointment_date, "%Y-%m-%d")
                                                                        formatted_date = date_obj.strftime("%A %d de %B")
                                                                        
                                                                        # Traducir día a español
                                                                        days_spanish = {
                                                                            "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                                                                            "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado", "Sunday": "domingo"
                                                                        }
                                                                        day_name = date_obj.strftime("%A")
                                                                        day_spanish = days_spanish.get(day_name, day_name)
                                                                        formatted_date = formatted_date.replace(day_name, day_spanish)
                                                                    except:
                                                                        formatted_date = appointment_date
                                                                    
                                                                    output_message = f"❌ Lo siento, las {appointment_time} no está disponible el {formatted_date}. Tengo estos horarios disponibles: {alternatives_text}. ¿Te funciona alguno?"
                                                                else:
                                                                    # Hora disponible - proceder
                                                                    logger.info(f"✅ Horario {appointment_time} confirmado como disponible para {appointment_date}")
                                                                    should_proceed_with_booking = True
                                                        
                                                        else:
                                                            # Sin Cal.com configurado
                                                            if has_calcom:
                                                                logger.warning(f"⚠️ No se pudo verificar disponibilidad para asesor {conversation.asesor_id}, continuando...")
                                                            else:
                                                                logger.info(f"🟡 Asesor {conversation.asesor_id} sin Cal.com, usando solo Pipedrive activities")
                                                            should_proceed_with_booking = True
                                                        
                                                        # Procesar según el resultado de disponibilidad
                                                        if not should_proceed_with_booking:
                                                            # NO HAY DISPONIBILIDAD - El output_message ya fue definido arriba
                                                            logger.info("❌ Cita no agendada por falta de disponibilidad - Assistant responderá")
                                                            
                                                        else:
                                                            # HAY DISPONIBILIDAD - Proceder con el agendamiento
                                                            logger.info(f"🟢 Procediendo con agendamiento para {appointment_date} a las {appointment_time}")
                                                            
                                                            # 🎯 ACTUALIZAR ESTADO DEL LEAD SOLO CUANDO HAY DISPONIBILIDAD CONFIRMADA
                                                            conversation_update = await update_conversation(
                                                                conversation_id=conversation.id,
                                                                field_name="estado_lead",
                                                                value="Cita Agendada"
                                                            )
                                                            
                                                            # 📅 GUARDAR DATOS DE LA CITA EN DB
                                                            from datetime import date as date_type
                                                            appointment_date_obj = datetime.strptime(appointment_date, "%Y-%m-%d").date() if isinstance(appointment_date, str) else appointment_date
                                                            await update_conversation(conversation_id=conversation.id, field_name="appointment_date", value=appointment_date_obj)
                                                            await update_conversation(conversation_id=conversation.id, field_name="appointment_time", value=appointment_time)
                                                            await update_conversation(conversation_id=conversation.id, field_name="appointment_type", value=meeting_type)
                                                            logger.info(f"📅 Datos de cita guardados: {appointment_date} {appointment_time} ({meeting_type})")
                                                            
                                                            if conversation_update:
                                                                logger.info(f"✅ Estado del lead actualizado a 'Cita Agendada'")
                                                            
                                                            stage_result = await stage_transition(deal_id=conversation.crm_deal_id, stage_id=15)
                                                            if stage_result:
                                                                logger.info(f"✅ Deal {conversation.crm_deal_id} movido a stage 'Cita Agendada'")
                                                            else:
                                                                logger.error(f"❌ Error moviendo deal a stage 'Cita Agendada'")
                                                            
                                                            # Formatear datetime para Cal.com
                                                            calcom_datetime_str = f"{appointment_date}T{appointment_time}:00"
                                                            
                                                            attendee_data = {
                                                                "name": conversation.nombre_lead,
                                                                "email": conversation.email,
                                                                "crm_deal_id": conversation.crm_deal_id,
                                                                "crm_contact_id": conversation.crm_contact_id,
                                                                "wa_id": conversation.wa_id
                                                            }
                                                            
                                                            # Intentar agendamiento con Cal.com si está configurado
                                                            if has_calcom:
                                                                # 🎯 Usar el tipo de reunión del function_args
                                                                booking_result = await cal_manager.create_booking_for_advisor(
                                                                    advisor_id=conversation.asesor_id,
                                                                    attendee_data=attendee_data,
                                                                    start_time=calcom_datetime_str,
                                                                    meeting_type=meeting_type  # 🎯 Dinámico desde OpenAI!
                                                                )
                                                                
                                                                if booking_result:
                                                                    cal_booking_success = True
                                                                    booking_data = booking_result  # ✅ booking_result ya ES el objeto booking
                                                                    booking_id = booking_data.get("id", booking_data.get("uid"))
                                                                    
                                                                    cal_booking_data = {
                                                                        "booking_id": booking_id,
                                                                        "booking_url": booking_data.get("booking_url", ""),
                                                                        "video_call_url": booking_data.get("videoCallUrl", "")  # ✅ Campo correcto
                                                                    }
                                                                    
                                                                    logger.info(f"✅ CITA {meeting_type.upper()} CREADA EN CAL.COM - ID: {booking_id}")
                                                                    
                                                                    # 🔗 Extraer URL de videollamada (buscar en videoCallUrl y references)
                                                                    video_url_from_booking = booking_data.get("videoCallUrl", "")
                                                                    if not video_url_from_booking and booking_data.get("references"):
                                                                        for ref in booking_data["references"]:
                                                                            if ref.get("meetingUrl"):
                                                                                video_url_from_booking = ref["meetingUrl"]
                                                                                break
                                                                    
                                                                    if video_url_from_booking:
                                                                        logger.info(f"🔗 URL de videollamada: {video_url_from_booking}")
                                                                        await update_conversation(conversation_id=conversation.id, field_name="appointment_meet_url", value=video_url_from_booking)
                                                                        cal_booking_data["video_call_url"] = video_url_from_booking
                                                                    
                                                                    # URL de videollamada ya enviada al usuario durante la creación

                                                                else:
                                                                    logger.warning("⚠️ Cal.com falló, continuaremos con Pipedrive activities")
                                                            else:
                                                                logger.info(f"🟡 Asesor {conversation.asesor_id} sin Cal.com, usando solo Pipedrive activities")
                                                            
                                                            # 🎯 SIEMPRE CREAR ACTIVIDADES EN PIPEDRIVE (independientemente de Cal.com)
                                                            logger.info("📝 Creando actividades en Pipedrive...")
                                                            
                                                            # Preparar información adicional para actividades
                                                            video_call_info = ""
                                                            if cal_booking_success and cal_booking_data.get("video_call_url"):
                                                                video_call_info = f"\n🔗 Enlace: {cal_booking_data['video_call_url']}"
                                                            
                                                            # 1. Crear actividad principal de la reunión
                                                            meeting_activity = {
                                                                "deal_id": conversation.crm_deal_id,
                                                                "person_id": conversation.crm_contact_id,
                                                                "user_id": 23596399,
                                                                "type": "meeting",
                                                                "subject": f"Reunión {meeting_type} con cliente",
                                                                "due_date": appointment_date_colombia,
                                                                "due_time": f"{appointment_time_utc}:00",
                                                                "duration": "01:00",
                                                                "note": f"Reunión {meeting_type} agendada con {conversation.nombre_lead}. {video_call_info}",
                                                                "done": 0
                                                            }
                                                            
                                                            meeting_activity_result = await create_activity(meeting_activity)
                                                            if meeting_activity_result:
                                                                logger.info(f"✅ Actividad de reunión {meeting_type} creada en Pipedrive")
                                                            
                                                            # 2. Actividad de llamada para confirmación (24 horas antes)
                                                            confirmation_datetime = appointment_datetime_colombia - timedelta(hours=24)
                                                            confirmation_date_colombia = confirmation_datetime.strftime("%Y-%m-%d")
                                                            confirmation_time_utc = confirmation_datetime.astimezone(pytz.UTC).strftime("%H:%M")
                                                            
                                                            confirmation_call_activity = {
                                                                "deal_id": conversation.crm_deal_id,
                                                                "person_id": conversation.crm_contact_id,
                                                                "user_id": 23596399,
                                                                "type": "call",
                                                                "subject": f"Llamada de confirmación - {meeting_type}",
                                                                "due_date": confirmation_date_colombia,
                                                                "due_time": f"{confirmation_time_utc}:00",  
                                                                "duration": "00:15",
                                                                "note": f"Llamar para confirmar asistencia a reunión {meeting_type} del {appointment_date_colombia}.",
                                                                "done": 0
                                                            }
                                                            
                                                            confirmation_activity_result = await create_activity(confirmation_call_activity)
                                                            if confirmation_activity_result:
                                                                logger.info("✅ Actividad de llamada de confirmación creada en Pipedrive")
                                                        
                                                            if meeting_type == "presencial":
                                                                # 3. Actividad de WhatsApp para envío de ubicación (2 horas antes)
                                                                whatsapp_datetime = appointment_datetime_colombia - timedelta(hours=2)
                                                                whatsapp_date_colombia = whatsapp_datetime.strftime("%Y-%m-%d")
                                                                whatsapp_time_utc = whatsapp_datetime.astimezone(pytz.UTC).strftime("%H:%M")
                                                                
                                                                location_activity = {
                                                                    "deal_id": conversation.crm_deal_id,
                                                                    "person_id": conversation.crm_contact_id,
                                                                    "user_id": 23596399,
                                                                    "type": "whatsapp",
                                                                    "subject": "Enviar ubicación por WhatsApp",
                                                                    "due_date": whatsapp_date_colombia,
                                                                    "due_time": f"{whatsapp_time_utc}:00",
                                                                    "duration": "00:05",
                                                                    "note": f"Enviar ubicación exacta por WhatsApp para cita presencial del {appointment_date_colombia}.",
                                                                    "done": 0
                                                                }
                                                                
                                                                location_activity_result = await create_activity(location_activity)
                                                                if location_activity_result:
                                                                    logger.info("✅ Actividad de envío de ubicación creada en Pipedrive")
                                                            
                                                            # 🎯 NO ENVIAR MENSAJE DIRECTO - Dejar que el Assistant lo maneje completamente
                                                            
                                                            # 4. Crear actividad de confirmación enviada
                                                            sent_confirmation_activity = {
                                                                "deal_id": conversation.crm_deal_id,
                                                                "person_id": conversation.crm_contact_id,
                                                                "user_id": 23596399,
                                                                "type": "whatsapp",
                                                                "subject": f"Confirmación de cita {meeting_type} enviada",
                                                                "note": f"Se envió mensaje de confirmación de cita {meeting_type} para {appointment_date_colombia}. Registrado por Laura Chatbot AI.",
                                                                "done": 1
                                                            }
                                                            
                                                            await create_activity(sent_confirmation_activity)
                                                            logger.info("✅ Actividad de confirmación enviada creada en Pipedrive")
                                                            
                                                            # Mensaje de resultado para la IA con información completa para enviar confirmación
                                                            try:
                                                                colombia_tz = pytz.timezone('America/Bogota')
                                                                dt = datetime.strptime(f"{appointment_date} {appointment_time}", "%Y-%m-%d %H:%M")
                                                                dt_colombia = colombia_tz.localize(dt)
                                                                formatted_date = dt_colombia.strftime("%d/%m/%Y")
                                                                formatted_time = dt_colombia.strftime("%H:%M")
                                                                day_name = dt_colombia.strftime("%A")
                                                                
                                                                # Traducir día a español
                                                                days_spanish = {
                                                                    "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                                                                    "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado", "Sunday": "domingo"
                                                                }
                                                                day_spanish = days_spanish.get(day_name, day_name)
                                                                
                                                            except:
                                                                formatted_date = appointment_date_colombia
                                                                formatted_time = appointment_time
                                                                day_spanish = ""
                                                            
                                                            if cal_booking_success and meeting_type == "virtual" and cal_booking_data.get("video_call_url"):
                                                                output_message = (
                                                                    f"✅ CITA VIRTUAL AGENDADA EXITOSAMENTE.\n"
                                                                    f"ENVÍA SIEMPRE AL USUARIO ESTE MENSAJE DE CONFIRMACIÓN:\n\n"
                                                                    f"¡Perfecto! Tu videollamada está confirmada 🎉\n\n"
                                                                    f"📅 *{day_spanish} {formatted_date}* a las *{formatted_time}*\n\n"
                                                                    f"🔗 *Enlace de videollamada:*\n{cal_booking_data['video_call_url']}\n\n"
                                                                    f"💡 *Recomendaciones:*\n"
                                                                    f"• Prueba tu conexión 5 minutos antes\n"
                                                                    f"• Ten a mano tus preguntas sobre el proyecto\n"
                                                                    f"• Busca un lugar tranquilo para la llamada\n\n"
                                                                    f"¡Esperamos conocerte y ayudarte a encontrar tu nuevo hogar! 🏡"
                                                                )
                                                            elif cal_booking_success and meeting_type == "presencial":
                                                                output_message = (
                                                                    f"✅ CITA PRESENCIAL AGENDADA EXITOSAMENTE.\n"
                                                                    f"ENVÍA SIEMPRE AL USUARIO ESTE MENSAJE DE CONFIRMACIÓN:\n\n"
                                                                    f"¡Perfecto! Tu cita presencial está confirmada 🎉\n\n"
                                                                    f"📅 *{day_spanish} {formatted_date}* a las *{formatted_time}*\n\n"
                                                                    f"🏢 *Ubicación:* Cra. 24 #26a-110 a 26a-140, Puerto tejada, Cauca\n\n"
                                                                    f"💡 *Recomendaciones:*\n"
                                                                    f"• Llega 10 minutos antes\n"
                                                                    f"• Trae una identificación válida\n"
                                                                    f"• Prepara tus preguntas sobre el proyecto\n\n"
                                                                    f"📍 Te enviaré el mapa de ubicación\n"
                                                                    f"¡Esperamos conocerte y ayudarte a encontrar tu nuevo hogar! 🏡"
                                                                )
                                                            else:
                                                                # Cita sin Cal.com
                                                                meeting_desc = "videollamada" if meeting_type == "virtual" else "cita presencial"
                                                                output_message = (
                                                                    f"✅ CITA AGENDADA EXITOSAMENTE.\n"
                                                                    f"ENVÍA AL USUARIO ESTE MENSAJE DE CONFIRMACIÓN:\n\n"
                                                                    f"¡Perfecto! Tu {meeting_desc} está confirmada 🎉\n\n"
                                                                    f"📅 *{day_spanish} {formatted_date}* a las *{formatted_time}*\n\n"
                                                                    f"📱 Te contactaremos antes de la cita para confirmar los detalles\n\n"
                                                                    f"¡Esperamos conocerte y ayudarte a encontrar tu nuevo hogar! 🏡"
                                                                )
                                            else:
                                                output_message = "No se pudo reabrir el deal perdido para agendar la cita"
                                                logger.error("❌ Deal perdido no se pudo reabrir")
                                    else:
                                        # Sin crm_deal_id: agendar directamente en Cal.com sin actividades Pipedrive
                                        logger.info("🟡 Sin crm_deal_id, procediendo solo con Cal.com")
                                        
                                        if not appointment_date or not appointment_time:
                                            output_message = "Fecha y hora de la cita no proporcionadas"
                                            logger.error("❌ Fecha y hora no proporcionadas")
                                        else:
                                            cal_manager = CalComServiceManager()
                                            has_calcom = await cal_manager.check_advisor_has_calcom(conversation.asesor_id)
                                            
                                            if not has_calcom:
                                                output_message = "El asesor no tiene Cal.com configurado. Por favor comunícate con nosotros directamente."
                                                logger.error("❌ Sin Cal.com ni CRM deal, no se puede agendar")
                                            else:
                                                available_times = await cal_manager.get_available_times_for_date(
                                                    advisor_id=conversation.asesor_id,
                                                    date=appointment_date,
                                                    meeting_type=meeting_type
                                                )
                                                
                                                if not available_times:
                                                    output_message = f"❌ No hay horarios disponibles el {appointment_date}. ¿Te gustaría revisar otra fecha? 📅"
                                                elif appointment_time not in available_times:
                                                    alternatives_text = " • ".join(available_times[:3])
                                                    output_message = f"❌ Las {appointment_time} no está disponible. Horarios disponibles: {alternatives_text}. ¿Te funciona alguno?"
                                                else:
                                                    calcom_datetime_str = f"{appointment_date}T{appointment_time}:00"
                                                    attendee_data = {
                                                        "name": conversation.nombre_lead,
                                                        "email": conversation.email,
                                                        "wa_id": conversation.wa_id
                                                    }
                                                    booking_result = await cal_manager.create_booking_for_advisor(
                                                        advisor_id=conversation.asesor_id,
                                                        attendee_data=attendee_data,
                                                        start_time=calcom_datetime_str,
                                                        meeting_type=meeting_type
                                                    )
                                                    
                                                    if booking_result:
                                                        await update_conversation(
                                                            conversation_id=conversation.id,
                                                            field_name="estado_lead",
                                                            value="Cita Agendada"
                                                        )
                                                        # 📅 GUARDAR DATOS DE LA CITA EN DB (sin CRM)
                                                        appointment_date_obj = datetime.strptime(appointment_date, "%Y-%m-%d").date() if isinstance(appointment_date, str) else appointment_date
                                                        await update_conversation(conversation_id=conversation.id, field_name="appointment_date", value=appointment_date_obj)
                                                        await update_conversation(conversation_id=conversation.id, field_name="appointment_time", value=appointment_time)
                                                        await update_conversation(conversation_id=conversation.id, field_name="appointment_type", value=meeting_type)
                                                        # 🔗 Extraer URL de videollamada (buscar en videoCallUrl y references)
                                                        video_call_url = booking_result.get("videoCallUrl", "")
                                                        if not video_call_url and booking_result.get("references"):
                                                            for ref in booking_result["references"]:
                                                                if ref.get("meetingUrl"):
                                                                    video_call_url = ref["meetingUrl"]
                                                                    break
                                                        if video_call_url:
                                                            await update_conversation(conversation_id=conversation.id, field_name="appointment_meet_url", value=video_call_url)
                                                            logger.info(f"🔗 URL de videollamada guardada: {video_call_url}")
                                                        logger.info(f"📅 Datos de cita guardados (sin CRM): {appointment_date} {appointment_time} ({meeting_type})")
                                                        meeting_desc = "videollamada" if meeting_type == "virtual" else "cita presencial"
                                                        
                                                        try:
                                                            date_obj = datetime.strptime(appointment_date, "%Y-%m-%d")
                                                            days_spanish = {
                                                                "Monday": "Lunes", "Tuesday": "Martes", "Wednesday": "Miércoles",
                                                                "Thursday": "Jueves", "Friday": "Viernes", "Saturday": "Sábado", "Sunday": "Domingo"
                                                            }
                                                            day_spanish = days_spanish.get(date_obj.strftime("%A"), date_obj.strftime("%A"))
                                                            formatted_date = date_obj.strftime("%d de %B")
                                                            t = datetime.strptime(appointment_time, "%H:%M")
                                                            formatted_time = t.strftime("%I:%M %p").lstrip("0")
                                                        except Exception:
                                                            day_spanish = ""
                                                            formatted_date = appointment_date
                                                            formatted_time = appointment_time
                                                        
                                                        video_msg = f"\n\n🔗 *Enlace para la videollamada:* {video_call_url}" if video_call_url else ""
                                                        
                                                        output_message = (
                                                            f"✅ CITA AGENDADA EXITOSAMENTE.\n"
                                                            f"ENVÍA AL USUARIO ESTE MENSAJE DE CONFIRMACIÓN:\n\n"
                                                            f"¡Perfecto! Tu {meeting_desc} está confirmada 🎉\n\n"
                                                            f"📅 *{day_spanish} {formatted_date}* a las *{formatted_time}*"
                                                            f"{video_msg}\n\n"
                                                            f"📱 Te contactaremos antes de la cita para confirmar los detalles\n\n"
                                                            f"¡Esperamos conocerte y ayudarte a encontrar tu nuevo hogar! 🏡"
                                                        )
                                                        logger.info(f"✅ Cita agendada en Cal.com sin CRM deal — ID: {booking_result.get('id', booking_result.get('uid'))}")
                                                    else:
                                                        output_message = "❌ No se pudo crear la cita. Por favor intenta nuevamente."
                                                        logger.error("❌ Cal.com devolvió error al crear booking sin deal")
                                    
                                except Exception as e:
                                    logger.error(f"❌ Error procesando intención de cita: {str(e)}", exc_info=True)
                                    output_message = f"Error procesando cita: {str(e)}"
                    
                        #---------------------------------------------------------------------------------------------------------------#
                        
                        elif tool_name == "reschedule_or_cancel_appointment":
                            logger.info("ENTRANDO A MANEJAR REAGENDAMIENTO O CANCELACIÓN DE CITA")
                            
                            action = function_args.get("action")  # "reschedule" o "cancel"
                            reason = function_args.get("reason", "Solicitud del cliente")
                            new_date = function_args.get("new_date")  # Solo para reschedule
                            new_time = function_args.get("new_time")  # Solo para reschedule
                            
                            logger.info(f"🔄 Acción solicitada: {action}")
                            logger.info(f"📝 Razón: {reason}")
                            
                            try:
                                if not conversation.crm_deal_id:
                                    output_message = "No se encontró información de cita para modificar"
                                    logger.error("❌ No hay deal_id disponible para buscar citas")
                                else:
                                    # Inicializar el servicio de Cal.com
                                    cal_manager = CalComServiceManager()
                                    
                                    # Buscar la cita existente del lead
                                    existing_bookings = await cal_manager.find_booking_by_metadata(
                                        advisor_id=conversation.asesor_id,
                                        email=conversation.email  
                                    )
                                    
                                    if not existing_bookings:
                                        logger.warning("⚠️ No se encontraron citas en Cal.com para este lead")
                                        
                                        # Verificar si tenía estado de cita agendada
                                        if conversation.estado_lead == "Cita Agendada":
                                            # Cambiar estado a En gestión ya que no hay cita real
                                            await update_conversation(
                                                conversation_id=conversation.id,
                                                field_name="estado_lead",
                                                value="En gestión"
                                            )
                                            
                                            # Eliminar actividades de Pipedrive si existen
                                            try:
                                                if conversation.crm_deal_id:
                                                    from services.crm_service import delete_activities_by_deal_and_types
                                                    
                                                    # Tipos de actividades a eliminar
                                                    activity_types = ["meeting", "call", "whatsapp"]
                                                    
                                                    # Sin meeting_type específico, eliminará cualquier actividad de cita por patrones generales
                                                    deleted_count = await delete_activities_by_deal_and_types(
                                                        deal_id=conversation.crm_deal_id,
                                                        activity_types=activity_types,
                                                        meeting_type=None
                                                    )
                                                    
                                                    logger.info(f"✅ Eliminadas {deleted_count} actividades de Pipedrive para deal {conversation.crm_deal_id}")
                                                    
                                            except Exception as e:
                                                logger.error(f"⚠️ Error eliminando actividades de Pipedrive: {str(e)}")
                                            
                                            if action == "cancel":
                                                output_message = (
                                                    "He revisado tu información y no encuentro ninguna cita activa en nuestro sistema de calendario.\n\n"
                                                    "Es posible que la cita ya haya sido cancelada anteriormente o que haya ocurrido un error de sincronización.\n\n"
                                                    "Si deseas agendar una nueva cita, estaré encantada de ayudarte. ¿Te gustaría conocer nuestros horarios disponibles? 😊"
                                                )
                                            else:
                                                output_message = (
                                                    "No encuentro ninguna cita activa para reagendar en nuestro sistema de calendario.\n\n"
                                                    "¿Te gustaría agendar una nueva cita? Puedo mostrarte nuestros horarios disponibles. 📅"
                                                )
                                        else:
                                            # Usuario no tenía cita agendada previamente
                                            if action == "cancel":
                                                output_message = (
                                                    "No tienes ninguna cita agendada para cancelar en este momento.\n\n"
                                                    "Si deseas agendar una cita, puedo ayudarte con eso. ¿Te gustaría conocer nuestros horarios disponibles? 😊"
                                                )
                                            else:
                                                output_message = (
                                                    "No tienes ninguna cita agendada para reagendar en este momento.\n\n"
                                                    "¿Te gustaría agendar una nueva cita? Puedo mostrarte nuestros horarios disponibles. 📅"
                                                )
                                    
                                    else:
                                        # Hay citas encontradas - tomar la más reciente activa
                                        active_booking = None
                                        for booking in existing_bookings:
                                            if booking.get("status") not in ["cancelled", "completed"]:
                                                active_booking = booking
                                                break
                                        
                                        if not active_booking:
                                            output_message = "No se encontraron citas activas para modificar"
                                            logger.warning("⚠️ Todas las citas encontradas están canceladas o completadas")
                                        else:
                                            booking_id = active_booking.get("id") or active_booking.get("uid")
                                            current_start_time = active_booking.get("startTime")
                                            meeting_type = active_booking.get("metadata", {}).get("meeting_type", "presencial")
                                            
                                            logger.info(f"📋 Cita encontrada - ID: {booking_id}, Inicio: {current_start_time}")
                                            
                                            if action == "cancel":
                                                # Cancelar la cita
                                                cancel_result = await cal_manager.cancel_booking(
                                                    advisor_id=conversation.asesor_id,
                                                    booking_id=booking_id,
                                                    reason=reason
                                                )
                                                
                                                if cancel_result:
                                                    # Actualizar estado del lead
                                                    await update_conversation(
                                                        conversation_id=conversation.id,
                                                        field_name="estado_lead",
                                                        value="En gestión"
                                                    )

                                                    # Formatear fecha y hora de la cita cancelada
                                                    try:
                                                        # Parsear la fecha en formato ISO
                                                        if 'T' in current_start_time:
                                                            start_dt = datetime.fromisoformat(current_start_time.replace('Z', '+00:00'))
                                                        else:
                                                            start_dt = datetime.fromisoformat(current_start_time)
                                                        
                                                        colombia_tz = pytz.timezone('America/Bogota')
                                                        start_colombia = start_dt.astimezone(colombia_tz)
                                                        formatted_date = start_colombia.strftime("%d/%m/%Y")
                                                        formatted_time = start_colombia.strftime("%H:%M")
                                                        day_name = start_colombia.strftime("%A")
                                                        
                                                        # Traducir día a español
                                                        days_spanish = {
                                                            "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                                                            "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado", "Sunday": "domingo"
                                                        }
                                                        day_spanish = days_spanish.get(day_name, day_name)
                                                        
                                                    except:
                                                        formatted_date = "fecha programada"
                                                        formatted_time = "hora programada"
                                                        day_spanish = ""
                                                    
                                                    meeting_desc = "videollamada" if meeting_type == "virtual" else "presencial"
                                                    
                                                    # Eliminar actividades de Pipedrive relacionadas con la cita
                                                    try:
                                                        if conversation.crm_deal_id:
                                                            from services.crm_service import delete_activities_by_deal_and_types
                                                            
                                                            # Tipos de actividades a eliminar
                                                            activity_types = ["meeting", "call", "whatsapp"]
                                                            
                                                            # Pasar el meeting_type para filtrar por títulos específicos
                                                            logger.info(f"🎯 Filtrando actividades por títulos específicos para meeting_type: {meeting_type}")
                                                            
                                                            deleted_count = await delete_activities_by_deal_and_types(
                                                                deal_id=conversation.crm_deal_id,
                                                                activity_types=activity_types,
                                                                meeting_type=meeting_type
                                                            )
                                                            
                                                            logger.info(f"✅ Eliminadas {deleted_count} actividades de Pipedrive para deal {conversation.crm_deal_id}")
                                                            
                                                    except Exception as e:
                                                        logger.error(f"⚠️ Error eliminando actividades de Pipedrive: {str(e)}")
                                                        # No falla la cancelación por error en CRM
                                                    
                                                    output_message = (
                                                        f"✅ CITA CANCELADA EXITOSAMENTE.\n"
                                                        f"ENVÍA AL USUARIO ESTE MENSAJE:\n\n"
                                                        f"Tu {meeting_desc} del *{day_spanish} {formatted_date}* a las *{formatted_time}* ha sido cancelada correctamente ✅\n\n"
                                                        f"📝 *Motivo:* {reason}\n\n"
                                                        f"Si en el futuro deseas agendar nuevamente, estaré aquí para ayudarte. 😊"
                                                    )
                                                    
                                                    logger.info(f"✅ Cita {booking_id} cancelada exitosamente")
                                                else:
                                                    output_message = "❌ No se pudo cancelar la cita. Por favor intenta nuevamente."
                                                    logger.error("❌ Error cancelando cita en Cal.com")
                                            
                                            elif action == "reschedule":
                                                if not new_date or not new_time:
                                                    output_message = "Para reagendar necesito la nueva fecha y hora. ¿Cuándo te gustaría que sea la cita?"
                                                    logger.warning("⚠️ Intento de reagendamiento sin nueva fecha/hora")
                                                else:
                                                    # Verificar disponibilidad del nuevo horario
                                                    available_times = await cal_manager.get_available_times_for_date(
                                                        advisor_id=conversation.asesor_id,
                                                        date=new_date,
                                                        meeting_type=meeting_type
                                                    )
                                                    
                                                    if not available_times:
                                                        output_message = f"❌ No hay horarios disponibles el {new_date}. ¿Te gustaría revisar otra fecha?"
                                                        logger.warning(f"⚠️ No hay disponibilidad para {new_date}")
                                                    elif new_time not in available_times:
                                                        # Sugerir horarios alternativos
                                                        alternative_times = available_times[:3]
                                                        alternatives_text = " • ".join(alternative_times)
                                                        
                                                        try:
                                                            date_obj = datetime.strptime(new_date, "%Y-%m-%d")
                                                            formatted_date = date_obj.strftime("%A %d de %B")
                                                            
                                                            # Traducir día a español
                                                            days_spanish = {
                                                                "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                                                                "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado", "Sunday": "domingo"
                                                            }
                                                            day_name = date_obj.strftime("%A")
                                                            day_spanish = days_spanish.get(day_name, day_name)
                                                            formatted_date = formatted_date.replace(day_name, day_spanish)
                                                        except:
                                                            formatted_date = new_date
                                                        
                                                        output_message = f"❌ Las {new_time} no está disponible el {formatted_date}. Tengo estos horarios: {alternatives_text}. ¿Te funciona alguno?"
                                                    else:
                                                        # Reagendar la cita
                                                        new_datetime_str = f"{new_date}T{new_time}:00"
                                                        
                                                        reschedule_result = await cal_manager.reschedule_booking(
                                                            advisor_id=conversation.asesor_id,
                                                            booking_id=booking_id,
                                                            new_start_time=new_datetime_str
                                                        )
                                                        
                                                        if reschedule_result:
                                                            # Formatear nueva fecha y hora
                                                            try:
                                                                colombia_tz = pytz.timezone('America/Bogota')
                                                                dt = datetime.strptime(f"{new_date} {new_time}", "%Y-%m-%d %H:%M")
                                                                dt_colombia = colombia_tz.localize(dt)
                                                                formatted_date = dt_colombia.strftime("%d/%m/%Y")
                                                                formatted_time = dt_colombia.strftime("%H:%M")
                                                                day_name = dt_colombia.strftime("%A")
                                                                
                                                                # Traducir día a español
                                                                days_spanish = {
                                                                    "Monday": "lunes", "Tuesday": "martes", "Wednesday": "miércoles",
                                                                    "Thursday": "jueves", "Friday": "viernes", "Saturday": "sábado", "Sunday": "domingo"
                                                                }
                                                                day_spanish = days_spanish.get(day_name, day_name)
                                                                
                                                            except:
                                                                formatted_date = new_date
                                                                formatted_time = new_time
                                                                day_spanish = ""
                                                            
                                                            meeting_desc = "videollamada" if meeting_type == "virtual" else "cita presencial"
                                                            
                                                            # Obtener detalles actualizados de la cita
                                                            updated_booking = await cal_manager.get_booking_details(
                                                                advisor_id=conversation.asesor_id,
                                                                booking_id=booking_id
                                                            )
                                                            
                                                            video_call_info = ""
                                                            if meeting_type == "virtual" and updated_booking:
                                                                video_url = updated_booking.get("data", {}).get("videoCallUrl", "")
                                                                if video_url:
                                                                    video_call_info = f"\n\n🔗 *Enlace de videollamada:*\n{video_url}"
                                                            
                                                            location_info = ""
                                                            if meeting_type == "presencial":
                                                                location_info = f"\n\n🏢 *Ubicación:* Cra. 24 #26a-110 a 26a-140, Puerto tejada, Cauca"
                                                            
                                                            # Actualizar actividades de Pipedrive con nueva fecha
                                                            try:
                                                                if conversation.deal_id:
                                                                    from services.crm_service import get_activities_by_deal, update_activity
                                                                    
                                                                    # Obtener actividades relacionadas con la cita
                                                                    activities = await get_activities_by_deal(conversation.deal_id)
                                                                    
                                                                    if activities:
                                                                        # Actualizar fecha de actividades de tipo meeting, confirmation_call y location
                                                                        for activity in activities:
                                                                            activity_type = activity.get("type", "")
                                                                            if activity_type in ["meeting", "call", "whatsapp"]:
                                                                                # Nueva fecha en formato ISO para Pipedrive
                                                                                new_due_date = dt_colombia.strftime("%Y-%m-%d")
                                                                                new_due_time = dt_colombia.strftime("%H:%M")
                                                                                
                                                                                await update_activity(
                                                                                    activity_id=activity["id"],
                                                                                    due_date=new_due_date,
                                                                                    due_time=new_due_time
                                                                                )
                                                                        
                                                                        logger.info(f"✅ Actividades de Pipedrive actualizadas para deal {conversation.deal_id} con nueva fecha {new_due_date} {new_due_time}")
                                                                        
                                                            except Exception as e:
                                                                logger.error(f"⚠️ Error actualizando actividades de Pipedrive: {str(e)}")
                                                                # No falla el reagendamiento por error en CRM
                                                            
                                                            output_message = (
                                                                f"✅ CITA REAGENDADA EXITOSAMENTE.\n"
                                                                f"ENVÍA AL USUARIO ESTE MENSAJE:\n\n"
                                                                f"¡Perfecto! Tu {meeting_desc} ha sido reagendada 🎉\n\n"
                                                                f"📅 *Nueva fecha:* {day_spanish} {formatted_date} a las *{formatted_time}*\n"
                                                                f"📝 *Motivo del cambio:* {reason}"
                                                                f"{video_call_info}"
                                                                f"{location_info}\n\n"
                                                                f"¡Esperamos verte en la nueva fecha! 😊"
                                                            )
                                                            
                                                            logger.info(f"✅ Cita {booking_id} reagendada para {new_date} {new_time}")
                                                        else:
                                                            output_message = "❌ No se pudo reagendar la cita. Por favor intenta nuevamente."
                                                            logger.error("❌ Error reagendando cita en Cal.com")
                                            else:
                                                output_message = f"Acción '{action}' no reconocida. Usa 'reschedule' o 'cancel'."
                                                logger.error(f"❌ Acción no válida: {action}")
                                                
                            except Exception as e:
                                logger.error(f"❌ Error procesando reagendamiento/cancelación: {str(e)}", exc_info=True)
                                output_message = f"Error procesando la solicitud: {str(e)}"

                        #---------------------------------------------------------------------------------------------------------------#

                        elif tool_name == "update_contact_email":
                            logger.info("ENTRANDO A MANEJAR ACTUALIZACIÓN DE EMAIL (Laura)")
                            contact_email = function_args.get("email") or function_args.get("contact_email")
                            logger.info(f"📧 Email recibido: {contact_email}")
                            try:
                                new_email = PersonModel(email=contact_email)
                                if conversation.crm_contact_id:
                                    await update_person(
                                        person_id=conversation.crm_contact_id,
                                        person_data=new_email.model_dump(exclude_none=True)
                                    )
                                conversation_exist = await exist_conversation_by_current_month(
                                    wa_id=conversation.wa_id,
                                    constructora_id=settings.CONSTRUCTORA_ID
                                )
                                updated = await update_conversation(
                                    conversation_id=conversation_exist.id,
                                    field_name="email",
                                    value=contact_email
                                )
                                if updated:
                                    conversation.email = contact_email
                                    logger.info(f"✅ Email actualizado en DB: {contact_email}")
                                output_message = "Correo electrónico actualizado exitosamente."
                            except Exception as e:
                                logger.error(f"ERROR ACTUALIZANDO EMAIL (Laura): {str(e)}")
                                output_message = f"Error al actualizar el correo: {e}"

                        #---------------------------------------------------------------------------------------------------------------#
                    
                        else:
                            output_message = f"Tool {tool_name} no está implementado."
                            logger.info(f"⚠️ {output_message}")
                        
                        tool_outputs.append({
                            "tool_call_id": tool_call.id,
                            "output": output_message
                        })
                    
                    if tool_outputs:
                        run = await enviar_resultado_herramientas(thread_id=conversation.thread_id, run_id=run.id, tool_outputs=tool_outputs)
                    else:
                        logger.error("⚠️ No hay salidas de herramientas para enviar.")
                
                elif run.status in ['cancelling', 'cancelled', 'failed']:
                    logger.error("🛑 El run ia falló")
                    return None
        
        return None
    
    except Exception as e:
        logger.error(f"Unexpected error in handle_user_message: {str(e)}")
        return None

async def enviar_resultado_herramientas(thread_id:str,run_id:str, tool_outputs):
    try:
        
        return await submit_tool_outputs_and_poll_in_run_by_thread (thread_id = thread_id, run_id = run_id, tool_outputs = tool_outputs)
    
    except Exception as e:
        logger.error(f"Unexpected error in enviar_resultado_herramientas: {str(e)}")
        raise HTTPException(status_code=500, detail="An unexpected error occurred")     

async def get_response_ia(thread_id:str):
    try:
        
        messages = await get_all_message_by_thread(thread_id=thread_id)
        
        if messages.data and messages.data[0].role == "assistant":
            
            new_message = messages.data[0].content[0].text.value

            return new_message
        else:
            return None
  
    except Exception as e:
        logger.error(f"Unexpected error in get_response_ia: {str(e)}")
        raise HTTPException(status_code=500, detail="An unexpected error occurred")   

async def recuperar_run(thread_id:str,run_id:str):
    try:
        
        return await retrive_run (thread_id = thread_id, run_id = run_id)
    
    except Exception as e:
        logger.error(f"Unexpected error in recuperar_run: {str(e)}")
        raise HTTPException(status_code=500, detail="An unexpected error occurred")      
    
async def create_new_run_in_thread(thread_id:str,assistant_id:str,instructions:str = None):
    try:
        
        return await create_run_in_thread(thread_id = thread_id, assistant_id = assistant_id, instructions = instructions)
    
    except Exception as e:
        logger.error(f"Unexpected error in create_new_run_in_thread: {str(e)}")
        raise HTTPException(status_code=500, detail="An unexpected error occurred")                

async def add_message_client_in_thread (thread_id:str,message_client:str):
    try:   
        await add_message_user_in_thread(thread_id= thread_id, message_user = message_client)
        return True
    except Exception as e:
        logger.error(f"Error en : add_message_client_in_thread: {str(e)}")
        return None 
async def cancel_any_run_in_thread (thread_id:str):
    try:
        runs = await get_all_runs_by_thread(thread_id = thread_id)
        
        if runs and runs.data:
            for existing_run in runs.data:
                # Si encontramos un estado finalizado, salimos del bucle
                if existing_run.status in ['completed', 'failed', 'cancelled', 'cancelling', 'expired']:

                    break
                
                await cancel_run_by_thread_and_run(thread_id=thread_id, run_id=existing_run.id)
        
        return True    
        
    except Exception as e:
        logger.error(f"Unexpected error in cancel_any_run_in_thread: {str(e)}")
        return None
    
async def create_thread() -> str :
    try:
        thread:Thread = await create_new_thread()
        if thread:
            return thread.id
        return thread
    
    except Exception as e:
        logger.error(f"Error en : create_thread: {str(e)}")
        return None