from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.database.session import get_db
from backend.models.db_models import AuditLog, Notification, User
from backend.schemas.api_schemas import (
    AuthResponse,
    LoginRequest,
    PreferencesUpdateRequest,
    RegisterRequest,
    UserProfileOut,
)
from backend.utils.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)


router = APIRouter(prefix="/auth", tags=["Authentication"])


def _serialize_user(user: User) -> UserProfileOut:
    return UserProfileOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        preferences=user.preferences_json or {},
        created_at=user.created_at,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")

    pw_hash, salt = hash_password(payload.password)
    is_first = db.query(User).count() == 0
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        role="admin" if is_first else "user",
        password_hash=pw_hash,
        salt=salt,
        preferences_json={"theme": "light", "chunk_size_mb": 1, "parallel_uploads": 3},
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    db.add(AuditLog(
        user_id=user.id,
        action="user_registered",
        details_json={"email": user.email, "role": user.role},
        ip_address=request.client.host if request.client else None,
    ))
    db.add(Notification(
        user_id=user.id,
        title="Workspace initialized",
        message="Welcome to DocuMind AI. Upload documents to begin automated extraction and analysis.",
        level="info",
    ))
    db.commit()

    token = create_access_token(user.id, user.email, user.role)
    return AuthResponse(access_token=token, user=_serialize_user(user))


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash, user.salt):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    db.add(AuditLog(
        user_id=user.id,
        action="user_login",
        details_json={"email": user.email},
        ip_address=request.client.host if request.client else None,
    ))
    db.commit()

    token = create_access_token(user.id, user.email, user.role)
    return AuthResponse(access_token=token, user=_serialize_user(user))


@router.get("/me", response_model=UserProfileOut)
def get_me(current_user: User = Depends(get_current_user)):
    return _serialize_user(current_user)


@router.patch("/preferences", response_model=UserProfileOut)
def update_preferences(
    payload: PreferencesUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.full_name:
        current_user.full_name = payload.full_name.strip()
    prefs = dict(current_user.preferences_json or {})
    prefs.update(payload.preferences)
    current_user.preferences_json = prefs
    db.commit()
    db.refresh(current_user)
    return _serialize_user(current_user)


@router.get("/notifications")
def list_notifications(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(40)
        .all()
    )
    return [
        {
            "id": n.id,
            "title": n.title,
            "message": n.message,
            "level": n.level,
            "is_read": n.is_read,
            "document_id": n.document_id,
            "created_at": n.created_at.isoformat(),
        }
        for n in items
    ]


@router.post("/notifications/read")
def mark_notifications_read(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.user_id == current_user.id, Notification.is_read == False).update({"is_read": True})  # noqa: E712
    db.commit()
    return {"status": "ok"}
