from database import Base, engine, SessionLocal
from models import User
from security import hash_password

def main():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    existing = db.query(User).filter(User.email == "admin@example.com").first()
    if existing:
        print("Admin already exists.")
        return
    admin = User(
        email="admin@example.com",
        full_name="Administrator",
        password_hash=hash_password("Admin123!"),
        is_admin=True,
        is_active=True,
    )
    db.add(admin)
    db.commit()
    print("Created default admin: admin@example.com / Admin123!  (Change this ASAP.)")

if __name__ == "__main__":
    main()
