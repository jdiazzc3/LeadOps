from typing import List, Optional, Union
from pydantic import BaseModel, ConfigDict, EmailStr, field_validator, model_validator, ValidationInfo
from datetime import datetime
    
class ConversationModel(BaseModel):
    id: int
    wa_id: Optional[str] = None
    assistant_id: Optional[str] = None
    thread_id: Optional[str] = None
    constructora_id: Optional[str] = None
    estado: Optional[str] = None
    timestamp_last_message: Optional[datetime] = None
    crm: Optional[str] = None
    crm_contact_id: Optional[str] = None
    crm_deal_id: Optional[str] = None
    timestamp_created_at: Optional[datetime] = None
    noto_thread_id: Optional[str] = None
    vera_thread_id: Optional[str] = None
    proyecto: Optional[str] = None
    estado_lead: Optional[str] = None
    nombre_lead: Optional[str] = None
    is_locked: Optional[bool] = None    
    pending_messages: Optional[Union[str, List[str]]] = None
    last_message: Optional[str] = None
    is_data_policy_accepted: Optional[bool] = False
    data_complete: Optional[bool] = False
    asesor_id: Optional[int] = None
    email: Optional[str] = None
    appointment_date: Optional[str] = None
    appointment_time: Optional[str] = None
    appointment_type: Optional[str] = None
    appointment_meet_url: Optional[str] = None
    notas_asesor: Optional[str] = None
    motivo_descarte: Optional[str] = None
    
    @field_validator("pending_messages", mode="before")
    @classmethod
    def normalize_messages(cls, value: Optional[Union[str, List[str]]]) -> Optional[str]:
        """Convierte listas de strings en un solo string concatenado."""
        if isinstance(value, list):  # Si es lista, unir los valores en un solo string
            return " ".join(value)
        return value  # Si ya es string, devolverlo tal cual    
    
class PersonModel(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    label: Optional[int] = None
    custom_fields: Optional[dict] = None
    
    model_config = ConfigDict(
        extra = "allow"      # ⬅️ esto hace que acepte y guarde las keys que no conoce
    )

class DealModel(BaseModel):
    title: Optional[str] = None
    person_id: Optional[int] = None
    channel: Optional[int] = None
    label: Optional[int] = None
    custom_fields: Optional[dict] = None 
    
    model_config = ConfigDict(
        extra = "allow"      # ⬅️ esto hace que acepte y guarde las keys que no conoce
    )