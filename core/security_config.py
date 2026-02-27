from fastapi.security import HTTPBearer

# Instancia de HTTPBearer para extraer el token del header Authorization
security = HTTPBearer()
