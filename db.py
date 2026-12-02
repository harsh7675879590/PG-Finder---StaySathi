"""SQLite database setup and ORM models for PG Finder - StaySathi."""

import datetime
import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

STORAGE_DIR = BASE_DIR / "storage"
RECORDINGS_DIR = STORAGE_DIR / "recordings"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{STORAGE_DIR / 'staysathi.db'}")
connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc)


class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    customer_name = Column(String(100), nullable=True)
    phone_number = Column(String(20), nullable=True)
    city = Column(String(50), nullable=True)
    gender = Column(String(30), nullable=True)
    budget = Column(String(50), nullable=True)
    status = Column(String(30), default="NEW")  # NEW, QUALIFIED, CALLBACK, NOT_INTERESTED, WRONG_NUMBER
    created_at = Column(DateTime, default=utc_now)

    calls = relationship("CallRecord", back_populates="lead", cascade="all, delete-orphan")


class CallRecord(Base):
    __tablename__ = "call_records"

    id = Column(Integer, primary_key=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id"), nullable=True)
    duration_seconds = Column(Integer, default=0)
    transcript_json = Column(Text, default="[]")
    audio_path = Column(String(255), nullable=True)
    call_outcome = Column(String(50), default="PENDING")
    extracted_data_json = Column(Text, default="{}")
    created_at = Column(DateTime, default=utc_now)

    lead = relationship("Lead", back_populates="calls")


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
