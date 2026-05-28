from pydantic import BaseModel, UUID4
from typing import Optional, Dict, Any, List
 
class ChatRequest(BaseModel):
    input: str
    session_id: Optional[UUID4] = None

class ChatResponse(BaseModel):
    agent_name: str
    request: str
    response: str
    destination_result: Optional[str] = None
    destination_agent_ran: Optional[bool] = None
    # NEW: weather agent fields
    weather_result: Optional[str] = None
    weather_agent_ran: Optional[bool] = None

class MemoryStateResponse(BaseModel):
    session_id: UUID4
    trip: Optional[Dict[str, Any]] = None
    destination_agent: Optional[Dict[str, Any]] = None
    weather_forecast_agent: Optional[Dict[str, Any]] = None

class ChatLogItem(BaseModel):
    human: str
    ai: str
    reply: str
    message_type: Optional[str] = None
    ts: str

class ChatHistoryResponse(BaseModel):
    session_id: UUID4
    total: int
    heading: str
    created_at: Optional[str] = None
    heading_icon: Optional[str] = None
    items: List[ChatLogItem]

class AllChatHistoryResponse(BaseModel):
    """
    Wrapper that returns multiple ChatHistoryResponse objects,
    one per session. Each element is identical in shape to /chat/history.
    """
    sessions: List[ChatHistoryResponse]

class SessionTranscriptItem(BaseModel):
    session_id: str
    snapshot_ts: str
    transcript: str

class SessionTranscriptsResponse(BaseModel):
    total: int
    items: List[SessionTranscriptItem]