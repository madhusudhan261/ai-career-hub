from sqlalchemy import Column, Integer, String, Text
from database import Base


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    external_id = Column(String(200), unique=True, index=True, nullable=True)
    title = Column(String(500), nullable=False)
    company = Column(String(500), nullable=True)
    location = Column(String(500), nullable=True)
    job_type = Column(String(200), nullable=True)
    experience = Column(String(200), nullable=True)
    skills = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    apply_url = Column(Text, nullable=True)
    posted_date = Column(String(100), nullable=True)
    source = Column(String(300), nullable=True)
    about_company = Column(Text, nullable=True)
    
