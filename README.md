# Meadi Store

Meadi Store is an online bookstore for Tigrinya books. Truehost hosts the static frontend and the MySQL catalog database. The website supports English and Tigrinya (Ge’ez script). The catalog stores titles, author names, and descriptions in both languages, with prices in UGX and USD.

## Run the backend

1. Create the catalog database and assign a MySQL user that can create tables and read and write books. For a local MySQL server, you can create the database with the following SQL.

   ```sql
   CREATE DATABASE IF NOT EXISTS meadi_store CHARACTER SET utf8mb4;
   ```

2. Set `DATABASE_URL` in `backend/.env`. On a fresh checkout, copy `backend/.env.example` to `backend/.env` first. For Truehost, use the database host, port, full database name, username, and password for your account. Keep `mysql+pymysql://` and `?charset=utf8mb4` in the URL. Only the backend needs these credentials.
3. From the project root, run the following commands. The app creates its tables on startup.

   ```powershell
   cd backend
   uv run python -m uvicorn app.main:app --reload
   ```

## Try a bilingual book

1. Open the [interactive API docs](http://localhost:8000/docs), expand `POST /api/books`, and select **Try it out**. The example contains the same book in English and Tigrinya. Select **Execute** and look for a `201` response with the assigned book ID. Each new book needs a unique slug.
2. In `GET /api/books`, select **Try it out**, enter `ዛንታታት` under `search`, and execute. The results should include *Stories from Home*. You can also search for the author or enter `fiction` under `category`.
3. Use `GET /api/books/{slug}` with `stories-from-home` to read the book. Use the numeric ID from the create response for `PATCH` and `DELETE`.
