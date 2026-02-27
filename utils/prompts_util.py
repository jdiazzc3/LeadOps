import os
import aiofiles
from core.logging_config import logger

# Diccionario global para cachear el main prompt
main_prompt_cache = None

# Diccionario global para cachear las instrucciones de los proyectos
project_cache = {}

async def load_main_prompt(file_path: str) -> None:
    global main_prompt_cache
    try:
        async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
            main_prompt_cache = await f.read()
        logger.info("Main prompt cargado correctamente.")
    except Exception as e:
        logger.error(f"Error al cargar el main prompt: {e}")
        main_prompt_cache = None


async def load_project_prompts(folder_path: str) -> None:
    """
    Lee todos los archivos .txt en 'folder_path' y almacena en project_cache,
    donde la clave es el nombre del proyecto (por ejemplo, 'Acento') y el valor
    es el contenido del archivo.
    """
    if not os.path.isdir(folder_path):
        logger.error(f"No existe la carpeta de prompts: {folder_path}")
        return
    
    for filename in os.listdir(folder_path):
        if filename.endswith(".txt"):
            project_name = filename.replace(".txt", "")
            file_path = os.path.join(folder_path, filename)
            logger.info(f"Cargando prompts para el proyecto: {project_name}")
            try:
                async with aiofiles.open(file_path, "r", encoding="utf-8") as f:
                    content = await f.read()
                    project_cache[project_name] = content
            except Exception as e:
                logger.error(f"Error leyendo {file_path}: {str(e)}")
    
    logger.info(f"Cache de proyectos cargada: {list(project_cache.keys())}")

def build_final_prompt(project_name: str) -> str:
    """
    Retorna el main prompt con las instrucciones específicas del proyecto inyectadas.
    """
    if not main_prompt_cache:

        return None
    
    project_instructions = project_cache.get(project_name, "No se encontraron instrucciones para este proyecto.")
    
    # Usamos la función .format() para reemplazar el placeholder
    final_prompt = main_prompt_cache.format(project_instructions=project_instructions)
    return final_prompt

def infer_project_name(message: str) -> str:
    """
    Infiere el nombre del proyecto basado en palabras clave en el mensaje.
    Si se detecta más de un proyecto, devuelve None.
    
    Args:
        message: El mensaje de texto a analizar
        
    Returns:
        str: Nombre del proyecto encontrado, o None si no se encontró o si hay ambigüedad
    """
    keywords = {
        "Jardines del Valle": ["jardines del valle", "jardines"],
    }

    # Convertimos el mensaje a minúsculas para la comparación
    msg_lower = message.lower()
    
    # Lista para almacenar los proyectos encontrados
    projects_found = []

    for project, words in keywords.items():
        for word in words:
            if word.lower() in msg_lower:
                projects_found.append(project)
                break  # Salimos del bucle interno una vez encontrada una coincidencia para este proyecto
    
    # Si se encontró exactamente un proyecto, lo devolvemos
    if len(projects_found) == 1:
        return projects_found[0]
    
    # Si se encontraron cero o más de un proyecto, devolvemos None
    return None