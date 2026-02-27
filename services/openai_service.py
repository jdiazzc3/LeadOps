import io
import os
from typing import Optional
import aiofiles
import openai
from core.openai_config import client
from core.logging_config import logger

async def create_new_thread():
    try:
        
        return await client.beta.threads.create()
    
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error(f"Error en : create_new_thread {str(e)}")
        return None

async def cancel_run_by_thread_and_run(thread_id:str,run_id:str):
    try:
        
        await client.beta.threads.runs.cancel(
            thread_id=thread_id,
            run_id=run_id
        )
        
        return True
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error(f"Error en : cancel_run_by_thread_and_run {str(e)}")
        return None

    
async def create_run_in_thread(thread_id:str,assistant_id:str,instructions:str = openai.NOT_GIVEN):
    try:  
        return await client.beta.threads.runs.create(
            thread_id=thread_id,
            assistant_id=assistant_id,
            instructions=instructions,
        )
        
        
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error("Another non-200-range status code was received in create_run_in_thread")
        logger.error(f"Status code: {e.status_code}")
        logger.error(f"Response: {e.response}")
        logger.error(f"Error body: {e.body if hasattr(e, 'body') else 'No body'}")
        logger.error(f"Error message: {e.message if hasattr(e, 'message') else str(e)}")         

async def submit_tool_outputs_and_poll_in_run_by_thread (thread_id:str,run_id:str,tool_outputs):
    try:
        return await client.beta.threads.runs.submit_tool_outputs_and_poll(
                        thread_id=thread_id,
                        run_id=run_id,
                        tool_outputs=tool_outputs
                    )
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error("Another non-200-range status code was received in submit_tool_outputs_and_poll_in_run_by_thread")
        logger.error(e.status_code)
        logger.error(e.response)                  


async def retrive_run (thread_id:str,run_id:str):
    try:
        return await client.beta.threads.runs.retrieve(
            thread_id=thread_id,
            run_id=run_id
        ) 
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error("Another non-200-range status code was received in retrive_run")
        logger.error(e.status_code)
        logger.error(e.response)                   

async def add_message_user_in_thread (thread_id:str,message_user:str):
    try:
        await client.beta.threads.messages.create(
            thread_id=thread_id,
            role="user",
            content=message_user,
        )
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error("Another non-200-range status code was received in add_message_user_in_thread")
        logger.error(e.status_code)
        logger.error(e.response)                   
 
async def get_all_message_by_thread(thread_id:str):
    try:
        
        return await client.beta.threads.messages.list(thread_id=thread_id)
    
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error("Another non-200-range status code was received in get_all_message_by_thread")
        logger.error(e.status_code)
        logger.error(e.response)        
       
async def get_all_runs_by_thread(thread_id:str):
    try:
        
        return await client.beta.threads.runs.list(thread_id=thread_id, order="desc")
    
    except openai.APIConnectionError as e:
        logger.error("The server could not be reached")
        logger.error(e.__cause__)  # an underlying Exception, likely raised within httpx.
    except openai.RateLimitError as e:
        logger.error("A 429 status code was received; we should back off a bit.")
    except openai.APIStatusError as e:
        logger.error("Another non-200-range status code was received in get_all_runs_by_thread")
        logger.error(e.status_code)
        logger.error(e.response)        
    
async def transcribe_voice_message(audio_file_path:str) -> Optional[str]:

    try:
        transcription = None
        
        async with aiofiles.open(audio_file_path, 'rb') as f:
            file_content = await f.read()
            buffer = io.BytesIO(file_content)
            # Es fundamental asignar un nombre al buffer que incluya la extensión del archivo
            buffer.name = os.path.basename(audio_file_path)
            
            transcription = await client.audio.transcriptions.create(
                model="whisper-1",
                file=buffer,
                response_format="text"
            )
            
        if transcription:
            return transcription
            
        return transcription          
            
    except Exception as e:
        logger.error(f"Error en transcribe_voice_message: {e}")
        return None
    