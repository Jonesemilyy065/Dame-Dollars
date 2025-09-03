from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from typing import List, Optional
import secrets

from database import SessionLocal, Base, engine
from models import User, Account, Transaction, AuditLog
from schemas import UserCreate, UserOut, Token, AccountCreate, AccountOut, DepositWithdraw, Transfer, TransactionOut, AuditOut
from security import hash_password, verify_password, create_access_token, decode_token
from utils import audit

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Banking System MVP", version="0.1.0")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    payload = decode_token(token)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user = db.get(User, int(user_id))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or missing user")
    return user

def require_admin(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user

@app.post("/auth/register", response_model=UserOut, status_code=201)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    # basic uniqueness check
    existing = db.query(User).filter(User.email == user_in.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        email=user_in.email,
        full_name=user_in.full_name,
        password_hash=hash_password(user_in.password),
        is_admin=False,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    audit(db, user.id, "register", "user", f"User {user.email} registered")
    return user

@app.post("/auth/login", response_model=Token)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="User is inactive")
    token = create_access_token({"sub": str(user.id)})
    audit(db, user.id, "login", "user", f"User {user.email} logged in")
    return {"access_token": token, "token_type": "bearer"}

@app.get("/me", response_model=UserOut)
def me(current: User = Depends(get_current_user)):
    return current

# Accounts
@app.post("/accounts", response_model=AccountOut, status_code=201)
def create_account(acc_in: AccountCreate, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # guard uniqueness
    exists = db.query(Account).filter(Account.number == acc_in.number).first()
    if exists:
        raise HTTPException(400, "Account number already exists")
    acc = Account(user_id=current.id, number=acc_in.number, balance=0.0, is_frozen=False)
    db.add(acc)
    db.commit()
    db.refresh(acc)
    audit(db, current.id, "create_account", "account", f"Account {acc.number} created")
    return acc

def get_account_by_number(db: Session, number: str) -> Account | None:
    return db.query(Account).filter(Account.number == number).first()

@app.post("/accounts/{number}/deposit", response_model=AccountOut)
def deposit(number: str, body: DepositWithdraw, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = get_account_by_number(db, number)
    if not acc or (not current.is_admin and acc.user_id != current.id):
        raise HTTPException(404, "Account not found")
    if acc.is_frozen:
        raise HTTPException(403, "Account is frozen")
    if body.amount <= 0:
        raise HTTPException(400, "Amount must be positive")
    acc.balance += body.amount
    tx = Transaction(account_id=acc.id, type="deposit", amount=body.amount, balance_after=acc.balance, meta=None)
    db.add(tx)
    db.commit()
    audit(db, current.id, "deposit", "account", f"{body.amount} deposited to {acc.number}")
    db.refresh(acc)
    return acc

@app.post("/accounts/{number}/withdraw", response_model=AccountOut)
def withdraw(number: str, body: DepositWithdraw, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = get_account_by_number(db, number)
    if not acc or (not current.is_admin and acc.user_id != current.id):
        raise HTTPException(404, "Account not found")
    if acc.is_frozen:
        raise HTTPException(403, "Account is frozen")
    if body.amount <= 0:
        raise HTTPException(400, "Amount must be positive")
    if acc.balance < body.amount:
        raise HTTPException(400, "Insufficient funds")
    acc.balance -= body.amount
    tx = Transaction(account_id=acc.id, type="withdraw", amount=body.amount, balance_after=acc.balance, meta=None)
    db.add(tx)
    db.commit()
    audit(db, current.id, "withdraw", "account", f"{body.amount} withdrawn from {acc.number}")
    db.refresh(acc)
    return acc

@app.post("/transfer", response_model=dict)
def transfer(body: Transfer, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    src = get_account_by_number(db, body.from_account_number)
    dst = get_account_by_number(db, body.to_account_number)
    if not src or not dst or (not current.is_admin and src.user_id != current.id):
        raise HTTPException(404, "Source or destination account not found")
    if src.is_frozen or dst.is_frozen:
        raise HTTPException(403, "One of the accounts is frozen")
    if body.amount <= 0:
        raise HTTPException(400, "Amount must be positive")
    if src.balance < body.amount:
        raise HTTPException(400, "Insufficient funds")
    # transfer
    src.balance -= body.amount
    dst.balance += body.amount
    tx_out = Transaction(account_id=src.id, type="transfer_out", amount=body.amount, balance_after=src.balance, meta=f"to {dst.number}")
    tx_in = Transaction(account_id=dst.id, type="transfer_in", amount=body.amount, balance_after=dst.balance, meta=f"from {src.number}")
    db.add_all([tx_out, tx_in])
    db.commit()
    audit(db, current.id, "transfer", "account", f"{body.amount} {src.number} -> {dst.number}")
    return {"status": "ok"}

@app.get("/accounts/{number}/transactions", response_model=List[TransactionOut])
def list_transactions(number: str, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = get_account_by_number(db, number)
    if not acc or (not current.is_admin and acc.user_id != current.id):
        raise HTTPException(404, "Account not found")
    txs = db.query(Transaction).filter(Transaction.account_id == acc.id).order_by(Transaction.created_at.desc()).all()
    return txs

# Admin endpoints
@app.get("/admin/users", response_model=List[UserOut])
def admin_list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(User).order_by(User.created_at.desc()).all()

@app.get("/admin/accounts", response_model=List[AccountOut])
def admin_list_accounts(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Account).order_by(Account.created_at.desc()).all()

@app.post("/admin/users/{user_id}/freeze", response_model=UserOut)
def admin_freeze_user(user_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    user.is_active = False if user.is_active else True
    db.commit()
    db.refresh(user)
    audit(db, None, "toggle_user_active", "user", f"user_id={user_id} active={user.is_active}")
    return user

@app.post("/admin/accounts/{account_number}/freeze", response_model=AccountOut)
def admin_freeze_account(account_number: str, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    acc = db.query(Account).filter(Account.number == account_number).first()
    if not acc:
        raise HTTPException(404, "Account not found")
    acc.is_frozen = not acc.is_frozen
    db.commit()
    db.refresh(acc)
    audit(db, None, "toggle_account_frozen", "account", f"number={account_number} frozen={acc.is_frozen}")
    return acc

@app.get("/admin/audit", response_model=List[AuditOut])
def admin_audit(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(500).all()
