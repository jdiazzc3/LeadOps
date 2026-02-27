# 🤖 LeadsOps Bot — Chatbot IA para Inmobiliarias

**Sistema conversacional inteligente** que automatiza la captación, calificación y agendamiento de leads inmobiliarios a través de WhatsApp, impulsado por OpenAI Assistants API.

---

## 📋 Tabla de Contenidos

- [Descripción General](#-descripción-general)
- [Arquitectura del Sistema](#-arquitectura-del-sistema)
- [Flujo de Conversación](#-flujo-de-conversación)
- [Modelo de Base de Datos](#-modelo-de-base-de-datos)
- [Tech Stack](#-tech-stack)
- [Estructura del Proyecto](#-estructura-del-proyecto)
- [Asistentes de IA](#-asistentes-de-ia)
- [Herramientas (Function Calling)](#-herramientas-function-calling)
- [Dashboard Administrativo](#-dashboard-administrativo)
- [Configuración y Despliegue](#-configuración-y-despliegue)
- [Variables de Entorno](#-variables-de-entorno)
- [API Endpoints](#-api-endpoints)

---

## 🎯 Descripción General

LeadsOps Bot conecta un número de WhatsApp Business con un sistema multi-agente de IA que:

1. **Recibe mensajes** de leads interesados en proyectos inmobiliarios vía WhatsApp
2. **Conversa naturalmente** respondiendo preguntas sobre el proyecto, precios, ubicación, etc.
3. **Extrae datos** automáticamente (nombre, email) de la conversación
4. **Califica leads** y descarta los que no son relevantes
5. **Agenda citas** (virtuales con Google Meet o presenciales) vía Cal.com
6. **Asigna asesores** comerciales usando round-robin
7. **Sincroniza** con el CRM (Pipedrive) si está configurado
8. **Provee un dashboard** administrativo con chatbot analítico powered by GPT-4o-mini

---

## 🏗️ Arquitectura del Sistema

```mermaid
graph TB
    subgraph "Canal de Entrada"
        WA["📱 WhatsApp Business API<br/>(Meta Cloud API)"]
    end

    subgraph "Exposición"
        NG["🌐 ngrok / DNS Público<br/>(Webhook HTTPS)"]
    end

    subgraph "Docker Compose"
        subgraph "bot_app — FastAPI + Gunicorn"
            MW["🔒 Webhook Verification<br/>& Message Router"]
            
            subgraph "OpenAI Assistants"
                LAURA["🤖 Laura<br/>Main Assistant<br/>(Atención al Lead)"]
                NOTO["📝 Dante<br/>Notes Assistant<br/>(Extracción de datos)"]
                VERA["🔍 Iris<br/>Discard Assistant<br/>(Clasificación de leads)"]
            end
            
            subgraph "Services Layer"
                PG_SVC["🐘 PostgreSQL Service"]
                CAL_SVC["📅 Cal.com Service"]
                CRM_SVC["📊 CRM Service<br/>(Pipedrive)"]
                WA_SVC["💬 WhatsApp Service"]
                OAI_SVC["🧠 OpenAI Service"]
            end
            
            subgraph "Dashboard — Jinja2 SSR"
                DASH["📊 Dashboard Pages"]
                CHAT["🤖 Analista IA<br/>(GPT-4o-mini)"]
                API_D["📡 REST API"]
            end
        end
        
        subgraph "bot_postgres — PostgreSQL 16"
            DB[("🗄️ Base de Datos<br/>conversations · asesores · tokens")]
        end
    end

    subgraph "APIs Externas"
        OPENAI["🧠 OpenAI API<br/>Assistants + Chat Completions"]
        CALCOM["📅 Cal.com API<br/>v1 Bookings / v2 Slots"]
        PIPE["📊 Pipedrive CRM"]
        GMEET["📹 Google Meet<br/>(via Cal.com)"]
    end

    WA -->|Webhook POST| NG
    NG -->|:8080/api/v1/bot| MW
    MW -->|Mensaje del usuario| LAURA
    LAURA -->|tool: schedule_appointment| CAL_SVC
    LAURA -->|tool: update_contact_email| PG_SVC
    LAURA -->|Delega notas| NOTO
    LAURA -->|Delega clasificación| VERA
    NOTO -->|tool: update_contact_*| CRM_SVC
    VERA -->|tool: discard_lead| PG_SVC

    
    CAL_SVC -->|REST| CALCOM
    CRM_SVC -->|REST| PIPE
    OAI_SVC -->|REST| OPENAI
    WA_SVC -->|REST| WA
    CALCOM -->|Genera| GMEET
    
    PG_SVC --> DB
    DASH --> DB
    CHAT -->|Chat Completions| OPENAI
    API_D --> DB
```

### Componentes Principales

| Componente | Tecnología | Descripción |
|---|---|---|
| **App Server** | FastAPI + Gunicorn (5 workers) | Servidor ASGI de alto rendimiento |
| **Base de Datos** | PostgreSQL 16 Alpine | Persistencia de conversaciones, asesores y tokens |
| **Infraestructura** | Docker Compose | Orquestación de servicios (app + postgres) |
| **IA Conversacional** | OpenAI Assistants API | 3 asistentes especializados (Laura, Dante, Iris) con function calling |
| **Agendamiento** | Cal.com API v1/v2 | Reservas + disponibilidad + Google Meet |
| **CRM** | Pipedrive API (opcional) | Gestión de contactos y deals |
| **Mensajería** | WhatsApp Business Cloud API | Canal de comunicación con leads |
| **Dashboard** | Jinja2 + CSS/JS (SSR) | Panel administrativo con chatbot analítico |

---

## 🔄 Flujo de Conversación

```mermaid
sequenceDiagram
    actor Lead as 📱 Lead (WhatsApp)
    participant WA as WhatsApp API
    participant Bot as FastAPI Server
    participant Laura as 🤖 Laura (Assistant)
    participant Dante as 📝 Dante (Notes)
    participant DB as 🗄️ PostgreSQL
    participant Cal as 📅 Cal.com

    Lead->>WA: "Hola, me interesa Jardines del Valle"
    WA->>Bot: Webhook POST /api/v1/bot
    Bot->>DB: Buscar/Crear conversación
    Bot->>Laura: Enviar mensaje al thread
    
    Laura-->>Laura: Procesa con contexto del proyecto
    Laura->>Dante: Delegar extracción de datos
    Dante->>DB: update nombre_lead, email
    Note over DB: data_complete = true ✅
    Dante-->>Laura: Datos extraídos
    
    Laura->>Bot: tool_call: update_contact_email
    Bot->>DB: UPDATE email + recalcular data_complete
    
    Lead->>Laura: "Quiero agendar virtual mañana 9am"
    Laura->>Bot: tool_call: schedule_appointment
    Bot->>DB: Asignar asesor (round-robin)
    Bot->>Cal: GET /v2/slots/available
    Cal-->>Bot: Slots disponibles
    Bot->>Cal: POST /v1/bookings
    Cal-->>Bot: Booking + Meet URL
    Bot->>DB: Guardar cita (fecha, hora, tipo, URL)
    Laura->>WA: "✅ Tu videollamada está confirmada 🎉"
    WA->>Lead: Mensaje con enlace de Google Meet
```

### Estados del Lead

| Estado | Descripción |
|---|---|
| `Jardines del Valle` | Lead nuevo, en conversación inicial |
| `Cita Agendada` | Tiene cita programada (virtual o presencial) |
| `Descartado` | Lead no relevante (clasificado por Vera) |

---

## 🗄️ Modelo de Base de Datos

```mermaid
erDiagram
    conversations {
        SERIAL id PK
        VARCHAR wa_id "Número WhatsApp"
        VARCHAR thread_id "Thread OpenAI (Laura)"
        VARCHAR noto_thread_id "Thread OpenAI (Noto)"
        VARCHAR vera_thread_id "Thread OpenAI (Vera)"
        VARCHAR constructora_id "Identificador del bot"
        VARCHAR proyecto "Proyecto inmobiliario"
        VARCHAR estado_lead "Estado actual del lead"
        VARCHAR nombre_lead "Nombre del contacto"
        VARCHAR email "Email del contacto"
        BOOLEAN data_complete "Nombre + Email completos"
        INTEGER asesor_id FK "Asesor asignado"
        DATE appointment_date "Fecha de la cita"
        VARCHAR appointment_time "Hora (HH:MM)"
        VARCHAR appointment_type "virtual / presencial"
        TEXT appointment_meet_url "URL de Google Meet"
        VARCHAR crm "Tipo de CRM"
        VARCHAR crm_contact_id "ID del contacto en CRM"
        VARCHAR crm_deal_id "ID del deal en CRM"
        BOOLEAN is_locked "Bloqueo de concurrencia"
        TIMESTAMPTZ timestamp_created_at "Fecha de creación"
        TIMESTAMPTZ timestamp_last_message "Último mensaje"
    }

    asesores {
        SERIAL id PK
        VARCHAR nombre "Nombre del asesor"
        BOOLEAN activo "Disponible para asignación"
        VARCHAR constructora_id "Bot al que pertenece"
        INTEGER cantidad_conversaciones "Counter round-robin"
        TEXT calcom_api_key "API Key de Cal.com"
        INTEGER calcom_user_id "User ID en Cal.com"
        INTEGER calcom_event_type_id "Event presencial"
        INTEGER calcom_virtual_event_type_id "Event virtual"
    }

    tokens {
        SERIAL id PK
        VARCHAR nombre UK "Nombre del token"
        TEXT valor "Valor del token"
    }

    conversations }o--|| asesores : "asesor_id"
```

### Lógica de `data_complete`

Se recalcula automáticamente cuando se actualiza `nombre_lead` o `email`:

```python
data_complete = bool(nombre_lead) and bool(email)
```

---

## 🛠️ Tech Stack

| Categoría | Tecnología | Versión |
|---|---|---|
| **Runtime** | Python | 3.12 |
| **Framework** | FastAPI | 0.115.8 |
| **ASGI Server** | Gunicorn + Uvicorn | 23.0.0 |
| **Database** | PostgreSQL | 16 Alpine |
| **DB Driver** | asyncpg | 0.30.0 |
| **HTTP Client** | httpx | 0.28.1 |
| **AI** | OpenAI (Assistants API) | 1.63.2 |
| **Templates** | Jinja2 | 3.1.5 |
| **Validation** | Pydantic | 2.10.6 |
| **Containers** | Docker Compose | - |

---

## 📁 Estructura del Proyecto

```
Chatbot-IA/
├── main.py                          # Entry point — FastAPI app + lifespan
├── Dockerfile                       # Python 3.12-slim + gunicorn
├── docker-compose.yml               # app + postgres services
├── init.sql                         # DDL: conversations, asesores, tokens
├── requirements.txt                 # Dependencias Python
├── .env                             # Variables de entorno (no versionado)
│
├── api/
│   ├── controller/
│   │   └── whatsapp_controller.py   # Lógica de procesamiento de webhooks
│   └── routers/
│       ├── bot_router.py            # POST /api/v1/bot — Webhook WhatsApp
│       ├── conversation_router.py   # Endpoints de gestión de conversaciones
│       └── dashboard_router.py      # Dashboard pages + API + Analista IA
│
├── core/
│   ├── config.py                    # Settings con pydantic-settings (.env)
│   ├── db_config.py                 # Pool asyncpg (init/close)
│   ├── logging_config.py            # Configuración de logging
│   ├── openai_config.py             # Cliente OpenAI + Assistants
│   └── security_config.py           # Verificación de tokens
│
├── models/
│   └── models.py                    # ConversationModel, PersonModel, DealModel
│
├── schemas/
│   └── schema_response.py           # Schemas de respuesta API
│
├── services/
│   ├── cal_service.py               # 📅 Cal.com: bookings, availability, config
│   ├── crm_service.py               # 📊 Pipedrive: persons, deals, activities
│   ├── message_senders_service.py   # 💬 Envío de mensajes WhatsApp
│   ├── openai_service.py            # 🧠 CRUD threads, runs, messages
│   ├── postgres_service.py          # 🐘 CRUD conversations, asesores
│   └── whatsapp_service.py          # 📱 Parseo de webhooks Meta
│
├── utils/
│   ├── openai_util.py               # 🤖 Orquestador principal: handle_user_message
│   ├── conversation_util.py         # Utilidades de conversación
│   ├── postgres_util.py             # Helpers de PostgreSQL
│   ├── prompts_util.py              # Carga de prompts desde archivos
│   ├── project_detectors.py         # Detección de proyecto por mensaje
│   ├── system_util.py               # Utilidades del sistema
│   ├── whatsapp_formatter.py        # Formateo de mensajes WhatsApp
│   └── whatsapp_util.py             # Procesamiento de mensajes entrantes
│
├── assets/
│   ├── main/
│   │   └── main_prompt.txt          # Prompt principal de Laura (instrucciones)
│   └── prompts/
│       └── Jardines del Valle.txt   # Contexto específico del proyecto
│
├── templates/
│   └── dashboard/
│       ├── base.html                # Layout base (sidebar + chatbot widget)
│       ├── home.html                # Página principal — KPIs
│       ├── conversations.html       # Lista de conversaciones + filtros
│       ├── conversation_detail.html # Detalle: info del lead + chat completo
│       └── asesores.html            # Gestión de asesores
│
└── static/
    ├── css/
    │   ├── dashboard.css            # Estilos del dashboard
    │   └── chatbot-widget.css       # Widget del Analista IA
    └── js/
        ├── dashboard.js             # Toggle sidebar mobile
        └── chatbot-widget.js        # Chat widget con GPT-4o-mini
```

---

## 🤖 Asistentes de IA

El sistema usa **3 asistentes de OpenAI** que trabajan en conjunto:


### Laura — Asistente Principal
- **Rol**: Atención directa al lead por WhatsApp
- **Personalidad**: Directa, amable, mensajes cortos y claros
- **Capacidades**: Responder sobre el proyecto, recopilar datos, agendar citas
- **Tools**: `schedule_appointment`, `check_availability`, `update_contact_email`, `reschedule_or_cancel`

### Dante — Asistente de Notas
- **Rol**: Extraer datos estructurados de la conversación en segundo plano
- **Capacidades**: Detectar nombre, email, teléfono y actualizar CRM + DB
- **Tools**: `update_contact_email`, `update_contact_name`

### Iris — Asistente de Clasificación
- **Rol**: Evaluar si un lead es relevante o debe descartarse
- **Capacidades**: Analizar intención del usuario y clasificar
- **Tools**: `discard_lead`

---

## 🔧 Herramientas (Function Calling)

| Herramienta | Asistente | Descripción |
|---|---|---|
| `schedule_appointment` | Laura | Agenda cita virtual/presencial vía Cal.com |
| `check_availability` | Laura | Consulta disponibilidad del asesor |
| `update_contact_email` | Laura, Dante | Persiste email en DB + CRM |
| `update_contact_name` | Dante | Persiste nombre en DB + CRM |
| `reschedule_or_cancel` | Laura | Reagenda o cancela citas existentes |
| `discard_lead` | Iris | Marca lead como descartado |

---

## 📊 Dashboard Administrativo

Accesible en `http://localhost:8080/dashboard`

### Páginas

| Ruta | Descripción |
|---|---|
| `/dashboard` | KPIs principales: total conversaciones, activas hoy, con cita, asesores |
| `/dashboard/conversations` | Lista de leads con filtros (estado, proyecto, constructora) |
| `/dashboard/conversation/{thread_id}` | Detalle del lead: info + historial de chat completo |
| `/dashboard/asesores` | Lista de asesores con métricas y configuración Cal.com |

### Analista IA (Widget)

Chatbot flotante en todas las páginas del dashboard, powered by **GPT-4o-mini**. Consulta datos en tiempo real de la DB y responde preguntas como:

- *"¿Cuántos leads hay con cita agendada?"*
- *"¿Para cuándo está la cita de Juan Manuel?"*
- *"¿Cuál es la tasa de conversión?"*
- *"Resumen de actividad de hoy"*

---

## 🚀 Configuración y Despliegue

### Prerrequisitos

- Docker y Docker Compose
- Cuenta de WhatsApp Business API (Meta)
- API Key de OpenAI con acceso a Assistants
- Cuenta de Cal.com con API Key
- (Opcional) Cuenta de Pipedrive

### Instalación

```bash
# 1. Clonar el repositorio
git clone <repo-url>
cd Chatbot-IA

# 2. Configurar variables de entorno
cp .env.example .env
# Editar .env con tus credenciales

# 3. Levantar servicios
docker compose up -d --build

# 4. Verificar que está activo
curl http://localhost:8080/
# → {"message": "[activo] - BOT_CHATBOT_IA"}

# 5. Configurar webhook de WhatsApp
# Apuntar a: https://<tu-dominio>/api/v1/bot
```

### Estructura Docker

```yaml
services:
  postgres:    # PostgreSQL 16 — puerto 5432
    image: postgres:16-alpine
    volumes:
      - postgres_data:/var/lib/postgresql/data
      - ./init.sql:/docker-entrypoint-initdb.d/init.sql

  app:         # FastAPI — puerto 8080
    build: .
    depends_on:
      postgres: { condition: service_healthy }
```

---

## 🔑 Variables de Entorno

| Variable | Descripción | Requerida |
|---|---|---|
| `ENV` | Entorno (dev/prod) | ✅ |
| `CONSTRUCTORA_ID` | Identificador del bot (ej: `LEADSOPS_BOT`) | ✅ |
| `VERSION` | Versión de la API de WhatsApp | ✅ |
| `PHONE_NUMBER_ID` | ID del número de WhatsApp | ✅ |
| `ACCESS_TOKEN` | Token de acceso de Meta | ✅ |
| `APP_ID` | App ID de Meta | ✅ |
| `VERIFY_TOKEN` | Token de verificación del webhook | ✅ |
| `OPENAI_API_KEY` | API Key de OpenAI | ✅ |
| `ASSISTANT_ID` | ID del asistente Laura | ✅ |
| `NOT_ASSISTANT_ID` | ID del asistente Dante | ✅ |
| `DISCART_ASSISTANT_ID` | ID del asistente Iris | ✅ |
| `PSQL_USER` | Usuario PostgreSQL | ✅ |
| `PSQL_PASSWORD` | Contraseña PostgreSQL | ✅ |
| `PSQL_HOST` | Host PostgreSQL | ✅ |
| `PSQL_PORT` | Puerto PostgreSQL | ✅ |
| `PSQL_DATABASE` | Nombre de la base de datos | ✅ |
| `PSQL_MIN_CONNECTIONS` | Conexiones mínimas del pool | ✅ |
| `PSQL_MAX_CONNECTIONS` | Conexiones máximas del pool | ✅ |
| `CRM_BRIDGE_URL` | URL del servicio CRM Bridge | ✅ |
| `PIPEDRIVE_API_TOKEN` | Token de Pipedrive | ⚡ Opcional |

---

## 📡 API Endpoints

### Bot (WhatsApp Webhook)
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/v1/bot` | Verificación del webhook (Meta) |
| `POST` | `/api/v1/bot` | Recepción de mensajes de WhatsApp |

### Dashboard Pages
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/dashboard` | Página principal con KPIs |
| `GET` | `/dashboard/conversations` | Lista de conversaciones |
| `GET` | `/dashboard/conversation/{thread_id}` | Detalle de conversación |
| `GET` | `/dashboard/asesores` | Lista de asesores |

### Dashboard API
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/api/v1/dashboard/stats` | Estadísticas generales |
| `GET` | `/api/v1/dashboard/conversations` | Lista paginated de conversaciones |
| `GET` | `/api/v1/dashboard/conversations/{thread_id}/messages` | Mensajes del thread |
| `GET` | `/api/v1/dashboard/lead-status` | Distribución de estados |
| `GET` | `/api/v1/dashboard/asesores` | Lista de asesores |
| `GET` | `/api/v1/dashboard/filter-options` | Opciones para filtros |
| `POST` | `/api/v1/dashboard/chat` | Analista IA (chatbot) |

### Health
| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/` | Health check del servicio |

---

## 📄 Licencia

Proyecto privado — Todos los derechos reservados.
