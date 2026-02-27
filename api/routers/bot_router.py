from api.controller.whatsapp_controller import whatsapp_webhook
from fastapi import APIRouter, status

router = APIRouter()

router.add_api_route(
    path="/whatsapp/webhook",
    endpoint=whatsapp_webhook,
    methods=['GET', 'POST'],
    summary="Recibe mensajes y verificación de WhatsApp",
    description="Endpoint que maneja la verificación del webhook y recibe mensajes de la API de WhatsApp",
    status_code=status.HTTP_200_OK
)