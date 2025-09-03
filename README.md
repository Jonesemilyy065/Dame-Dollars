# Banking System MVP (FastAPI + SQLite)

> **For demo & learning purposes only. Not production-ready.**

## What you get
- JWT authentication (user + admin roles)
- Create accounts, deposit, withdraw, transfer
- Transactions & audit logs
- Admin endpoints to monitor users/accounts/logs
- SQLite DB for easy local testing
- Automatic interactive docs at `/docs`

## Quick start

1) **Install Python 3.10+**

2) Inside the project folder, create a virtual environment and install deps:
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

3) **Initialize DB** and **create default admin**:
```bash
python seed_admin.py
```

4) **Run the API**:
```bash
uvicorn main:app --reload
```

5) **Open docs** in your browser:  
- http://127.0.0.1:8000/docs

### Default admin (change after first login!)
- email: `admin@example.com`
- password: `Admin123!`

## Notes
- This is a simplified demo. For real banking/fintech, you need rigorous security, KYC/AML, audit, regulator licensing, PCI DSS, penetration testing, etc.
- Change the `JWT_SECRET` in `settings.py`.
- Create your own users via `/auth/register`, then login via `/auth/login` to get a token.
