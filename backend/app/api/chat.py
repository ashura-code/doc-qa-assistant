"""Question answering and conversation history."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Conversation, Message
from app.rag.graph import answer_question
from app.rag.llm import LLMError
from app.schemas import ChatRequest, ChatResponse, ConversationOut

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    settings = get_settings()
    if req.conversation_id:
        conv = db.get(Conversation, req.conversation_id)
        if conv is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    else:
        conv = Conversation()
        db.add(conv)
        db.flush()

    history = [
        {"role": m.role, "content": m.content}
        for m in conv.messages[-settings.history_turns :]
    ]
    try:
        result = answer_question(req.question, history, req.document_ids)
    except LLMError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    db.add(Message(conversation_id=conv.id, role="user", content=req.question, citations=[]))
    reply = Message(
        conversation_id=conv.id,
        role="assistant",
        content=result["answer"],
        citations=result["citations"],
    )
    db.add(reply)
    db.commit()

    return ChatResponse(
        conversation_id=conv.id,
        message_id=reply.id,
        answer=result["answer"],
        standalone_question=result["standalone_question"],
        citations=result["citations"],
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationOut)
def get_conversation(conversation_id: uuid.UUID, db: Session = Depends(get_db)) -> ConversationOut:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    return ConversationOut.model_validate({"id": conv.id, "messages": conv.messages}, from_attributes=True)
