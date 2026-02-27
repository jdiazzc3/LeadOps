from core.db_config import close_db_connection, get_db_connection
from models.models import ConversationModel
from services.crm_service import update_deal
from utils.whatsapp_util import send_text, send_document, send_location
from utils.project_detectors import (
    is_asesor_request, is_presencial_request, is_sala_ventas, is_location_request, is_brochure_request, is_jardines_project, is_virtual_request
)
from core.logging_config import logger

PROJECT_SECTOR_MAPPING = {
    "Jardines del Valle": "Puerto Tejada",
}

LOCATION_MAPPING: list[tuple] = [
    (is_jardines_project, {
        "latitude": 3.240477110094053,
        "longitude": -76.42310313649385,
        "name": "Jardines del Valle - Sala de Ventas",
        "address": "Cra. 24 #26a-110 a 26a-140, Puerto Tejada, Cauca"
    })
]
# Mapeo de brochures 
BROCHURE_MAPPING = [
    (is_jardines_project, "https://jhonnet223455.github.io/brochures/new-ciudad-amiga.pdf", "Jardines_del_Valle.pdf"),
]

async def send_complementary_message(ia_response: str, wa_id: str, conversation: ConversationModel, phone_number_id: str | None = None, user_message: str = "") -> None:
    try:
        # Lógica de detección:
        # - Si el LEAD lo pidió en su mensaje → enviar siempre
        # - Si LAURA lo menciona en su respuesta → enviar SOLO si es una afirmación (no una pregunta ofreciendo)
        #   Una pregunta como "¿Te gustaría ver los planos?" NO debe disparar el envío
        #   Una afirmación como "Te envío el brochure" SÍ debe disparar el envío
        
        lead_requested_brochure = is_brochure_request(user_message) if user_message else False
        laura_sending_brochure = is_brochure_request(ia_response) and not _is_offering_question(ia_response, "brochure")
        
        lead_requested_location = (is_location_request(user_message) and is_sala_ventas(user_message)) if user_message else False
        # Para ubicación en respuesta de Laura: debe contener keywords Y no ser pregunta ofreciendo
        laura_sending_location = (is_location_request(ia_response) and is_sala_ventas(ia_response) 
                                  and not _is_offering_question(ia_response, "ubicación"))
        
        # 1) Enviar brochure si el lead lo pidió O Laura confirma que lo envía
        if lead_requested_brochure or laura_sending_brochure:
            for detector, media, filename in BROCHURE_MAPPING:
                if detector(ia_response) or (user_message and detector(user_message)):
                    logger.info(f"🟢 Solicitud de brochure detectada en {wa_id} (lead={lead_requested_brochure}, laura={laura_sending_brochure})")
                    if phone_number_id is not None:
                        await send_document(
                            wa_id=wa_id,
                            document_url=media,
                            filename=filename,
                            phone_number_id=phone_number_id
                        )
                        logger.info(f"🟢 Brochure enviado a {wa_id}: {filename}")
                    return
        
        # 2) Enviar ubicación si el lead la pidió O Laura confirma que la envía
        if lead_requested_location or laura_sending_location:
            for detector, loc_params in LOCATION_MAPPING:
                if detector(ia_response) or (user_message and detector(user_message)):
                    logger.info(f"🟢 Solicitud de ubicación detectada en {wa_id}")
                    if phone_number_id is not None:
                        await send_location(
                            wa_id=wa_id,
                            latitude=float(loc_params.get("latitude", 0)),
                            longitude=float(loc_params.get("longitude", 0)),
                            name=str(loc_params.get("name", "")),
                            address=str(loc_params.get("address", "")),
                            phone_number_id=phone_number_id
                        )
                        logger.info(f"📍 Ubicación de sala de ventas enviada a {wa_id}")                
                    return
        
        # 3) Enviar asesor si es solicitado (solo en respuesta de Laura)
        if is_asesor_request(ia_response):
            logger.info(f"🟢 Solicitud de asesor detectada en {wa_id}")
            if conversation.crm_deal_id:
                update_payload = {
                    "label": 112  
                 }
                await update_deal(lead_id=conversation.crm_deal_id, lead_data=update_payload)
            
            return
        
        logger.info(f"✅ Procesamiento de mensajes complementarios finalizado para {wa_id}")
        
    except Exception as e:
        logger.error(f"❌ Error en send_complementary_message para {wa_id}: {str(e)}")


def _is_offering_question(text: str, keyword: str) -> bool:
    """
    Detecta si Laura está OFRECIENDO/PREGUNTANDO si el lead quiere algo (no enviar aún)
    vs CONFIRMANDO que lo envía (sí enviar).
    
    Pregunta (NO enviar): "¿Te gustaría ver los planos?" / "¿Quieres que te comparta la ubicación?"
    Afirmación (SÍ enviar): "Te envío el brochure" / "Te comparto el mapa con la ubicación"
    
    CLAVE: Analiza oración por oración, no todo el texto junto,
    para evitar falsos positivos cuando hay una afirmación Y una pregunta en el mismo mensaje.
    """
    import re
    text_lower = text.lower()
    
    # Si el keyword no aparece, no es relevante
    if keyword.lower() not in text_lower:
        return False
    
    # Frases que confirman envío → NO es pregunta (enviar)
    sending_patterns = [
        "te envío",
        "te mando", 
        "te comparto el mapa",
        "te adjunto",
        "aquí tienes",
        "te lo envío",
        "te lo mando",
    ]
    
    # Si hay una frase de confirmación de envío junto al keyword → NO es pregunta
    # Dividir en oraciones para analizar contexto local
    sentences = re.split(r'[.!?]+', text_lower)
    
    for sentence in sentences:
        if keyword.lower() in sentence:
            # Esta oración contiene el keyword - ¿es afirmación o pregunta?
            for pattern in sending_patterns:
                if pattern in sentence:
                    return False  # Es una afirmación de envío → NO es pregunta
    
    # Si llegamos aquí, el keyword existe pero no hay afirmación de envío
    # Verificar si hay pregunta ofreciendo
    offering_patterns = [
        "¿te gustaría",
        "¿quieres que",
        "¿te lo mando",
        "¿te lo envío",
        "¿te interesa ver",
        "¿te interesa recibir",
        "¿quieres ver",
        "¿quieres recibir",
        "te puedo enviar",
        "te puedo mandar",
        "te puedo compartir",
        "¿te lo comparto",
    ]
    
    for sentence in sentences:
        if keyword.lower() in sentence:
            for pattern in offering_patterns:
                if pattern in sentence:
                    return True  # Pregunta ofreciendo en la MISMA oración → es pregunta
    
    return False