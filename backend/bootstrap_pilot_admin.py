"""Create the first pilot administrator without running demo-data seeding.

Run only after applying Alembic migrations to a newly provisioned pilot DB.
Passwords are entered interactively and are never printed or accepted as args.
"""

from getpass import getpass

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.user import User, UserRole


def main() -> None:
    db = SessionLocal()
    try:
        target = db.execute(text("SELECT current_database(), current_user")).one()
        print(f"Connected target: database={target[0]!r}, role={target[1]!r}")
        if "prod" in str(target[0]).lower() or "production" in str(target[0]).lower():
            raise SystemExit("Refusing to bootstrap a database whose name indicates production.")
        if input("Type the exact database name above to confirm: ").strip() != target[0]:
            raise SystemExit("Database confirmation did not match; no user was created.")
        if db.query(User.id).filter(User.role == UserRole.ADMIN, User.active.is_(True)).first():
            raise SystemExit("An active administrator already exists; no user was created.")

        employee_id = input("Administrator employee ID: ").strip()
        username = input("Administrator username: ").strip()
        name = input("Administrator full name: ").strip()
        password = getpass("Initial password (15-72 UTF-8 bytes): ")
        confirmation = getpass("Confirm initial password: ")
        if not all((employee_id, username, name)):
            raise SystemExit("Employee ID, username, and name are required.")
        if password != confirmation:
            raise SystemExit("Passwords did not match; no user was created.")
        if len(password.encode("utf-8")) < 15 or len(password.encode("utf-8")) > 72:
            raise SystemExit("Password must be 15-72 UTF-8 bytes; no user was created.")

        admin = User(
            employee_id=employee_id,
            username=username,
            name=name,
            password_hash=get_password_hash(password),
            role=UserRole.ADMIN,
            active=True,
        )
        db.add(admin)
        db.commit()
        print(f"Created administrator {username!r} in database {target[0]!r}.")
        print("No products, racks, pallets, or QC records were seeded.")
    except IntegrityError as exc:
        db.rollback()
        raise SystemExit("User fields conflict with an existing record; no bootstrap was committed.") from exc
    finally:
        db.close()


if __name__ == "__main__":
    main()
