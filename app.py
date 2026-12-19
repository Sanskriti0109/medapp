"""Medical distribution invoice manager. Run: python app.py -> http://127.0.0.1:8000"""
import os
import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
DB = os.getenv("DB_PATH", str(BASE / "business.db"))
app = FastAPI()


def query(sql, args=()):
    """Run one statement, commit it, and return rows as dicts."""
    with closing(sqlite3.connect(DB)) as con:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            with con:
                return [dict(r) for r in con.execute(sql, args).fetchall()]
        except sqlite3.IntegrityError as e:
            if "FOREIGN KEY" in str(e):
                raise HTTPException(400, "This store has invoices (or does not exist).")
            raise HTTPException(400, "Duplicate: that store name or bill number already exists.")


# Money is stored as whole paise, so totals never have rounding errors.
query("""CREATE TABLE IF NOT EXISTS stores(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    phone TEXT, address TEXT)""")
query("""CREATE TABLE IF NOT EXISTS invoices(
    id INTEGER PRIMARY KEY, store_id INTEGER NOT NULL REFERENCES stores(id),
    bill_no TEXT NOT NULL, date TEXT NOT NULL, paise INTEGER NOT NULL,
    paid INTEGER NOT NULL DEFAULT 0, notes TEXT)""")
# A bill number may repeat only in a different financial year (April to March).
query("""CREATE UNIQUE INDEX IF NOT EXISTS bill_per_year
    ON invoices(bill_no, strftime('%Y', date, '-3 months'))""")


class Store(BaseModel):
    name: str = Field(min_length=1)
    phone: str = ""
    address: str = ""


class Invoice(BaseModel):
    store_id: int
    bill_no: str = Field(min_length=1)
    date: date
    amount: Decimal = Field(gt=0, decimal_places=2)
    paid: bool = False
    notes: str = ""


@app.get("/")
def home():
    return FileResponse(BASE / "index.html")


@app.get("/logo.png")
def logo():
    return FileResponse(BASE / "logo.png")


@app.get("/stores")
def list_stores():
    return query("SELECT * FROM stores ORDER BY name")


@app.post("/stores")
@app.put("/stores/{id}")
def save_store(s: Store, id: int | None = None):
    values = (s.name.strip(), s.phone, s.address)
    if id is None:
        query("INSERT INTO stores(name, phone, address) VALUES(?,?,?)", values)
    else:
        query("UPDATE stores SET name=?, phone=?, address=? WHERE id=?", (*values, id))


@app.delete("/stores/{id}")
def delete_store(id: int):
    query("DELETE FROM stores WHERE id=?", (id,))


@app.get("/invoices")
def list_invoices(start: date = date.min, end: date = date.max, store_id: int | None = None):
    return query(
        """SELECT i.*, i.paise / 100.0 AS amount, s.name AS store
           FROM invoices i JOIN stores s ON s.id = i.store_id
           WHERE i.date BETWEEN ? AND ? AND (? IS NULL OR i.store_id = ?)
           ORDER BY i.date, CAST(i.bill_no AS INTEGER)""",
        (start.isoformat(), end.isoformat(), store_id, store_id))


@app.post("/invoices")
@app.put("/invoices/{id}")
def save_invoice(i: Invoice, id: int | None = None):
    values = (i.store_id, i.bill_no.strip(), i.date.isoformat(),
              int(i.amount * 100), i.paid, i.notes)
    if id is None:
        query("INSERT INTO invoices(store_id, bill_no, date, paise, paid, notes) "
              "VALUES(?,?,?,?,?,?)", values)
    else:
        query("UPDATE invoices SET store_id=?, bill_no=?, date=?, paise=?, paid=?, notes=? "
              "WHERE id=?", (*values, id))


@app.delete("/invoices/{id}")
def delete_invoice(id: int):
    query("DELETE FROM invoices WHERE id=?", (id,))


@app.get("/backup")
def backup():
    return FileResponse(DB, filename=f"backup-{date.today()}.db")


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)  # this computer only (no login yet)