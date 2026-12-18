import os
import uuid
import traceback
from fastapi import FastAPI, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, Response
from supabase import create_client

app = FastAPI()

def get_sb():
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError(f"Missing env vars: SUPABASE_URL set={bool(url)}, SUPABASE_KEY set={bool(key)}")
    return create_client(url, key)

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"detail": f"Server Error: {str(exc)}"})

@app.get("/", response_class=HTMLResponse)
def serve_ui():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.get("/manifest.json")
def manifest():
    return JSONResponse({
        "name": "CashBook Staff & Ledger",
        "short_name": "CashBook",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#1a56db",
        "theme_color": "#1a56db",
        "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]
    })

@app.get("/icon.svg")
def icon():
    svg = '<svg xmlns="http://w3.org" viewBox="0 0 100 100"><rect width="100" height="100" rx="22" fill="#1a56db"/><text x="50" y="68" font-size="56" font-family="Arial" font-weight="bold" fill="white" text-anchor="middle">₹</text></svg>'
    return Response(content=svg, media_type="image/svg+xml")

@app.post("/api/login")
def login(identifier: str = Form(...)):
    sb = get_sb()
    clean_id = identifier.lower().strip()
    res = sb.table("users").select("*").eq("email", clean_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail=f"'{identifier}' not found. Ask an Admin to add you.")
    return res.data[0]

@app.post("/api/users")
def add_user(identifier: str = Form(...), name: str = Form(...), role: str = Form("staff")):
    sb = get_sb()
    res = sb.table("users").insert({
        "email": identifier.lower().strip(), "name": name.strip(), "role": role
    }).execute()
    return res.data[0]

@app.delete("/api/users/{user_id}")
def delete_user(user_id: str):
    sb = get_sb()
    sb.table("users").delete().eq("id", user_id).execute()
    return {"status": "deleted"}

@app.post("/api/customers")
def add_customer(name: str = Form(...), phone: str = Form("")):
    sb = get_sb()
    res = sb.table("customers").insert({
        "name": name.strip(), "phone": phone.strip()
    }).execute()
    return res.data[0]

@app.delete("/api/customers/{customer_id}")
def delete_customer(customer_id: str):
    sb = get_sb()
    sb.table("customers").delete().eq("id", customer_id).execute()
    return {"status": "deleted"}

@app.post("/api/topups")
def add_topup(user_id: str = Form(...), amount: float = Form(...), mode: str = Form("Cash Given"), notes: str = Form("")):
    sb = get_sb()
    res = sb.table("wallet_topups").insert({
        "user_id": user_id, "amount": amount, "mode": mode, "notes": notes
    }).execute()
    return res.data[0]

@app.put("/api/topups/{topup_id}")
def edit_topup(topup_id: str, amount: float = Form(...), mode: str = Form(...), notes: str = Form("")):
    sb = get_sb()
    res = sb.table("wallet_topups").update({
        "amount": amount, "mode": mode, "notes": notes
    }).eq("id", topup_id).execute()
    return res.data[0]

@app.delete("/api/topups/{topup_id}")
def delete_topup(topup_id: str):
    sb = get_sb()
    sb.table("wallet_topups").delete().eq("id", topup_id).execute()
    return {"status": "deleted"}

@app.post("/api/expenses")
async def add_expense(
    user_id: str = Form(...),
    amount: float = Form(...),
    category: str = Form(...),
    project_tag: str = Form(""),
    payment_mode: str = Form("Personal UPI"),
    bill: UploadFile = File(None)
):
    sb = get_sb()
    user = sb.table("users").select("*").eq("id", user_id).single().execute().data
    if user["status"] != "active":
        raise HTTPException(status_code=403, detail="Account paused by Admin")

    bill_url = ""
    if bill and bill.filename:
        ext = bill.filename.split(".")[-1]
        filename = f"{uuid.uuid4()}.{ext}"
        content = await bill.read()
        sb.storage.from_("receipts").upload(filename, content, {"content-type": bill.content_type})
        bill_url = sb.storage.from_("receipts").get_public_url(filename)

    status = "Approved" if user["role"] == "admin" else "Pending"
    res = sb.table("expenses").insert({
        "user_id": user_id, "amount": amount, "category": category,
        "project_tag": project_tag, "payment_mode": payment_mode, "bill_url": bill_url, "status": status
    }).execute()
    return res.data[0]

@app.put("/api/expenses/{expense_id}")
def edit_expense(
    expense_id: str,
    amount: float = Form(...),
    category: str = Form(...),
    project_tag: str = Form(""),
    payment_mode: str = Form(...)
):
    sb = get_sb()
    res = sb.table("expenses").update({
        "amount": amount, "category": category,
        "project_tag": project_tag, "payment_mode": payment_mode
    }).eq("id", expense_id).execute()
    return res.data[0]

@app.delete("/api/expenses/{expense_id}")
def delete_expense(expense_id: str):
    sb = get_sb()
    sb.table("expenses").delete().eq("id", expense_id).execute()
    return {"status": "deleted"}

@app.patch("/api/expenses/{expense_id}")
def update_status(expense_id: str, status: str = Form(...)):
    sb = get_sb()
    res = sb.table("expenses").update({"status": status}).eq("id", expense_id).execute()
    return res.data[0]

@app.get("/api/dashboard/{user_id}")
def get_dashboard(user_id: str):
    sb = get_sb()
    user = sb.table("users").select("*").eq("id", user_id).single().execute().data
    customers = sb.table("customers").select("*").order("created_at", desc=True).execute().data
    if user["role"] == "admin":
        users = sb.table("users").select("*").execute().data
        topups = sb.table("wallet_topups").select("*").execute().data
        expenses = sb.table("expenses").select("*").order("created_at", desc=True).execute().data
        return {"user": user, "users": users, "customers": customers, "topups": topups, "expenses": expenses}
    else:
        topups = sb.table("wallet_topups").select("*").eq("user_id", user_id).execute().data
        expenses = sb.table("expenses").select("*").eq("user_id", user_id).order("created_at", desc=True).execute().data
        total_in = sum(float(t["amount"]) for t in topups)
        total_out = sum(float(e["amount"]) for e in expenses if e["status"] == "Approved")
        return {"user": user, "customers": customers, "balance": total_in - total_out, "topups": topups, "expenses": expenses}
