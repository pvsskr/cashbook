import os
import uuid
from fastapi import FastAPI, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse
from supabase import create_client

app = FastAPI()
supabase = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_KEY"])

@app.get("/", response_class=HTMLResponse)
def serve_ui():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()

@app.post("/api/login")
def login(email: str = Form(...)):
    res = supabase.table("users").select("*").eq("email", email.lower().strip()).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="User not found. Ask Admin to add you.")
    return res.data[0]

@app.post("/api/users")
def add_user(email: str = Form(...), name: str = Form(...), role: str = Form("staff"), daily_limit: float = Form(2000)):
    res = supabase.table("users").insert({
        "email": email.lower().strip(), "name": name, "role": role, "daily_limit": daily_limit
    }).execute()
    return res.data[0]

@app.post("/api/topups")
def add_topup(user_id: str = Form(...), amount: float = Form(...), mode: str = Form("Cash Given"), notes: str = Form("")):
    res = supabase.table("wallet_topups").insert({
        "user_id": user_id, "amount": amount, "mode": mode, "notes": notes
    }).execute()
    return res.data[0]

@app.post("/api/expenses")
async def add_expense(
    user_id: str = Form(...),
    amount: float = Form(...),
    category: str = Form(...),
    project_tag: str = Form(""),
    payment_mode: str = Form("Personal UPI"),
    bill: UploadFile = File(None)
):
    user = supabase.table("users").select("*").eq("id", user_id).single().execute().data
    if user["status"] != "active":
        raise HTTPException(status_code=403, detail="Account paused by Admin")
    if amount > float(user["daily_limit"]):
        raise HTTPException(status_code=400, detail=f"Exceeds daily limit of ₹{user['daily_limit']}")

    bill_url = ""
    if bill and bill.filename:
        ext = bill.filename.split(".")[-1]
        filename = f"{uuid.uuid4()}.{ext}"
        content = await bill.read()
        supabase.storage.from_("receipts").upload(filename, content, {"content-type": bill.content_type})
        bill_url = supabase.storage.from_("receipts").get_public_url(filename)

    res = supabase.table("expenses").insert({
        "user_id": user_id, "amount": amount, "category": category,
        "project_tag": project_tag, "payment_mode": payment_mode, "bill_url": bill_url
    }).execute()
    return res.data[0]

@app.patch("/api/expenses/{expense_id}")
def update_status(expense_id: str, status: str = Form(...)):
    res = supabase.table("expenses").update({"status": status}).eq("id", expense_id).execute()
    return res.data[0]

@app.get("/api/dashboard/{user_id}")
def get_dashboard(user_id: str):
    user = supabase.table("users").select("*").eq("id", user_id).single().execute().data
    if user["role"] == "admin":
        users = supabase.table("users").select("*").execute().data
        topups = supabase.table("wallet_topups").select("*").execute().data
        expenses = supabase.table("expenses").select("*").order("created_at", desc=True).execute().data
        return {"user": user, "users": users, "topups": topups, "expenses": expenses}
    else:
        topups = supabase.table("wallet_topups").select("*").eq("user_id", user_id).execute().data
        expenses = supabase.table("expenses").select("*").eq("user_id", user_id).order("created_at", desc=True).execute().data
        total_in = sum(float(t["amount"]) for t in topups)
        total_out = sum(float(e["amount"]) for e in expenses if e["status"] == "Approved")
        return {"user": user, "balance": total_in - total_out, "topups": topups, "expenses": expenses}
