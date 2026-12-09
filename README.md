# ShopSpace
Flask e-commerce demo with registration, product catalog, cart, cash-on-delivery checkout, order history and admin inventory management. Prices are integer INR. No real payment processing.

## Local setup (PowerShell)
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
$env:ADMIN_EMAIL="admin@example.com"
$env:ADMIN_PASSWORD="choose-a-strong-password"
.\venv\Scripts\python.exe app.py

Open http://127.0.0.1:5000. Admin account is created at startup if email is not already registered. Set a unique password before first startup.

## Render
Python web service; build: pip install -r requirements.txt; start: gunicorn app:app. Set SECRET_KEY to a random secret, ADMIN_EMAIL and ADMIN_PASSWORD to private values. SQLite on free Render storage is temporary; data can be lost on restart/redeploy. For durable storage use a persistent disk or migrate to a hosted database. Free services may cold start.
