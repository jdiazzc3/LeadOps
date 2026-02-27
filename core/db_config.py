import asyncpg
from core.logging_config import logger
from core.config import settings

# 🔹 Aseguramos que `db_pool` es global
db_pool: asyncpg.Pool = None  

async def init_db_pool():
    """
    Inicializa el pool de conexiones a PostgreSQL de forma asíncrona.
    """
    global db_pool  # 🔹 Usamos `global` para asegurarnos de modificar la variable global
    try:
        logger.info("⏳ Iniciando pool de conexiones a PostgreSQL...")
        db_pool = await asyncpg.create_pool(
            database=settings.PSQL_DATABASE,
            host=settings.PSQL_HOST,
            user=settings.PSQL_USER,
            password=settings.PSQL_PASSWORD,
            port=settings.PSQL_PORT,
            min_size=settings.PSQL_MIN_CONNECTIONS,
            max_size=settings.PSQL_MAX_CONNECTIONS
        )
        if db_pool is None:
            logger.error("❌ ERROR: `db_pool` sigue siendo None después de inicializar.")

    except Exception as e:
        logger.error(f"⚠️ Error al crear el pool de conexiones: {e}")
        raise

async def close_db_pool():
    """
    Cierra el pool de conexiones a PostgreSQL.
    """
    global db_pool
    if db_pool:
        await db_pool.close()
        db_pool = None  # 🔹 Aseguramos que `db_pool` se limpia después de cerrarlo
        logger.info("✅ Pool de conexiones cerrado.")
    else:
        logger.warning("⚠️ Intento de cerrar el pool pero `db_pool` es None.")


async def get_db_connection():
    """
    Obtiene una conexión del pool de forma asíncrona.
    """
    global db_pool  # 🔹 Aseguramos que accedemos a la variable global
    if db_pool is None:
        logger.error("❌ ERROR: `db_pool` no está inicializado. ¿Se ejecutó `init_db_pool()`?")
        raise RuntimeError("El pool de conexiones no está inicializado.")
    
    try:
        return await db_pool.acquire()
    except Exception as e:
        logger.error(f"❌ Error al obtener conexión de la base de datos: {e}")
        raise


async def close_db_connection(conn):
    """
    Devuelve la conexión al pool de forma asíncrona.
    """
    global db_pool  # Asegurar que usamos la variable global

    if db_pool is None:
        logger.warning("⚠️ Intento de liberar conexión, pero `db_pool` es None.")
        return

    if conn is None:
        logger.warning("⚠️ Intento de liberar una conexión `None`, no se hace nada.")
        return

    try:
        await db_pool.release(conn)
    except Exception as e:
        logger.error(f"❌ Error al devolver conexión al pool: {e}")
