from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """
    Configuración de la aplicación basada en variables de entorno.
    """
    model_config = SettingsConfigDict(
        env_file="./.env",
        env_ignore_empty=True,
        extra="ignore",
    )
    
    # Variables de entorno generales
    ENV: str
    CONSTRUCTORA_ID: str
    
    # WhatsApp API configuration - Número Principal (Laura)
    VERSION: str
    PHONE_NUMBER_ID: str
    ACCESS_TOKEN: str
    APP_ID: str
    VERIFY_TOKEN: str
    
    PIPEDRIVE_API_TOKEN: str 
    
    # OpenAI configuration
    OPENAI_API_KEY: str
    ASSISTANT_ID: str
    NOT_ASSISTANT_ID: str
    DISCART_ASSISTANT_ID: str
    
    # PostgreSQL configuration
    PSQL_USER: str
    PSQL_PASSWORD: str
    PSQL_PORT: str
    PSQL_HOST: str
    PSQL_DATABASE: str
    PSQL_MIN_CONNECTIONS: int
    PSQL_MAX_CONNECTIONS: int
    
    # External APIs
    CRM_BRIDGE_URL: str
    PIPEDRIVE_BASE_URL: str = "https://api.pipedrive.com/v1"
    
    # Constantes de la aplicación
    PROJECT_NAME: str = "Backend de la IA del Bot"
    PROJECT_DESCRIPTION: str = "Backend API Rest que controla la IA del Bot"
    
    # Constantes para documentación de endpoints
    HEALT_SUM: str = "Verificar estado del microservicio"
    HEALT_DESC: str = "Endpoint para verificar si el microservicio está activo y funcionando correctamente."    
    
    WHATSAPP_TEMPLATE_SEND_SUM: str = "Envía un template a un usuario vía WhatsApp"
    WHATSAPP_TEMPLATE_SEND_DESC: str = "Este endpoint permite enviar mensajes templates a un usuario através de la API de WhatsApp"  
    
# Instancia de configuración global
settings = Settings()