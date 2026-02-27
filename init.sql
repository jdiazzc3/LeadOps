-- ============================================
-- Script de inicialización de la base de datos
-- Bot Chatbot IA
-- ============================================

-- Tabla de conversaciones
CREATE TABLE IF NOT EXISTS conversations (
    id SERIAL PRIMARY KEY,
    wa_id VARCHAR(50),
    assistant_id VARCHAR(255),
    thread_id VARCHAR(255),
    constructora_id VARCHAR(100),
    estado VARCHAR(100),
    timestamp_last_message TIMESTAMPTZ,
    crm VARCHAR(50),
    crm_contact_id VARCHAR(100),
    crm_deal_id VARCHAR(100),
    timestamp_created_at TIMESTAMPTZ DEFAULT NOW(),
    noto_thread_id VARCHAR(255),
    vera_thread_id VARCHAR(255),
    proyecto VARCHAR(255),
    estado_lead VARCHAR(100),
    nombre_lead VARCHAR(255),
    is_locked BOOLEAN DEFAULT FALSE,
    pending_messages TEXT DEFAULT '[]',
    last_message TEXT,
    is_data_policy_accepted BOOLEAN DEFAULT FALSE,
    data_complete BOOLEAN DEFAULT FALSE,
    asesor_id INTEGER,
    email VARCHAR(255),
    appointment_date DATE,
    appointment_time VARCHAR(10),
    appointment_type VARCHAR(20),
    appointment_meet_url TEXT,
    notas_asesor TEXT,
    motivo_descarte TEXT
);

-- Índices para búsquedas frecuentes
CREATE INDEX IF NOT EXISTS idx_conversations_wa_id ON conversations(wa_id);
CREATE INDEX IF NOT EXISTS idx_conversations_constructora ON conversations(constructora_id);
CREATE INDEX IF NOT EXISTS idx_conversations_wa_constructora ON conversations(wa_id, constructora_id);

-- Tabla de tokens
CREATE TABLE IF NOT EXISTS tokens (
    id SERIAL PRIMARY KEY,
    nombre VARCHAR(100) UNIQUE NOT NULL,
    valor TEXT NOT NULL
);

-- Tabla de asesores
CREATE TABLE IF NOT EXISTS asesores (
    id SERIAL PRIMARY KEY,
    crm_id VARCHAR(100),
    activo BOOLEAN DEFAULT TRUE,
    constructora_id VARCHAR(100),
    cantidad_conversaciones INTEGER DEFAULT 0,
    nombre VARCHAR(255),
    calcom_api_key TEXT,
    calcom_user_id INTEGER,
    calcom_event_type_id INTEGER,
    calcom_virtual_event_type_id INTEGER
);

-- Foreign key de conversations -> asesores
ALTER TABLE conversations
    ADD CONSTRAINT fk_conversations_asesor
    FOREIGN KEY (asesor_id) REFERENCES asesores(id)
    ON DELETE SET NULL;
