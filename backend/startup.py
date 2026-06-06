import secrets
from pathlib import Path
from sqlalchemy.orm import Session
from models.database import SessionLocal, init_db
from models.orm_models import AppUser, BrokerConnection
from services.auth_service import hash_password, encrypt_secret
from services.snaptrade_service import snaptrade
from config import settings


def seed_from_secrets(db: Session) -> None:
    """
    On first run: create the admin AppUser seeded from secrets.json.
    USER_ID/USER_SECRET must be present in secrets.json (they're the SnapTrade
    user credentials you already have). A random admin password is generated
    and printed once — save it, you won't see it again.
    """
    if db.query(AppUser).count() > 0:
        return

    if not settings.USER_ID or not settings.USER_SECRET:
        print(
            "\n[startup] WARNING: USER_ID/USER_SECRET not found in secrets.json. "
            "Cannot seed admin user. Add them and restart.\n"
        )
        return

    # Generate admin password
    creds_path = Path(__file__).parent / ".admin_creds"
    if creds_path.exists():
        admin_password = creds_path.read_text().strip()
    else:
        admin_password = secrets.token_urlsafe(16)
        creds_path.write_text(admin_password)

    user = AppUser(
        username="admin",
        hashed_password=hash_password(admin_password),
        snaptrade_user_id=settings.USER_ID,
        snaptrade_user_secret=encrypt_secret(settings.USER_SECRET),
    )
    db.add(user)
    db.flush()

    # Sync broker connections from SnapTrade
    try:
        authorizations = snaptrade.list_authorizations(
            user_id=settings.USER_ID,
            user_secret=settings.USER_SECRET,
        )
        for auth in authorizations:
            broker_name = auth.get("brokerage", {}).get("name") or auth.get("brokerageName", "Unknown")
            broker_slug = auth.get("brokerage", {}).get("slug") or auth.get("brokerageSlug", broker_name.upper())
            db.add(BrokerConnection(
                user_id=user.id,
                authorization_id=auth["id"],
                broker_slug=broker_slug,
                broker_name=broker_name,
                status="active",
            ))
        print(f"[startup] Synced {len(authorizations)} broker connection(s).")
    except Exception as e:
        print(f"[startup] Warning: could not sync broker connections: {e}")

    db.commit()
    print(f"\n{'='*60}")
    print(f"[startup] Admin user created.")
    print(f"  Username : admin")
    print(f"  Password : {admin_password}")
    print(f"  (saved to backend/.admin_creds)")
    print(f"{'='*60}\n")


def run_startup() -> None:
    init_db()
    db = SessionLocal()
    try:
        seed_from_secrets(db)
    finally:
        db.close()
