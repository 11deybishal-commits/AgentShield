from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.caching.cache_service import bump_version
from app.database.session import get_db
from app.models import SecurityEvent, SecurityPolicy, User
from app.schemas.schemas import SecurityEventOut, SecurityPolicyOut, SecurityPolicyUpdate

router = APIRouter(prefix="/api/security", tags=["Security"])


@router.get("/events", response_model=List[SecurityEventOut])
def list_security_events(
    category: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(SecurityEvent)
    if category:
        q = q.filter(SecurityEvent.category == category.upper())
    if severity:
        q = q.filter(SecurityEvent.severity == severity.upper())
    return q.order_by(SecurityEvent.timestamp.desc()).limit(limit).all()


@router.get("/policies", response_model=List[SecurityPolicyOut])
def list_security_policies(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return db.query(SecurityPolicy).order_by(SecurityPolicy.priority.asc()).all()


@router.patch("/policies/{policy_id}", response_model=SecurityPolicyOut)
def update_security_policy(
    policy_id: str,
    payload: SecurityPolicyUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    policy = db.query(SecurityPolicy).filter_by(id=policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Security policy not found.")
    for field, val in payload.model_dump(exclude_unset=True).items():
        setattr(policy, field, val)
    policy.version += 1
    db.commit()
    db.refresh(policy)
    bump_version(db, "policy_version")
    return policy
