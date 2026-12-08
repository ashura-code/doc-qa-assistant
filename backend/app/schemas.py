"""Pydantic request/response models (see docs/API.md)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_type: str
    status: str
    error: str | None
    num_pages: int | None
    num_chunks: int | None
    ocr_pages: int
    created_at: datetime


class Citation(BaseModel):
    index: int
    document_id: uuid.UUID
    filename: str
    page_number: int
    page_label: str
    snippet: str
    score: float


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = None


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    answer: str
    standalone_question: str
    citations: list[Citation]


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: str
    content: str
    citations: list[Citation]
    created_at: datetime


class ConversationOut(BaseModel):
    id: uuid.UUID
    messages: list[MessageOut]
