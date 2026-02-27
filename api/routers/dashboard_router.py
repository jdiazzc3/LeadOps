"""
Dashboard Router - Rutas de páginas y API endpoints para el dashboard.
"""
import re
import json
from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from typing import Optional
from datetime import datetime, date, timezone, timedelta
from pydantic import BaseModel

from core.db_config import get_db_connection, close_db_connection
from core.openai_config import client as openai_client
from core.config import settings
from core.logging_config import logger

router = APIRouter()
templates = Jinja2Templates(directory="templates")

# ──────────────────────────────────────
#  Helpers
# ──────────────────────────────────────

def _row_to_dict(row):
    """Convierte un asyncpg.Record a dict."""
    return dict(row) if row else {}


def _rows_to_list(rows):
    """Convierte una lista de asyncpg.Record a lista de dicts."""
    return [dict(r) for r in rows] if rows else []


def _serialize(obj):
    """Serializa valores para JSON (timestamps, etc.)."""
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize(v) for v in obj]
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, date):
        return obj.isoformat()
    return obj


# ──────────────────────────────────────
#  PAGE ROUTES
# ──────────────────────────────────────

@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard_home(request: Request):
    """Página principal del dashboard."""
    return templates.TemplateResponse("dashboard/home.html", {
        "request": request,
        "active_page": "dashboard",
        "constructora_name": getattr(settings, "CONSTRUCTORA_ID", "Bot"),
        "environment": getattr(settings, "ENVIRONMENT", "dev"),
    })


@router.get("/dashboard/conversations", response_class=HTMLResponse)
async def dashboard_conversations_page(request: Request):
    """Página de listado de conversaciones."""
    return templates.TemplateResponse("dashboard/conversations.html", {
        "request": request,
        "active_page": "conversations",
        "constructora_name": getattr(settings, "CONSTRUCTORA_ID", "Bot"),
        "environment": getattr(settings, "ENVIRONMENT", "dev"),
    })


@router.get("/dashboard/conversation/{thread_id}", response_class=HTMLResponse)
async def dashboard_conversation_detail(request: Request, thread_id: str):
    """Página de detalle de una conversación."""
    conn = None
    try:
        conn = await get_db_connection()
        row = await conn.fetchrow(
            "SELECT * FROM conversations WHERE thread_id = $1", thread_id
        )
        conversation = _serialize(_row_to_dict(row)) if row else {}
    except Exception as e:
        logger.error(f"❌ Error al obtener conversación: {e}")
        conversation = {}
    finally:
        if conn:
            await close_db_connection(conn)

    return templates.TemplateResponse("dashboard/conversation_detail.html", {
        "request": request,
        "active_page": "conversations",
        "constructora_name": getattr(settings, "CONSTRUCTORA_ID", "Bot"),
        "environment": getattr(settings, "ENVIRONMENT", "dev"),
        "conversation": conversation,
    })


@router.get("/dashboard/pipeline", response_class=HTMLResponse)
async def dashboard_pipeline_page(request: Request):
    """Página de pipeline / kanban."""
    return templates.TemplateResponse("dashboard/pipeline.html", {
        "request": request,
        "active_page": "pipeline",
        "constructora_name": getattr(settings, "CONSTRUCTORA_ID", "Bot"),
        "environment": getattr(settings, "ENVIRONMENT", "dev"),
    })


@router.get("/dashboard/asesores", response_class=HTMLResponse)
async def dashboard_asesores_page(request: Request):
    """Página de asesores."""
    return templates.TemplateResponse("dashboard/asesores.html", {
        "request": request,
        "active_page": "asesores",
        "constructora_name": getattr(settings, "CONSTRUCTORA_ID", "Bot"),
        "environment": getattr(settings, "ENVIRONMENT", "dev"),
    })


# ──────────────────────────────────────
#  API ENDPOINTS
# ──────────────────────────────────────

@router.get("/api/v1/dashboard/stats")
async def api_stats():
    """Estadísticas generales del dashboard."""
    conn = None
    try:
        conn = await get_db_connection()

        total = await conn.fetchval("SELECT COUNT(*) FROM conversations")

        # Activas hoy: último mensaje en las últimas 24h
        now_utc = datetime.now(timezone.utc)
        yesterday = now_utc - timedelta(hours=24)
        active_today = await conn.fetchval(
            "SELECT COUNT(*) FROM conversations WHERE timestamp_last_message >= $1",
            yesterday
        )

        with_appointment = await conn.fetchval(
            "SELECT COUNT(*) FROM conversations WHERE estado_lead ILIKE '%cita%' OR estado_lead ILIKE '%agend%'"
        )

        total_asesores = await conn.fetchval("SELECT COUNT(*) FROM asesores")

        return {
            "total_conversations": total or 0,
            "active_today": active_today or 0,
            "with_appointment": with_appointment or 0,
            "total_asesores": total_asesores or 0,
        }
    except Exception as e:
        logger.error(f"❌ Error en stats: {e}")
        return {"total_conversations": 0, "active_today": 0, "with_appointment": 0, "total_asesores": 0}
    finally:
        if conn:
            await close_db_connection(conn)


@router.get("/api/v1/dashboard/conversations")
async def api_conversations(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    search: Optional[str] = None,
    estado_lead: Optional[str] = None,
    proyecto: Optional[str] = None,
    constructora_id: Optional[str] = None,
    sort_by: str = Query("timestamp_last_message"),
    sort_dir: str = Query("desc"),
):
    """Lista de conversaciones con filtros, búsqueda y paginación."""
    conn = None
    try:
        conn = await get_db_connection()

        # Allowed sort fields to prevent SQL injection
        allowed_sorts = {
            "nombre_lead", "timestamp_last_message", "estado_lead",
            "timestamp_created_at", "wa_id", "proyecto"
        }
        if sort_by not in allowed_sorts:
            sort_by = "timestamp_last_message"
        sort_dir = "ASC" if sort_dir.lower() == "asc" else "DESC"

        # Build WHERE clauses
        conditions = []
        params = []
        param_idx = 1

        if search:
            conditions.append(
                f"(nombre_lead ILIKE ${param_idx} OR wa_id ILIKE ${param_idx})"
            )
            params.append(f"%{search}%")
            param_idx += 1

        if estado_lead:
            conditions.append(f"estado_lead ILIKE ${param_idx}")
            params.append(f"%{estado_lead}%")
            param_idx += 1

        if proyecto:
            conditions.append(f"proyecto ILIKE ${param_idx}")
            params.append(f"%{proyecto}%")
            param_idx += 1

        if constructora_id:
            conditions.append(f"constructora_id = ${param_idx}")
            params.append(constructora_id)
            param_idx += 1

        where = "WHERE " + " AND ".join(conditions) if conditions else ""

        # Count total
        count_q = f"SELECT COUNT(*) FROM conversations {where}"
        total = await conn.fetchval(count_q, *params)

        # Fetch rows
        query = f"""
            SELECT id, wa_id, thread_id, constructora_id, estado, proyecto,
                   estado_lead, nombre_lead, data_complete, email, asesor_id,
                   timestamp_created_at, timestamp_last_message, crm, crm_contact_id, crm_deal_id,
                   CASE WHEN notas_asesor IS NOT NULL AND notas_asesor != '' THEN true ELSE false END as tiene_notas,
                   CASE WHEN motivo_descarte IS NOT NULL THEN true ELSE false END as tiene_descarte,
                   motivo_descarte
            FROM conversations
            {where}
            ORDER BY {sort_by} {sort_dir} NULLS LAST
            LIMIT ${param_idx} OFFSET ${param_idx + 1}
        """
        params.extend([limit, offset])

        rows = await conn.fetch(query, *params)

        return {
            "items": _serialize(_rows_to_list(rows)),
            "total": total or 0,
        }
    except Exception as e:
        logger.error(f"❌ Error en conversations API: {e}")
        return {"items": [], "total": 0}
    finally:
        if conn:
            await close_db_connection(conn)


@router.get("/api/v1/dashboard/conversations/{thread_id}/messages")
async def api_conversation_messages(thread_id: str):
    """Obtiene los mensajes de un thread de OpenAI."""
    try:
        all_messages = []
        after = None
        limit = 100

        while True:
            kwargs = {"thread_id": thread_id, "limit": limit}
            if after:
                kwargs["after"] = after

            response = await openai_client.beta.threads.messages.list(**kwargs)
            fetched = response.data
            all_messages.extend(fetched)

            if not getattr(response, "has_more", False):
                break
            after = fetched[-1].id if fetched else None

        # Sort chronologically
        all_messages.sort(key=lambda m: m.created_at)

        result = []
        for msg in all_messages:
            text = ""
            if msg.content:
                texts = [
                    block.text.value.strip()
                    for block in msg.content
                    if block.type == "text"
                ]
                text = "\n".join(texts) if texts else "[Sin contenido]"
            
            # Clean OpenAI bracket annotations
            text = re.sub(r"\【.*?\】", "", text).strip()
            # Convert markdown bold
            text = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', text)
            text = re.sub(r'\*(.*?)\*', r'<b>\1</b>', text)

            # Format timestamp
            dt = datetime.fromtimestamp(msg.created_at, tz=timezone.utc)
            dt_col = dt.astimezone(timezone(timedelta(hours=-5)))
            ts = dt_col.strftime("%d/%m/%Y %I:%M %p")

            result.append({
                "role": msg.role,
                "text": text,
                "timestamp": ts,
            })

        return result
    except Exception as e:
        logger.error(f"❌ Error al obtener mensajes del thread {thread_id}: {e}")
        return []


@router.get("/api/v1/dashboard/lead-status")
async def api_lead_status():
    """Distribución de leads por estado."""
    conn = None
    try:
        conn = await get_db_connection()
        rows = await conn.fetch("""
            SELECT estado_lead, COUNT(*) as count
            FROM conversations
            GROUP BY estado_lead
            ORDER BY count DESC
        """)
        return _serialize(_rows_to_list(rows))
    except Exception as e:
        logger.error(f"❌ Error en lead-status: {e}")
        return []
    finally:
        if conn:
            await close_db_connection(conn)


@router.get("/api/v1/dashboard/asesores")
async def api_asesores():
    """Lista de asesores."""
    conn = None
    try:
        conn = await get_db_connection()
        rows = await conn.fetch("""
            SELECT id, crm_id, activo, constructora_id, cantidad_conversaciones,
                   nombre, calcom_api_key, calcom_user_id, calcom_event_type_id, calcom_virtual_event_type_id
            FROM asesores
            ORDER BY activo DESC, nombre ASC
        """)
        return _serialize(_rows_to_list(rows))
    except Exception as e:
        logger.error(f"❌ Error en asesores API: {e}")
        return []
    finally:
        if conn:
            await close_db_connection(conn)


class StageUpdate(BaseModel):
    estado_lead: str


@router.put("/api/v1/dashboard/conversations/{conversation_id}/stage")
async def api_update_conversation_stage(conversation_id: int, body: StageUpdate):
    """Actualizar el estado/etapa de un lead en el pipeline."""
    conn = None
    try:
        conn = await get_db_connection()
        await conn.execute(
            "UPDATE conversations SET estado_lead = $1 WHERE id = $2",
            body.estado_lead, conversation_id
        )
        return {"ok": True, "estado_lead": body.estado_lead}
    except Exception as e:
        logger.error(f"❌ Error actualizando stage: {e}")
        return {"ok": False, "error": str(e)}
    finally:
        if conn:
            await close_db_connection(conn)


@router.get("/api/v1/dashboard/filter-options")
async def api_filter_options():
    """Opciones dinámicas para los filtros."""
    conn = None
    try:
        conn = await get_db_connection()
        
        proyectos = await conn.fetch(
            "SELECT DISTINCT proyecto FROM conversations WHERE proyecto IS NOT NULL ORDER BY proyecto"
        )
        constructoras = await conn.fetch(
            "SELECT DISTINCT constructora_id FROM conversations WHERE constructora_id IS NOT NULL ORDER BY constructora_id"
        )
        
        return {
            "proyectos": [r["proyecto"] for r in proyectos],
            "constructoras": [r["constructora_id"] for r in constructoras],
        }
    except Exception as e:
        logger.error(f"❌ Error en filter-options: {e}")
        return {"proyectos": [], "constructoras": []}
    finally:
        if conn:
            await close_db_connection(conn)


# ──────────────────────────────────────
#  ANALYTICS CHATBOT
# ──────────────────────────────────────

class ChatRequest(BaseModel):
    message: str
    history: list = []


async def _gather_db_context() -> str:
    """Recopila todo el contexto de la DB para el chatbot analítico."""
    conn = None
    try:
        conn = await get_db_connection()

        # 1. Stats generales
        total_conversations = await conn.fetchval("SELECT COUNT(*) FROM conversations")
        now_utc = datetime.now(timezone.utc)
        yesterday = now_utc - timedelta(hours=24)
        active_24h = await conn.fetchval(
            "SELECT COUNT(*) FROM conversations WHERE timestamp_last_message >= $1", yesterday
        )
        with_appointment = await conn.fetchval(
            "SELECT COUNT(*) FROM conversations WHERE estado_lead ILIKE '%cita%' OR estado_lead ILIKE '%agend%'"
        )
        with_email = await conn.fetchval(
            "SELECT COUNT(*) FROM conversations WHERE email IS NOT NULL AND email != ''"
        )
        discarded = await conn.fetchval(
            "SELECT COUNT(*) FROM conversations WHERE estado_lead ILIKE '%descartado%' OR motivo_descarte IS NOT NULL"
        )
        with_notes = await conn.fetchval(
            "SELECT COUNT(*) FROM conversations WHERE notas_asesor IS NOT NULL AND notas_asesor != ''"
        )
        total_asesores = await conn.fetchval("SELECT COUNT(*) FROM asesores")

        # 2. Distribución de estados
        estados = await conn.fetch("""
            SELECT COALESCE(estado_lead, 'Sin estado') as estado, COUNT(*) as cantidad
            FROM conversations GROUP BY estado_lead ORDER BY cantidad DESC
        """)
        estados_text = "\n".join([f"  - {r['estado']}: {r['cantidad']}" for r in estados]) if estados else "  Sin datos"

        # 3. Distribución de proyectos
        proyectos = await conn.fetch("""
            SELECT COALESCE(proyecto, 'Sin proyecto') as proyecto, COUNT(*) as cantidad
            FROM conversations GROUP BY proyecto ORDER BY cantidad DESC
        """)
        proyectos_text = "\n".join([f"  - {r['proyecto']}: {r['cantidad']}" for r in proyectos]) if proyectos else "  Sin datos"

        # 4. Asesores con detalle
        asesores = await conn.fetch("""
            SELECT id, nombre, activo, cantidad_conversaciones,
                   CASE WHEN calcom_api_key IS NOT NULL THEN true ELSE false END as tiene_calcom
            FROM asesores ORDER BY nombre
        """)
        asesores_text = ""
        for a in asesores:
            status = "Activo" if a['activo'] else "Inactivo"
            calcom = "Sí" if a['tiene_calcom'] else "No"
            asesores_text += f"  - {a['nombre']} (ID: {a['id']}) | {status} | Conversaciones: {a['cantidad_conversaciones']} | Cal.com: {calcom}\n"
        if not asesores_text:
            asesores_text = "  Sin asesores registrados"

        # 5. Todas las conversaciones con detalle
        conversations = await conn.fetch("""
            SELECT id, wa_id, nombre_lead, email, proyecto, estado, estado_lead,
                   asesor_id, data_complete, timestamp_created_at, timestamp_last_message,
                   crm_deal_id, crm_contact_id,
                   appointment_date, appointment_time, appointment_type, appointment_meet_url,
                   notas_asesor, motivo_descarte
            FROM conversations
            ORDER BY timestamp_last_message DESC NULLS LAST
            LIMIT 50
        """)
        conversations_text = ""
        for c in conversations:
            name = c['nombre_lead'] or 'Sin nombre'
            email = c['email'] or 'Sin email'
            proj = c['proyecto'] or 'Sin proyecto'
            estado = c['estado_lead'] or 'Sin estado'
            asesor = c['asesor_id'] or 'Sin asignar'
            data = c['data_complete'] or False
            wa = c['wa_id'] or ''
            created = c['timestamp_created_at'].strftime("%d/%m/%Y %H:%M") if c['timestamp_created_at'] else 'N/A'
            last_msg = c['timestamp_last_message'].strftime("%d/%m/%Y %H:%M") if c['timestamp_last_message'] else 'N/A'
            crm_deal = c['crm_deal_id'] or 'Sin CRM'
            appt_date = str(c['appointment_date']) if c['appointment_date'] else None
            appt_time = c['appointment_time'] or None
            appt_type = c['appointment_type'] or None
            appt_url = c['appointment_meet_url'] or None
            appt_info = ""
            if appt_date:
                appt_info = f" | CITA: {appt_date} {appt_time} ({appt_type})"
                if appt_url:
                    appt_info += f" Meet: {appt_url}"
            notes_info = ""
            if c['notas_asesor']:
                # Solo mostrar las últimas 2 notas para no saturar el contexto
                notes_lines = [l.strip() for l in c['notas_asesor'].strip().split('\n') if l.strip()]
                last_notes = notes_lines[-2:] if len(notes_lines) > 2 else notes_lines
                notes_info = " | NOTAS: " + " // ".join(last_notes)
            discard_info = ""
            if c['motivo_descarte']:
                discard_info = f" | DESCARTE: {c['motivo_descarte']}"
            conversations_text += (
                f"  - [{c['id']}] {name} | WA: {wa} | Email: {email} | "
                f"Proyecto: {proj} | Estado: {estado} | Asesor ID: {asesor} | "
                f"Data completa: {data} | CRM Deal: {crm_deal} | "
                f"Creado: {created} | Último msg: {last_msg}{appt_info}{discard_info}{notes_info}\n"
            )
        if not conversations_text:
            conversations_text = "  Sin conversaciones"

        # 6b. Citas agendadas (detalle)
        appointments = await conn.fetch("""
            SELECT c.nombre_lead, c.wa_id, c.email, c.appointment_date, c.appointment_time,
                   c.appointment_type, c.appointment_meet_url, c.proyecto,
                   a.nombre as asesor_nombre
            FROM conversations c
            LEFT JOIN asesores a ON c.asesor_id = a.id
            WHERE c.appointment_date IS NOT NULL
            ORDER BY c.appointment_date ASC, c.appointment_time ASC
        """)
        appointments_text = ""
        for ap in appointments:
            name = ap['nombre_lead'] or 'Sin nombre'
            date = str(ap['appointment_date'])
            time = ap['appointment_time'] or 'Sin hora'
            tipo = ap['appointment_type'] or 'Sin tipo'
            asesor = ap['asesor_nombre'] or 'Sin asesor'
            email = ap['email'] or 'Sin email'
            meet = ap['appointment_meet_url'] or ''
            proj = ap['proyecto'] or 'N/A'
            meet_info = f" | Meet: {meet}" if meet else ""
            appointments_text += f"  - {name} | {date} {time} | {tipo} | Asesor: {asesor} | Email: {email} | Proyecto: {proj}{meet_info}\n"
        if not appointments_text:
            appointments_text = "  Sin citas agendadas"

        # 6. Conversaciones recientes (últimas 24h)
        recent = await conn.fetch("""
            SELECT nombre_lead, estado_lead, proyecto
            FROM conversations
            WHERE timestamp_last_message >= $1
            ORDER BY timestamp_last_message DESC
        """, yesterday)
        recent_text = "\n".join([
            f"  - {r['nombre_lead'] or 'Sin nombre'}: {r['estado_lead'] or 'Sin estado'} ({r['proyecto'] or 'N/A'})"
            for r in recent
        ]) if recent else "  Sin actividad reciente"

        context = f"""=== DATOS DE LA BASE DE DATOS (actualizado: {now_utc.strftime('%d/%m/%Y %H:%M UTC')}) ===

📊 MÉTRICAS GENERALES:
  - Total de conversaciones: {total_conversations}
  - Activas últimas 24h: {active_24h}
  - Con cita agendada: {with_appointment}
  - Con email registrado: {with_email}
  - Total de asesores: {total_asesores}
  - Tasa de email: {round(with_email/total_conversations*100, 1) if total_conversations else 0}%
  - Tasa de citas: {round(with_appointment/total_conversations*100, 1) if total_conversations else 0}%
  - Leads descartados (Iris): {discarded}
  - Leads con notas de asesor (Dante): {with_notes}

📈 DISTRIBUCIÓN POR ESTADO:
{estados_text}

🏗️ DISTRIBUCIÓN POR PROYECTO:
{proyectos_text}

👥 ASESORES:
{asesores_text}

💬 CONVERSACIONES (últimas 50):
{conversations_text}

� CITAS AGENDADAS (detalle completo):
{appointments_text}

�🕐 ACTIVIDAD RECIENTE (últimas 24h):
{recent_text}

🏢 CONSTRUCTORA: {settings.CONSTRUCTORA_ID}
"""
        return context

    except Exception as e:
        logger.error(f"❌ Error recopilando contexto DB para chatbot: {e}")
        return f"Error al obtener datos: {str(e)}"
    finally:
        if conn:
            await close_db_connection(conn)


ANALYTICS_SYSTEM_PROMPT = """Eres un asistente analítico inteligente del dashboard de Bot CRM. Tu nombre es "Analista IA".

Tu rol es ayudar al equipo de ventas y gerencia a entender sus datos, responder preguntas sobre clientes, métricas, rendimiento de asesores, y hacer análisis predictivo sobre el pipeline de ventas.

CAPACIDADES:
- Analizar conversaciones y estado de leads
- Identificar clientes potenciales y priorizarlos
- Calcular métricas y porcentajes (tasa de conversión, engagement, etc.)
- Comparar rendimiento de asesores
- Detectar tendencias y patrones
- Sugerir acciones para mejorar resultados
- Responder preguntas específicas sobre cualquier lead o asesor

REGLAS:
- Responde SIEMPRE en español
- Usa datos concretos con números. No inventes datos que no estén en el contexto
- Sé directo y conciso pero completo
- Usa formato markdown para mejor legibilidad (negritas, listas, etc.)
- Si te preguntan algo que no puedes determinar con los datos disponibles, dilo claramente
- Para priorización de leads, considera: tiene email ✅, tiene cita ✅, actividad reciente ✅, data completa ✅
- Cuando hables de porcentajes, calcula sobre el total real de datos

FORMATO:
- Usa **negritas** para resaltar datos clave
- Usa listas con • para enumerar
- Usa emojis moderadamente para claridad visual
- Mantén respuestas entre 100-300 palabras salvo que pidan más detalle
"""


@router.post("/api/v1/dashboard/chat")
async def api_dashboard_chat(req: ChatRequest):
    """Chatbot analítico con acceso a la base de datos."""
    try:
        # Recopilar contexto fresco de la DB
        db_context = await _gather_db_context()

        # Construir mensajes para OpenAI
        messages = [
            {"role": "system", "content": ANALYTICS_SYSTEM_PROMPT},
            {"role": "system", "content": db_context},
        ]

        # Agregar historial de conversación (últimos 10 mensajes)
        for msg in req.history[-10:]:
            messages.append({
                "role": msg.get("role", "user"),
                "content": msg.get("content", "")
            })

        # Agregar mensaje actual
        messages.append({"role": "user", "content": req.message})

        # Llamar a OpenAI
        response = await openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            temperature=0.3,
            max_tokens=1000,
        )

        answer = response.choices[0].message.content
        return {"response": answer}

    except Exception as e:
        logger.error(f"❌ Error en dashboard chat: {e}")
        return {"response": f"Error procesando la consulta: {str(e)}"}