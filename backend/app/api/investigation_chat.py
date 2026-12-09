from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload
from sqlalchemy.orm import Session

from backend.app.api.dependencies import (
    get_current_user,
    get_owned_investigation,
    not_found,
)
from backend.app.db.session import get_db
from backend.app.models import (
    ChatMessage,
    ChatMessageCitation,
    Conversation,
    DocumentChunk,
    DocumentVersion,
    Investigation,
)
from backend.app.schemas.conversation import (
    ChatMessageCreate,
    ChatMessageResponse,
    ChatCitationResponse,
    ConversationCreate,
    ConversationResponse,
)
from backend.app.services.chat_service import (
    ChatConversationNotFoundError,
    ChatGenerationError,
    ChatService,
)



router = APIRouter(tags=["investigation chat"])


def get_chat_service(db: Session = Depends(get_db)) -> ChatService:
    return ChatService(db)


def _get_owned_conversation(
    db: Session,
    conversation_id: UUID,
    user_id: UUID,
) -> Conversation:
    statement = (
        select(Conversation)
        .join(Investigation, Conversation.investigation_id == Investigation.id)
        .where(
            Conversation.id == conversation_id,
            Investigation.user_id == user_id,
        )
    )
    conversation = db.scalar(statement)
    if conversation is None:
        raise not_found("Conversation")
    return conversation


def _message_citation_load_options():
    return selectinload(ChatMessage.citations).joinedload(
        ChatMessageCitation.document_chunk
    ).joinedload(DocumentChunk.document_version).joinedload(
        DocumentVersion.document
    )


def _message_response(message: ChatMessage) -> ChatMessageResponse:
    citations = []

    for citation in message.citations:
        chunk = citation.document_chunk
        version = chunk.document_version
        document = version.document

        citations.append(
            ChatCitationResponse(
                citation_id=citation.id,
                document_chunk_id=chunk.id,
                document_version_id=version.id,
                document_name=document.name,
                filename=version.original_filename,
                version_number=version.version_number,
                page_number=chunk.page_number,
                rank=citation.rank,
            )
        )

    return ChatMessageResponse(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role,
        content=message.content,
        retrieval_query=message.retrieval_query,
        created_at=message.created_at,
        citations=citations,
    )


@router.post(
    "/investigations/{investigation_id}/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_conversation(
    investigation_id: UUID,
    payload: ConversationCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    get_owned_investigation(db, investigation_id, current_user.id)

    conversation = Conversation(
        investigation_id=investigation_id,
        title=payload.title.strip(),
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


@router.get(
    "/investigations/{investigation_id}/conversations",
    response_model=list[ConversationResponse],
)
def list_conversations(
    investigation_id: UUID,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    get_owned_investigation(db, investigation_id, current_user.id)

    statement = (
        select(Conversation)
        .where(Conversation.investigation_id == investigation_id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
    )
    return list(db.scalars(statement).all())


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[ChatMessageResponse],
)
def list_messages(
    conversation_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _get_owned_conversation(db, conversation_id, current_user.id)

    statement = (
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation_id)
        .options(_message_citation_load_options())
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
    )
    messages = list(db.scalars(statement).unique().all())
    messages.reverse()
    return [_message_response(message) for message in messages]


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_message(
    conversation_id: UUID,
    payload: ChatMessageCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
    chat_service: ChatService = Depends(get_chat_service),
):
    try:
        message = chat_service.send_message(
            conversation_id=conversation_id,
            user_id=current_user.id,
            content=payload.content,
        )
    except ChatConversationNotFoundError:
        raise not_found("Conversation")
    except ChatGenerationError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    return _message_response(message)
