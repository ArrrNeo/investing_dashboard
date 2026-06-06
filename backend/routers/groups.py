from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models.orm_models import AppUser, Group, PositionGroup
from models.schemas import GroupCreate, GroupUpdate, GroupOut, GroupAssign
from services.auth_service import get_current_user

router = APIRouter(prefix="/api/groups", tags=["groups"])


def _to_out(group: Group) -> GroupOut:
    return GroupOut(
        id=group.id,
        account_id=group.account_id,
        name=group.name,
        color=group.color,
        description=group.description,
        created_at=group.created_at,
        tickers=[pg.ticker for pg in group.position_assignments],
    )


@router.get("", response_model=list[GroupOut])
def list_groups(
    account_id: str | None = None,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Group).filter(Group.user_id == current_user.id)
    if account_id:
        q = q.filter(Group.account_id == account_id)
    return [_to_out(g) for g in q.order_by(Group.name).all()]


@router.post("", response_model=GroupOut)
def create_group(
    body: GroupCreate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = Group(
        user_id=current_user.id,
        account_id=body.account_id,
        name=body.name,
        color=body.color,
        description=body.description,
    )
    db.add(group)
    db.commit()
    db.refresh(group)
    return _to_out(group)


@router.put("/{group_id}", response_model=GroupOut)
def update_group(
    group_id: str,
    body: GroupUpdate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(
        Group.id == group_id, Group.user_id == current_user.id
    ).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    if body.name is not None:
        group.name = body.name
    if body.color is not None:
        group.color = body.color
    if body.description is not None:
        group.description = body.description or None
    db.commit()
    db.refresh(group)
    return _to_out(group)


@router.delete("/{group_id}", status_code=204)
def delete_group(
    group_id: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    group = db.query(Group).filter(
        Group.id == group_id, Group.user_id == current_user.id
    ).first()
    if not group:
        raise HTTPException(status_code=404, detail="Group not found")
    db.delete(group)
    db.commit()


@router.post("/assign", status_code=200)
def assign_position(
    body: GroupAssign,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ticker = body.ticker.upper()

    # Remove any existing assignment for this ticker+account
    existing = (
        db.query(PositionGroup)
        .join(Group)
        .filter(
            Group.user_id == current_user.id,
            PositionGroup.ticker == ticker,
            PositionGroup.account_id == body.account_id,
        )
        .first()
    )
    if existing:
        db.delete(existing)

    if body.group_id:
        group = db.query(Group).filter(
            Group.id == body.group_id, Group.user_id == current_user.id
        ).first()
        if not group:
            raise HTTPException(status_code=404, detail="Group not found")
        db.add(PositionGroup(
            group_id=body.group_id,
            ticker=ticker,
            account_id=body.account_id,
        ))

    db.commit()
    return {"status": "ok"}
