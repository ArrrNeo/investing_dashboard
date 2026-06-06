from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from models.database import get_db
from models.orm_models import AppUser, Note
from models.schemas import NoteOut, NoteUpsert
from services.auth_service import get_current_user

router = APIRouter(prefix="/api/notes", tags=["notes"])


@router.get("", response_model=list[NoteOut])
def list_notes(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.query(Note).filter(Note.user_id == current_user.id).order_by(Note.ticker).all()


@router.post("", response_model=NoteOut)
def upsert_note(
    body: NoteUpsert,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = db.query(Note).filter(
        Note.user_id == current_user.id,
        Note.ticker == body.ticker.upper(),
        Note.account_id == body.account_id,
    ).first()

    if note:
        if body.note_text is not None:
            note.note_text = body.note_text or None
        if body.comment is not None:
            note.comment = body.comment or None
    else:
        note = Note(
            user_id=current_user.id,
            ticker=body.ticker.upper(),
            account_id=body.account_id,
            note_text=body.note_text or None,
            comment=body.comment or None,
        )
        db.add(note)

    db.commit()
    db.refresh(note)
    return note


@router.delete("/{note_id}", status_code=204)
def delete_note(
    note_id: str,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    note = db.query(Note).filter(
        Note.id == note_id, Note.user_id == current_user.id
    ).first()
    if not note:
        raise HTTPException(status_code=404, detail="Note not found")
    db.delete(note)
    db.commit()
