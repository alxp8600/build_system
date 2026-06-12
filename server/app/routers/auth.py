from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import session_dependency
from ..models import User
from ..security import verify_password, create_token, current_user
from ..schemas import LoginIn, TokenOut

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
async def login(payload: LoginIn, db: AsyncSession = Depends(session_dependency)):
    row = (await db.execute(select(User).where(User.email == payload.email))).scalar_one_or_none()
    if not row or not row.active or not verify_password(payload.password, row.password_hash):
        raise HTTPException(401, "invalid credentials")
    tok = create_token(row.email, row.role, {"name": row.name})
    return TokenOut(access_token=tok, role=row.role, name=row.name)


@router.get("/me")
async def me(user=Depends(current_user)):
    return user