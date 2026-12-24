import os
import random
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from dependencies import (
    NotificationService,
    display_name,
    get_current_user,
    get_db,
    get_logged_in_teacher,
    require_permission,
    resolve_notification_recipient,
    resolve_participant_keys,
)
from models import Conversation, ConversationParticipant, Course, Enrollment, GapConversationState, GapMessageMeta, Message, Student, Teacher, User
from services.gap_contacts import gap_contacts
from storage import storage_dir, storage_path

router = APIRouter()

# Secure Storage Configuration for Messenger Attachments
# FIX(storage): ریشهٔ واحد فایل‌ها (پیش‌فرض داخل پروژه) — به‌جای مسیر مطلق ماشین توسعه‌دهنده.
UPLOAD_DIR = storage_dir("messages")

# Size limit: 10 MB
MAX_FILE_SIZE = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".xlsx"}

def sanitize_filename(filename: str) -> str:
    name, ext = os.path.splitext(filename)
    name = re.sub(r'[^a-zA-Z0-9_\u0600-\u06FF]', '_', name)
    return f"{name}_{random.randint(1000, 9999)}{ext.lower()}"

def validate_file(file: UploadFile) -> str:
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="فرمت فایل مجاز نیست.")
    return ext

# Pydantic Schemas
class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=100)
    type: str
    participant_ids: list[int] = Field(max_length=30)
    participant_roles: list[str] = Field(max_length=30)

class MessageSendRequest(BaseModel):
    body: str = Field(max_length=4000)
    client_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{16,80}$')
    reply_to_id: int | None = Field(default=None, gt=0)


class BroadcastMessageRequest(BaseModel):
    target_type: str  # "class", "everyone"
    target_id: int | None = None  # e.g., class_id if target_type == "class"
    body: str

def message_keys(db: Session, session, role: str) -> list[int] | None:
    if role != 'teacher':
        return resolve_participant_keys(db, session, role)
    if not session:
        return None
    # Teacher.id and User.id are different namespaces; never use the latter as a participant ID.
    if session.teacher_id:
        teacher = db.get(Teacher, session.teacher_id)
    else:
        account = db.get(User, session.user_id)
        teacher = db.query(Teacher).filter(Teacher.mobile == account.username).first() if account and account.username else None
    if not teacher or teacher.is_deleted or teacher.is_suspended:
        return None
    return [teacher.id]


def gap_display_name(db: Session, role: str, user_id: int) -> str:
    if role == 'teacher':
        return display_name(db.get(Teacher, user_id), 'معلم')
    if role in ('admin', 'secretary'):
        account = db.get(User, user_id)
        return ((account.full_name or '').strip() if account else '') or 'مدیریت آموزشگاه'
    return display_name(db.get(Student, user_id), 'کاربر')


def member(db: Session, conversation_id: int, keys: list[int], role: str) -> bool:
    return db.query(ConversationParticipant.id).filter_by(conversation_id=conversation_id, role=role).filter(
        ConversationParticipant.user_id.in_(keys)).first() is not None


class GapStateUpdate(BaseModel):
    read_through: int | None = Field(default=None, gt=0)
    muted: bool | None = None


@router.post('/messages/conversations/{id}/state')
def update_gap_state(id: int, req: GapStateUpdate, authorization: str | None = Header(None),
                     db: Session = Depends(get_db), role: str = Depends(require_permission('messages.read'))):
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys or not member(db, id, keys, role):
        raise HTTPException(403, 'عضو این گفت‌وگو نیستید')
    if req.muted is None and req.read_through is None:
        raise HTTPException(422, 'تغییری برای ثبت مشخص نشده است')
    updates = {}
    if req.muted is not None:
        updates['muted'] = req.muted
    if req.read_through is not None:
        cursor = db.get(Message, req.read_through)
        if not cursor or cursor.conversation_id != id:
            raise HTTPException(422, 'نشان خواندن به این گفت‌وگو تعلق ندارد')
        updates['last_read_id'] = func.max(GapConversationState.last_read_id, cursor.id)
    query = sqlite_insert(GapConversationState).values(conversation_id=id, user_id=keys[0], role=role,
        last_read_id=req.read_through or 0, muted=req.muted or False)
    db.execute(query.on_conflict_do_update(index_elements=['conversation_id', 'user_id', 'role'], set_=updates))
    db.commit()
    state = db.get(GapConversationState, (id, keys[0], role))
    return {'muted': state.muted, 'last_read_id': state.last_read_id}


# --- 1. View My Conversations List ---
@router.get("/messages/conversations")
def get_my_conversations(
    gap: bool = False,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    role: str = Depends(require_permission("messages.read"))
):
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")
    user_id = keys[0]

    # Find all conversations where current user is participant
    parts = db.query(ConversationParticipant).filter(ConversationParticipant.user_id.in_(keys), ConversationParticipant.role == role).all()
    conv_ids = [p.conversation_id for p in parts]

    convs = db.query(Conversation).filter(Conversation.id.in_(conv_ids)).all()

    result = []
    for c in convs:
        # Get last message
        last_msg = db.query(Message).filter(Message.conversation_id == c.id, Message.is_deleted == False).order_by(desc(Message.id)).first()
        snippet = last_msg.body if last_msg else "هنوز پیامی ارسال نشده است"
        last_time = last_msg.created_at.strftime("%Y/%m/%d %H:%M") if last_msg else c.created_at.strftime("%Y/%m/%d %H:%M")

        # Pinned check
        pinned_list = (c.pinned_by or "").split(",")
        is_pinned = f"{user_id}_{role}" in pinned_list

        row = {
            "id": c.id, "title": c.title or "گفتگوی خصوصی", "type": c.type,
            "last_message": snippet, "last_time": last_time, "is_pinned": is_pinned,
        }
        if gap:
            state = db.get(GapConversationState, (c.id, keys[0], role))
            row['is_muted'] = bool(state and state.muted)
            row['unread_count'] = db.query(Message).filter(
                Message.conversation_id == c.id, Message.is_deleted.is_not(True),
                Message.id > (state.last_read_id if state else 0),
                ~and_(Message.sender_role == role, Message.sender_id.in_(keys)),
            ).count()
            if c.type == 'private':
                other = db.query(ConversationParticipant).filter_by(conversation_id=c.id).filter(
                    ~and_(ConversationParticipant.role == role, ConversationParticipant.user_id.in_(keys)),
                ).all()
                if len(other) == 1:
                    row['title'] = gap_display_name(db, other[0].role, other[0].user_id)
        result.append(row)

    return sorted(result, key=lambda x: (x["is_pinned"], x["last_time"]), reverse=True)

@router.get("/messages/contacts")
def get_gap_contacts(
    db: Session = Depends(get_db),
    role: str = Depends(require_permission("messages.send")),
    actor: User = Depends(get_current_user),
):
    return gap_contacts(db, actor, role)


# --- 2. Start a private conversation or an administrator-managed group ---
@router.post("/messages/conversations/create")
def create_conversation(
    req: ConversationCreateRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    role: str = Depends(require_permission("messages.send")),
    actor: User = Depends(get_current_user),
):
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys:
        raise HTTPException(401, "نشست معتبر نیست؛ لطفاً دوباره وارد شوید")
    if len(req.participant_ids) != len(req.participant_roles):
        raise HTTPException(422, detail={"code": "recipient_information_incomplete", "message": "اطلاعات را تکمیل کنید"})

    members = list(zip(req.participant_roles, req.participant_ids))
    allowed = {(row["role"], row["id"]): row["name"] for row in gap_contacts(db, actor, role)}
    if any(member not in allowed for member in members):
        raise HTTPException(403, 'یک یا چند مخاطب در محدودهٔ مجاز شما نیستند')
    if len(set(members)) != len(members):
        raise HTTPException(422, 'هر مخاطب فقط یک بار قابل انتخاب است')
    title = (req.title or '').strip()
    if req.type == 'group':
        if role != 'admin':
            raise HTTPException(403, 'ساخت گروه فقط برای مدیر مجاز است')
        if not title or len(members) < 2:
            raise HTTPException(422, 'نام گروه و دست‌کم دو عضو را انتخاب کنید')
    elif req.type == 'private':
        if len(members) != 1:
            raise HTTPException(422, 'برای گفت‌وگوی خصوصی یک مخاطب انتخاب کنید')
        other_role, other_id = members[0]
        own = db.query(ConversationParticipant.conversation_id).filter(
            ConversationParticipant.user_id == keys[0], ConversationParticipant.role == role,
        )
        other = db.query(ConversationParticipant.conversation_id).filter(
            ConversationParticipant.user_id == other_id, ConversationParticipant.role == other_role,
        )
        existing = db.query(Conversation).filter(Conversation.type == 'private', Conversation.id.in_(own),
                                                   Conversation.id.in_(other)).order_by(Conversation.id).first()
        if existing:
            return {'message': 'گفت‌وگو موجود است', 'conversation_id': existing.id}
        title = allowed[members[0]]
    else:
        raise HTTPException(422, 'نوع گفت‌وگو معتبر نیست')

    new_conv = Conversation(title=title, type=req.type)
    db.add(new_conv)
    db.flush()
    db.add_all([ConversationParticipant(conversation_id=new_conv.id, user_id=uid, role=r)
                for r, uid in [(role, keys[0]), *members]])
    db.commit()
    return {'message': 'گفتگو با موفقیت آغاز شد', 'conversation_id': new_conv.id}


# --- 3. View Conversation Message History ---
@router.get("/messages/conversations/{id}/history")
def get_conversation_history(
    id: int,
    gap: bool = False,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    role: str = Depends(require_permission("messages.read"))
):
    if not authorization or len(authorization.split()) != 2:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")

    # Safety Check: Verify user is participant
    is_part = db.query(ConversationParticipant).filter(ConversationParticipant.conversation_id == id, ConversationParticipant.user_id.in_(keys), ConversationParticipant.role == role).first()
    if not is_part:
        raise HTTPException(status_code=403, detail="شما مجاز به مشاهده پیام‌های این گفتگو نیستید (IDOR)")

    msgs = db.query(Message).filter(Message.conversation_id == id, Message.is_deleted == False).order_by(Message.id.asc()).all()
    result = []
    meta = {row.message_id: row for row in db.query(GapMessageMeta).filter_by(conversation_id=id)} if gap else {}
    by_id = {msg.id: msg for msg in msgs} if gap else {}
    for m in msgs:
        row = {"id": m.id, "sender_id": m.sender_id, "sender_role": m.sender_role,
               "body": m.body, "attachment": m.attachment, "created_at": m.created_at.strftime("%Y/%m/%d %H:%M")}
        if gap:
            row['is_self'] = m.sender_role == role and m.sender_id in keys
            row['sender_name'] = gap_display_name(db, m.sender_role, m.sender_id)
            details = meta.get(m.id)
            if details and details.reply_to_id:
                original = by_id.get(details.reply_to_id)
                row['reply_preview'] = (original.body or '')[:120] if original else 'پیام اصلی در دسترس نیست'
        result.append(row)
    return result

# --- 4. Send Message ---
@router.post("/messages/conversations/{id}/send")
def send_message(
    id: int,
    req: MessageSendRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    role: str = Depends(require_permission("messages.send"))
):
    if not req.body or not req.body.strip():
        raise HTTPException(status_code=400, detail="متن پیام نمی‌تواند خالی باشد")
    if not authorization or len(authorization.split()) != 2:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")

    # Safety Check: Verify user is participant
    is_part = db.query(ConversationParticipant).filter(ConversationParticipant.conversation_id == id, ConversationParticipant.user_id.in_(keys), ConversationParticipant.role == role).first()
    if not is_part:
        raise HTTPException(status_code=403, detail="شما مجاز به ارسال پیام در این گفتگو نیستید (IDOR)")

    conv = db.get(Conversation, id)
    if req.client_id and (not conv or conv.type == 'broadcast'):
        raise HTTPException(403, 'این اطلاعیه فقط خواندنی است')

    def repeated():
        return db.query(GapMessageMeta).filter_by(conversation_id=id, sender_id=keys[0], sender_role=role,
                                                  client_id=req.client_id).first() if req.client_id else None

    def duplicate_response(previous):
        old = db.get(Message, previous.message_id)
        if old is None or old.body != req.body or previous.reply_to_id != req.reply_to_id:
            raise HTTPException(409, 'این شناسه قبلاً برای متن یا پاسخ دیگری استفاده شده است')
        return {'message': 'پیام با موفقیت ارسال شد'}

    previous = repeated()
    if previous:
        return duplicate_response(previous)
    if req.reply_to_id:
        original = db.get(Message, req.reply_to_id)
        if not original or original.conversation_id != id or original.is_deleted:
            raise HTTPException(422, 'پیام اصلی در این گفت‌وگو در دسترس نیست')
    new_msg = Message(conversation_id=id, sender_id=keys[0], sender_role=role, body=req.body)
    try:
        db.add(new_msg)
        if req.client_id or req.reply_to_id:
            db.flush()
            db.add(GapMessageMeta(message_id=new_msg.id, conversation_id=id, sender_id=keys[0], sender_role=role,
                                  client_id=req.client_id, reply_to_id=req.reply_to_id))
        db.commit()
    except IntegrityError:
        db.rollback()
        previous = repeated()
        if previous:
            return duplicate_response(previous)
        raise

    notify_message(db, id, keys, role, req.body, gap=bool(req.client_id))
    return {"message": "پیام با موفقیت ارسال شد"}


def notify_message(db: Session, id: int, keys: list[int], role: str, body: str, *, gap: bool):
    other_parts = db.query(ConversationParticipant).filter(
        ConversationParticipant.conversation_id == id,
        ~and_(
            ConversationParticipant.user_id.in_(keys),
            ConversationParticipant.role == role,
        ),
    ).all()
    for p in other_parts:
        rid = resolve_notification_recipient(db, p.user_id, p.role)
        if rid is None:
            continue
        NotificationService.send_notification(
            db=db,
            recipient_user_id=rid,
            recipient_role=p.role,
            type="message",
            title="📩 پیام جدید",
            body="پیام جدیدی در خوارزمی‌گپ دارید." if gap else f"پیام جدیدی برای شما ارسال شد: {body[:30]}...",
            data={"conversation_id": id} if gap else None,
            notify_push=not bool((preference := db.get(GapConversationState, (id, p.user_id, p.role))) and preference.muted),
        )

GAP_ATTACHMENT_LIMIT = 5 * 1024 * 1024
GAP_ATTACHMENT_TYPES = {"pdf": "application/pdf", "jpg": "image/jpeg", "png": "image/png"}


def gap_attachment_ext(content: bytes) -> str:
    for magic, ext in [(b"%PDF-", "pdf"), (b"\xff\xd8\xff", "jpg"), (b"\x89PNG\r\n\x1a\n", "png")]:
        if content.startswith(magic):
            return ext
    raise HTTPException(415, 'فقط PDF و تصویر JPEG یا PNG مجاز است')


@router.post('/messages/conversations/{id}/attachment')
def send_gap_attachment(id: int, file: UploadFile = File(...), client_id: str = Form(...),
                        authorization: str | None = Header(None), db: Session = Depends(get_db),
                        role: str = Depends(require_permission('messages.send'))):
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    conv = db.get(Conversation, id)
    if role not in ('admin', 'teacher') or not keys or not conv or conv.type not in ('private', 'group') or not member(db, id, keys, role):
        raise HTTPException(403, 'ارسال فایل در این گفت‌وگو مجاز نیست')
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,80}', client_id):
        raise HTTPException(422, 'شناسهٔ درخواست معتبر نیست')

    def prior_file():
        meta = db.query(GapMessageMeta).filter_by(conversation_id=id, sender_id=keys[0], sender_role=role, client_id=client_id).first()
        return db.get(Message, meta.message_id) if meta else None

    content = file.file.read(GAP_ATTACHMENT_LIMIT + 1)
    if len(content) > GAP_ATTACHMENT_LIMIT:
        raise HTTPException(413, 'حداکثر حجم فایل ۵ مگابایت است')
    ext = gap_attachment_ext(content)
    name = re.split(r"[/\\]", file.filename or '')[-1]
    name = ''.join(c for c in name if c.isprintable()).strip()[:120] or f'پیوست.{ext}'
    sent = prior_file()
    if sent:
        if not sent.attachment or sent.body != name or Path(storage_path('gap-private', sent.attachment)).read_bytes() != content:
            raise HTTPException(409, 'این درخواست برای فایل دیگری ثبت شده است')
        return {'message': 'فایل قبلاً ثبت شده است'}

    key = f'{uuid4().hex}.{ext}'
    path = Path(storage_dir('gap-private'), key)
    try:
        with path.open('xb') as output:
            output.write(content)
        row = Message(conversation_id=id, sender_id=keys[0], sender_role=role, body=name, attachment=key)
        db.add(row)
        db.flush()
        db.add(GapMessageMeta(message_id=row.id, conversation_id=id, sender_id=keys[0], sender_role=role, client_id=client_id))
        db.commit()
    except IntegrityError:
        db.rollback()
        path.unlink(missing_ok=True)
        sent = prior_file()
        if sent and sent.attachment and sent.body == name and Path(storage_path('gap-private', sent.attachment)).read_bytes() == content:
            return {'message': 'فایل قبلاً ثبت شده است'}
        raise HTTPException(409, 'ثبت فایل با این شناسه کامل نشد') from None
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    notify_message(db, id, keys, role, name, gap=True)
    return {'message': 'فایل ارسال شد'}


@router.get('/messages/{id}/attachment')
def get_gap_attachment(id: int, authorization: str | None = Header(None), db: Session = Depends(get_db),
                       role: str = Depends(require_permission('messages.read'))):
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    msg = db.get(Message, id)
    if not keys or not msg or msg.is_deleted or not member(db, msg.conversation_id, keys, role):
        raise HTTPException(404, 'فایل قابل دسترسی نیست')
    key = msg.attachment or ''
    if not re.fullmatch(r'[a-f0-9]{32}\.(pdf|jpg|png)', key):
        raise HTTPException(404, 'فایل قابل دسترسی نیست')
    path = Path(storage_path('gap-private', key))
    if not path.is_file():
        raise HTTPException(404, 'فایل قابل دسترسی نیست')
    return FileResponse(path, media_type=GAP_ATTACHMENT_TYPES[path.suffix[1:]], filename=msg.body,
                        headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


# --- 5. Soft Delete Message ---
@router.delete("/messages/{id}")
def delete_own_message(
    id: int,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    role: str = Depends(require_permission("messages.send"))
):
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")

    msg = db.query(Message).filter(Message.id == id, Message.sender_id.in_(keys), Message.sender_role == role).first()
    if not msg:
        raise HTTPException(status_code=404, detail="پیام یافت نشد یا شما فرستنده آن نیستید")

    msg.is_deleted = True
    db.commit()
    return {"message": "پیام با موفقیت حذف شد"}

# --- 6. Broadcast Message ---
@router.post("/messages/broadcast")
def send_broadcast_message(
    req: BroadcastMessageRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    # FIX (L14/Y2-F1): پرمیژن جدا — شاگرد/ولی (و نقش ناشناخته) 403؛ DMهای شاگرد روی messages.send دست‌نخورده
    role: str = Depends(require_permission("messages.broadcast"))
):
    if not req.body or not req.body.strip():
        raise HTTPException(status_code=400, detail="متن پیام نمی‌تواند خالی باشد")
    if req.target_type not in {"everyone", "class"}:
        raise HTTPException(status_code=400, detail="نوع گیرنده پیام گروهی نامعتبر است")
    if not authorization or len(authorization.split()) != 2:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")

    # Generate broad conversation
    conv = Conversation(title="اعلان عمومی", type="broadcast")
    db.add(conv)
    db.flush()

    # Add sender
    self_part = ConversationParticipant(conversation_id=conv.id, user_id=keys[0], role=role)
    db.add(self_part)

    recipients = []

    if req.target_type == "everyone":
        # All students & teachers
        students = db.query(Student).filter(Student.is_deleted == False).all()
        teachers = db.query(Teacher).filter(Teacher.is_deleted == False).all()
        for s in students:
            recipients.append((s.id, "student"))
        for t in teachers:
            recipients.append((t.id, "teacher"))
    elif req.target_type == "class":
        # The Android broadcast card has no class selector yet. For a teacher,
        # a missing target_id therefore means "my active classes"; the old code
        # silently created a successful-looking broadcast with zero recipients.
        course_ids = []
        if role == "teacher":
            logged_teacher = get_logged_in_teacher(db, authorization)
            if not logged_teacher:
                raise HTTPException(status_code=403, detail="معلم جاری یافت نشد")
            if req.target_id is not None:
                course = db.query(Course).filter(
                    Course.id == req.target_id,
                    Course.is_deleted == False,
                ).first()
                if not course:
                    raise HTTPException(status_code=404, detail="کلاس مورد نظر یافت نشد")
                if course.teacher_id != logged_teacher.id:
                    raise HTTPException(status_code=403, detail="شما مجاز به ارسال پیام گروهی به شاگردان کلاس دیگران نیستید (IDOR)")
                course_ids = [course.id]
            else:
                course_ids = [course_id for course_id, in db.query(Course.id).filter(
                    Course.teacher_id == logged_teacher.id,
                    Course.is_deleted == False,
                ).all()]
        else:
            if req.target_id is None:
                raise HTTPException(status_code=400, detail="شناسه کلاس برای اطلاعیه آموزشگاه الزامی است")
            course = db.query(Course).filter(
                Course.id == req.target_id,
                Course.is_deleted == False,
            ).first()
            if not course:
                raise HTTPException(status_code=404, detail="کلاس مورد نظر یافت نشد")
            course_ids = [course.id]

        if not course_ids:
            raise HTTPException(status_code=400, detail="برای این اطلاعیه هیچ کلاس فعالی وجود ندارد")
        enrolls = db.query(Enrollment).filter(
            Enrollment.course_id.in_(course_ids),
            Enrollment.is_deleted == False,
        ).all()
        # A student enrolled in two of the teacher's classes must receive one
        # broadcast, not duplicate participants/notifications.
        recipients = list({(en.student_id, "student") for en in enrolls})

    # Add recipients
    for pid, prole in recipients:
        part = ConversationParticipant(conversation_id=conv.id, user_id=pid, role=prole)
        db.add(part)

    # Write Message
    msg = Message(
        conversation_id=conv.id,
        sender_id=keys[0],
        sender_role=role,
        body=req.body
    )
    db.add(msg)
    db.commit()

    # Send Notifications
    for pid, prole in recipients:
        rid = resolve_notification_recipient(db, pid, prole)
        if rid is None:
            continue
        NotificationService.send_notification(
            db=db,
            recipient_user_id=rid,
            recipient_role=prole,
            type="announcement",
            title="📣 اطلاعیه کلاسی جدید",
            body=req.body[:50]
        )

    return {"message": "پیام گروهی با موفقیت ارسال شد"}


# --- 7. Pin / Unpin Conversation (personal view preference, per user+role) ---
class PinToggleRequest(BaseModel):
    pinned: bool

@router.post("/messages/conversations/{id}/pin")
def toggle_conversation_pin(
    id: int,
    req: PinToggleRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
    role: str = Depends(require_permission("messages.read"))
):
    session = db.query(models.UserSession).filter(models.UserSession.token == authorization.split()[1]).first()
    keys = message_keys(db, session, role)
    if not keys:
        raise HTTPException(status_code=401, detail="نشست معتبر نیست؛ لطفاً دوباره وارد شوید")
    conv = db.query(Conversation).filter(Conversation.id == id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="گفتگو یافت نشد")
    # Safety Check: Verify user is participant (IDOR, same as history/send)
    is_part = db.query(ConversationParticipant).filter(ConversationParticipant.conversation_id == id, ConversationParticipant.user_id.in_(keys), ConversationParticipant.role == role).first()
    if not is_part:
        raise HTTPException(status_code=403, detail="شما مجاز به تغییر وضعیت این گفتگو نیستید (IDOR)")
    # FIX (H2/pin): per-user/role key set in CSV — pin is personal, not global.
    cur = set(filter(None, (conv.pinned_by or "").split(",")))
    key = f"{keys[0]}_{role}"
    if req.pinned:
        cur.add(key)
    else:
        cur.discard(key)
    conv.pinned_by = ",".join(sorted(cur)) or None
    db.commit()
    return {"is_pinned": key in cur}
