"""FastAPI server for PG Finder - StaySathi Voice AI."""

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy.orm import Session

from agent import agent
from db import RECORDINGS_DIR, CallRecord, Lead, SessionLocal, get_db, init_db
from extractor import extract_post_call_data
from voice import synthesize_speech

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="PG Finder - StaySathi Voice AI", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/storage/recordings", StaticFiles(directory=str(RECORDINGS_DIR)), name="recordings")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


class LeadCreate(BaseModel):
    customer_name: Optional[str] = None
    phone_number: Optional[str] = None
    city: Optional[str] = None
    gender: Optional[str] = None
    budget: Optional[str] = None


class InitiateCallRequest(LeadCreate):
    lead_id: Optional[int] = None


class TurnRequest(BaseModel):
    messages: List[Dict[str, str]]
    metadata: Dict[str, Any] = {}


class CompleteCallRequest(BaseModel):
    lead_id: Optional[int] = None
    transcript: List[Dict[str, str]]
    duration_seconds: int = 0
    metadata: Dict[str, Any] = {}
    audio_path: Optional[str] = None


@app.on_event("startup")
def startup():
    init_db()
    db = SessionLocal()
    try:
        if db.query(Lead).count() == 0:
            db.add_all(
                [
                    Lead(customer_name="Harsh", phone_number="+91 98112 34567", city="Gurgaon", gender="Male", budget=None, status="NEW"),
                    Lead(customer_name=None, phone_number="+91 97234 56789", city=None, gender=None, budget=None, status="NEW"),
                    Lead(customer_name="Rohan Verma", phone_number="+91 99887 76655", city="Bangalore", gender="Male", budget="18000", status="NEW"),
                ]
            )
            db.commit()
    finally:
        db.close()


@app.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/api/leads")
def list_leads(db: Session = Depends(get_db)):
    leads = db.query(Lead).order_by(Lead.id.desc()).all()
    return [
        {
            "id": l.id,
            "customer_name": l.customer_name,
            "phone_number": l.phone_number,
            "city": l.city,
            "gender": l.gender,
            "budget": l.budget,
            "status": l.status,
            "created_at": l.created_at.isoformat(),
        }
        for l in leads
    ]


@app.post("/api/leads")
def create_lead(lead_in: LeadCreate, db: Session = Depends(get_db)):
    lead = Lead(
        customer_name=(lead_in.customer_name or "").strip() or None,
        phone_number=(lead_in.phone_number or "").strip() or None,
        city=(lead_in.city or "").strip() or None,
        gender=(lead_in.gender or "").strip() or None,
        budget=(lead_in.budget or "").strip() or None,
        status="NEW",
    )
    db.add(lead)
    db.commit()
    db.refresh(lead)
    return {
        "id": lead.id,
        "customer_name": lead.customer_name,
        "phone_number": lead.phone_number,
        "city": lead.city,
        "gender": lead.gender,
        "budget": lead.budget,
        "status": lead.status,
    }


@app.delete("/api/leads/{lead_id}")
def delete_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    db.delete(lead)
    db.commit()
    return {"deleted": True}


@app.post("/api/voice/initiate")
async def initiate_call(req: InitiateCallRequest, db: Session = Depends(get_db)):
    if req.lead_id:
        lead = db.query(Lead).filter(Lead.id == req.lead_id).first()
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")
        metadata = {
            "customer_name": lead.customer_name or "",
            "phone_number": lead.phone_number or "",
            "city": lead.city or "",
            "gender": lead.gender or "",
            "budget": lead.budget or "",
        }
    else:
        metadata = {
            "customer_name": req.customer_name or "",
            "phone_number": req.phone_number or "",
            "city": req.city or "",
            "gender": req.gender or "",
            "budget": req.budget or "",
        }

    first_message = agent.build_first_message(metadata)
    audio_url = await synthesize_speech(first_message)
    sys_prompt = agent.build_system_prompt(metadata)

    return {
        "status": "connected",
        "metadata": metadata,
        "first_message": first_message,
        "audio_url": audio_url,
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "assistant", "content": first_message},
        ],
    }


@app.post("/api/voice/turn")
async def conversation_turn(req: TurnRequest):
    result = agent.reply(req.messages, req.metadata)
    audio_url = await synthesize_speech(result["reply"])
    return {
        "reply": result["reply"],
        "intent": result["intent"],
        "confidence": result["confidence"],
        "slots": result["slots"],
        "should_end": result["should_end"],
        "engine": result["engine"],
        "audio_url": audio_url,
    }


@app.post("/api/voice/complete")
async def complete_call(req: CompleteCallRequest, db: Session = Depends(get_db)):
    extracted = extract_post_call_data(req.transcript, req.metadata, llm_client=agent)
    outcome = extracted.get("call_outcome", "interested")

    record = CallRecord(
        lead_id=req.lead_id,
        duration_seconds=req.duration_seconds,
        transcript_json=json.dumps(
            [m for m in req.transcript if m.get("role") in ("user", "assistant")]
        ),
        audio_path=req.audio_path,
        call_outcome=outcome,
        extracted_data_json=json.dumps(extracted),
    )
    db.add(record)

    if req.lead_id:
        lead = db.query(Lead).filter(Lead.id == req.lead_id).first()
        if lead:
            if outcome == "interested":
                lead.status = "QUALIFIED"
                if extracted.get("caller_name") and extracted["caller_name"] != "Unspecified":
                    lead.customer_name = extracted["caller_name"]
                if extracted.get("city") and extracted["city"] != "Other":
                    lead.city = extracted["city"]
                if extracted.get("gender_pg_type") and extracted["gender_pg_type"] != "Unspecified":
                    lead.gender = extracted["gender_pg_type"]
                if extracted.get("monthly_budget") and extracted["monthly_budget"] != "Unspecified":
                    lead.budget = str(extracted["monthly_budget"])
            elif outcome == "busy_callback":
                lead.status = "CALLBACK"
            elif outcome == "not_interested":
                lead.status = "NOT_INTERESTED"
            elif outcome == "wrong_number":
                lead.status = "WRONG_NUMBER"

    db.commit()
    db.refresh(record)
    return {
        "status": "saved",
        "call_id": record.id,
        "outcome": outcome,
        "extracted_data": extracted,
    }


@app.get("/api/calls")
def list_calls(db: Session = Depends(get_db)):
    records = db.query(CallRecord).order_by(CallRecord.id.desc()).all()
    out = []
    for r in records:
        extracted = json.loads(r.extracted_data_json) if r.extracted_data_json else {}
        lead_name = r.lead.customer_name if r.lead and r.lead.customer_name else extracted.get("caller_name") or "Unknown"
        out.append(
            {
                "id": r.id,
                "lead_id": r.lead_id,
                "lead_name": lead_name,
                "duration_seconds": r.duration_seconds,
                "call_outcome": r.call_outcome,
                "audio_path": r.audio_path,
                "transcript": json.loads(r.transcript_json) if r.transcript_json else [],
                "extracted_data": extracted,
                "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    return out


@app.get("/api/calls/{call_id}")
def get_call(call_id: int, db: Session = Depends(get_db)):
    r = db.query(CallRecord).filter(CallRecord.id == call_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Call record not found")
    return {
        "id": r.id,
        "lead_id": r.lead_id,
        "duration_seconds": r.duration_seconds,
        "call_outcome": r.call_outcome,
        "audio_path": r.audio_path,
        "transcript": json.loads(r.transcript_json) if r.transcript_json else [],
        "extracted_data": json.loads(r.extracted_data_json) if r.extracted_data_json else {},
        "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S"),
    }


if __name__ == "__main__":
    print("StaySathi Voice AI running at http://127.0.0.1:8000 (API docs: /docs)")
    uvicorn.run("app:app", host="127.0.0.1", port=8000, reload=True)
