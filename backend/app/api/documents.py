"""Document lookup and deletion endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.indexing.indexer import remove_document
from app.models import Document
from app.schemas.document import DocumentDetail
from app.utils.security import SessionClaims

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _truncate_content(document: Document, limit: int = 50_000) -> DocumentDetail:
    detail = DocumentDetail.model_validate(document)
    if len(detail.content_text) > limit:
        detail.content_text = detail.content_text[:limit] + " …"
    return detail


@router.get("/{document_id}", response_model=DocumentDetail, summary="Get one indexed document")
def get_document(document_id: int, db: Session = Depends(get_db)) -> DocumentDetail:
    document = db.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found.")
    return _truncate_content(document)


@router.delete(
    "/{document_id}",
    status_code=204,
    summary="Remove a document from the index (admin)",
    dependencies=[Depends(require_admin)],
)
def delete_document(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _admin: SessionClaims = Depends(require_admin),
) -> Response:
    if not remove_document(db, document_id):
        db.rollback()
        raise HTTPException(status_code=404, detail="Document not found.")
    db.commit()
    request.app.state.index_manager.invalidate()
    return Response(status_code=204)
