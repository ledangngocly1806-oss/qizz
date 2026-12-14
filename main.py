import os, json, secrets, string
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, String, Text, Boolean, DateTime, ForeignKey, Integer, Float
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, relationship

BASE = Path(__file__).parent
UPLOADS = BASE / 'uploads'
UPLOADS.mkdir(exist_ok=True)
DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///./quiz_master.db')
if DATABASE_URL.startswith('postgres://'):
    DATABASE_URL = DATABASE_URL.replace('postgres://', 'postgresql://', 1)
connect_args = {'check_same_thread': False} if DATABASE_URL.startswith('sqlite') else {}
engine = create_engine(DATABASE_URL, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

class Base(DeclarativeBase): pass
class Exam(Base):
    __tablename__ = 'exams'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(240))
    duration: Mapped[int] = mapped_column(Integer, default=0)
    questions: Mapped[str] = mapped_column(Text)
    source_name: Mapped[str] = mapped_column(String(300), default='')
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    submissions: Mapped[list['Submission']] = relationship(back_populates='exam')
class Submission(Base):
    __tablename__ = 'submissions'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey('exams.id'))
    student_name: Mapped[str] = mapped_column(String(180))
    answers: Mapped[str] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float, default=0)
    total: Mapped[float] = mapped_column(Float, default=0)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    exam: Mapped[Exam] = relationship(back_populates='submissions')
Base.metadata.create_all(engine)

app = FastAPI(title='QUIZ MASTER', version='1.0.0')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', '1806')
def admin_guard(password: Optional[str]):
    if not secrets.compare_digest(password or '', ADMIN_PASSWORD):
        raise HTTPException(401, 'Mật khẩu quản trị không đúng.')

def safe_exam(exam: Exam):
    qs = json.loads(exam.questions)
    clean = []
    for q in qs:
        clean.append({k:v for k,v in q.items() if k not in ('correct','answerKey')})
    return {'id': exam.id, 'slug': exam.slug, 'title': exam.title, 'duration': exam.duration, 'questions': clean}

@app.get('/api/health')
def health(): return {'status':'ok','app':'QUIZ MASTER'}

@app.post('/api/upload')
async def upload_source(file: UploadFile = File(...), x_admin_password: Optional[str] = Header(None)):
    admin_guard(x_admin_password)
    suffix = Path(file.filename or '').suffix.lower()
    if suffix not in {'.pdf','.png','.jpg','.jpeg','.webp','.docx','.doc'}:
        raise HTTPException(400, 'Chỉ hỗ trợ PDF, Word hoặc ảnh.')
    content = await file.read()
    if len(content) > 35 * 1024 * 1024:
        raise HTTPException(413, 'Tệp vượt quá 35 MB.')
    name = secrets.token_hex(12) + suffix
    (UPLOADS / name).write_bytes(content)
    return {'filename': name, 'source_name': file.filename, 'url': f'/uploads/{name}'}

class ExamIn(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    duration: int = Field(default=0, ge=0, le=600)
    source_name: str = ''
    questions: list[dict] = Field(min_length=1)

@app.post('/api/exams')
def create_exam(data: ExamIn, x_admin_password: Optional[str] = Header(None)):
    admin_guard(x_admin_password)
    if len(data.questions) > 300: raise HTTPException(400, 'Tối đa 300 câu hỏi.')
    db = SessionLocal()
    try:
        slug = secrets.token_urlsafe(7).replace('-', '').replace('_', '')[:10]
        exam = Exam(slug=slug, title=data.title, duration=data.duration, source_name=data.source_name, questions=json.dumps(data.questions, ensure_ascii=False), published=False)
        db.add(exam); db.commit(); db.refresh(exam)
        return {'id': exam.id, 'slug': exam.slug, 'published': False}
    finally: db.close()

@app.post('/api/exams/{slug}/publish')
def publish_exam(slug: str, x_admin_password: Optional[str] = Header(None)):
    admin_guard(x_admin_password); db=SessionLocal()
    try:
        exam=db.query(Exam).filter_by(slug=slug).first()
        if not exam: raise HTTPException(404,'Không tìm thấy đề.')
        exam.published=True; db.commit()
        return {'published':True,'url':f'/exam/{slug}'}
    finally: db.close()

@app.get('/api/exams/{slug}')
def get_exam(slug: str):
    db=SessionLocal()
    try:
        exam=db.query(Exam).filter_by(slug=slug, published=True).first()
        if not exam: raise HTTPException(404,'Đề thi không tồn tại hoặc chưa được xuất bản.')
        return safe_exam(exam)
    finally: db.close()

class SubmitIn(BaseModel):
    student_name: str = Field(min_length=1, max_length=180)
    answers: dict
@app.post('/api/exams/{slug}/submit')
def submit_exam(slug: str, data: SubmitIn):
    db=SessionLocal()
    try:
        exam=db.query(Exam).filter_by(slug=slug, published=True).first()
        if not exam: raise HTTPException(404,'Không tìm thấy đề thi.')
        qs=json.loads(exam.questions); earned=0.0; total=0.0; details=[]
        for i,q in enumerate(qs):
            pts=float(q.get('points',1) or 1); total += pts
            given=data.answers.get(str(i)); correct=q.get('correct')
            ok=False
            if q.get('type')=='tf':
                expected=correct if isinstance(correct,dict) else {}
                got=given if isinstance(given,dict) else {}
                keys=['a','b','c','d'][:len(expected)]
                ok=bool(keys) and all(str(got.get(k,'' )).lower()==str(expected.get(k,'')).lower() for k in keys)
            elif q.get('type')=='short':
                expected=str(correct or '').strip().lower()
                accepted=[x.strip().lower() for x in expected.split('|') if x.strip()]
                ok=str(given or '').strip().lower() in accepted and bool(accepted)
            else: ok=str(given or '')==str(correct or '') and bool(correct)
            if ok: earned += pts
            details.append({'index':i,'correct':ok,'points':pts if ok else 0})
        score=round(earned/total*10,2) if total else 0
        sub=Submission(exam_id=exam.id, student_name=data.student_name.strip(), answers=json.dumps(data.answers,ensure_ascii=False), score=score,total=total)
        db.add(sub); db.commit(); db.refresh(sub)
        return {'submitted':True,'score':score,'earned':earned,'total':total,'details':details,'submission_id':sub.id}
    finally: db.close()

@app.get('/api/admin/exams')
def admin_exams(x_admin_password: Optional[str] = Header(None)):
    admin_guard(x_admin_password); db=SessionLocal()
    try:
        return [{'slug':e.slug,'title':e.title,'published':e.published,'created_at':e.created_at.isoformat(),'questions':len(json.loads(e.questions)),'submissions':len(e.submissions)} for e in db.query(Exam).order_by(Exam.id.desc()).all()]
    finally: db.close()
@app.get('/api/admin/exams/{slug}/results')
def admin_results(slug: str, x_admin_password: Optional[str] = Header(None)):
    admin_guard(x_admin_password); db=SessionLocal()
    try:
        e=db.query(Exam).filter_by(slug=slug).first()
        if not e: raise HTTPException(404,'Không tìm thấy đề.')
        return [{'id':s.id,'name':s.student_name,'score':s.score,'earned':s.total and round(s.score*s.total/10,2),'submitted_at':s.submitted_at.isoformat()} for s in e.submissions]
    finally: db.close()

app.mount('/uploads', StaticFiles(directory=UPLOADS), name='uploads')
app.mount('/static', StaticFiles(directory=BASE/'static'), name='static')
@app.get('/exam/{slug}')
def student_page(slug: str): return FileResponse(BASE/'static'/'index.html')
@app.get('/')
def home(): return FileResponse(BASE/'static'/'index.html')
