
from utils.prompts_util import load_main_prompt, load_project_prompts
import uvicorn
from fastapi import FastAPI,status
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager

from core.config import settings
from core.db_config import init_db_pool, close_db_pool

from api.routers import bot_router
from api.routers import conversation_router
from api.routers import dashboard_router
from schemas.schema_response import Message
from core.logging_config import logger

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("🟢 Ejecutando lifespan: iniciando pool de conexiones...")
    await init_db_pool()
    
    await load_main_prompt("assets/main/main_prompt.txt")
    await load_project_prompts("assets/prompts")
    
    yield
    logger.info("🔴 Cerrando lifespan: cerrando pool de conexiones...")

    await close_db_pool()

app = FastAPI(
    lifespan=lifespan,
    title=settings.PROJECT_NAME,
    description=settings.PROJECT_DESCRIPTION,
)

app.include_router(bot_router.router, prefix="/api/v1/bot", tags=["Bot"])
app.include_router(conversation_router.router, prefix="/api/v1/bot", tags=["Conversación"])
app.include_router(dashboard_router.router, tags=["Dashboard"])

# Static files for dashboard CSS/JS
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get(
    "/",
    status_code=status.HTTP_200_OK,
    summary=settings.HEALT_SUM,
    description=settings.HEALT_DESC
)
async def home_msg() -> Message:
    return Message(
        message="[activo] - BOT_CHATBOT_IA"
    )  

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)