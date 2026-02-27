import logging
import sys
from core.config import settings

# Define el nivel de logging según el entorno
LOG_LEVEL = logging.DEBUG if settings.ENV == "development" else logging.INFO

# Filtro personalizado para permitir solo logs cuyo nombre inicie con "fastapi"
class FastAPIFilter(logging.Filter):
    def filter(self, record):
        return record.name.startswith("fastapi")

# Configura el logger con el nombre "fastapi"
logger = logging.getLogger("fastapi")
logger.setLevel(LOG_LEVEL)

# Configura un handler para la consola con el filtro aplicado
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(LOG_LEVEL)
console_handler.addFilter(FastAPIFilter())

formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
console_handler.setFormatter(formatter)

# Añade el handler al logger
logger.addHandler(console_handler)

# Evita que los mensajes se propaguen al logger raíz
logger.propagate = False
