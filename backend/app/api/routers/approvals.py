from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.approvals.service import ApprovalService
from app.database.session import get_db
from app.models import Agent, ApprovalRequest, User
from app.schemas.schemas import ApprovalActionRequest, ApprovalRequestOut

router = APIRouter(prefix="/api/approvals", tags=["Approvals"])


def _serialize_approval(db: Session, req: ApprovalRequest) -> ApprovalRequestOut:
    agent = db.query(Agent).filter_by(id=req.agent_id).first()
    out = ApprovalRequestOut.model_validate(req)
    out.agent_name = agent.name if agent else None
    return out


@router.get("", response_model=List[ApprovalRequestOut])
def list_approvals(
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(ApprovalRequest)
    if status:
        q = q.filter(ApprovalRequest.status == status.upper())
    items = q.order_by(ApprovalRequest.created_at.desc()).limit(100).all()
    return [_serialize_approval(db, item) for item in items]


@router.post("/{approval_id}/approve", response_model=ApprovalRequestOut)
def approve_request(
    approval_id: str,
    payload: ApprovalActionRequest = ApprovalActionRequest(),
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_roles("admin", "operator")),
):
    service = ApprovalService()
    req = service.approve(db, approval_id=approval_id, reviewer=reviewer, review_note=payload.review_note)
    return _serialize_approval(db, req)


@router.post("/{approval_id}/reject", response_model=ApprovalRequestOut)
def reject_request(
    approval_id: str,
    payload: ApprovalActionRequest = ApprovalActionRequest(),
    db: Session = Depends(get_db),
    reviewer: User = Depends(require_roles("admin", "operator")),
):
    service = ApprovalService()
    req = service.reject(db, approval_id=approval_id, reviewer=reviewer, review_note=payload.review_note)
    return _serialize_approval(db, req)
