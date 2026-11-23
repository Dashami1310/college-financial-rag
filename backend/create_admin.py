"""Create the first production administrator using interactively entered credentials."""
from getpass import getpass

from sqlalchemy.exc import IntegrityError

from app import models
from app.auth import hash_password
from app.database import SessionLocal


def main() -> None:
    name = input("Administrator name: ").strip()
    email = input("Administrator email: ").strip().lower()
    if len(name) < 2 or "@" not in email:
        raise SystemExit("Enter a valid name and email address.")

    password = getpass("Administrator password (minimum 12 characters): ")
    confirmation = getpass("Confirm administrator password: ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    if password != confirmation:
        raise SystemExit("The passwords do not match.")

    db = SessionLocal()
    try:
        existing = db.query(models.User).filter(models.User.email == email).first()
        if existing is not None:
            raise SystemExit(f"A user with email {email} already exists.")

        administrator = models.User(
            name=name,
            email=email,
            password_hash=hash_password(password),
            role=models.UserRole.ADMIN,
            is_active=True,
        )
        db.add(administrator)
        db.flush()
        db.add(models.AuditLog(
            user_email=email,
            action="ADMIN_BOOTSTRAP",
            details="Initial administrator account created.",
        ))
        db.commit()
        print(f"Administrator account created for {email}.")
    except IntegrityError:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
