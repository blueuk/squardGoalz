"""게시글 사진: 브라우저에서 줄인 이미지를 DB 에 저장"""
from datetime import datetime, timedelta
from fastapi import HTTPException
from sqlalchemy import select, func, delete, update
from sqlalchemy.ext.asyncio import AsyncSession
from memberProfile.memberProfileService import detect_content_type
from models.TeamPost import TeamPostImageL

MAX_IMAGE_BYTES = 500 * 1024          # 브라우저에서 긴 변 1280px 로 줄여 보내므로 보통 100~300KB
MAX_IMAGES = 10                       # 글 하나에 넣을 수 있는 사진 수
MAX_TOTAL_BYTES = 300 * 1024 * 1024   # 사진이 DB(무료 512MB)를 가득 채워 앱 전체가 멈추지 않도록
UNUSED_HOURS = 24                     # 올리고 글로 등록하지 않은 사진을 지우는 시간

async def upload(db: AsyncSession, team_uid: str, data: bytes, userid: str, now: datetime) -> int:
    if not data:
        raise HTTPException(status_code=400, detail="사진이 비어 있습니다.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=400, detail="사진이 너무 큽니다. (최대 500KB)")
    content_type = detect_content_type(data)
    if not content_type:
        raise HTTPException(status_code=400, detail="WebP, JPEG, PNG 사진만 올릴 수 있습니다.")
    await db.execute(delete(TeamPostImageL).where(
        TeamPostImageL.post_seq.is_(None), TeamPostImageL.create_dt < now - timedelta(hours=UNUSED_HOURS)))
    used = (await db.execute(select(func.coalesce(func.sum(TeamPostImageL.image_size), 0)))).scalar()
    if used + len(data) > MAX_TOTAL_BYTES:
        raise HTTPException(status_code=400, detail="사진 저장 공간이 가득 찼습니다. 관리자에게 알려주세요.")
    image = TeamPostImageL(team_uid=team_uid, image=data, content_type=content_type, image_size=len(data),
                           create_id=userid, create_dt=now)
    db.add(image)
    await db.commit()
    return image.image_seq

async def attach(db: AsyncSession, post_seq: int, image_seqs: list, userid: str):
    """본문에 든 사진을 글에 연결. 이 글의 사진이거나 본인이 방금 올린 사진만 쓸 수 있음.
    글에서 뺀 사진은 로그에서 예전 내용을 볼 수 있도록 남겨 둠"""
    if len(image_seqs) > MAX_IMAGES:
        raise HTTPException(status_code=400, detail=f"사진은 글 하나에 {MAX_IMAGES}장까지 넣을 수 있습니다.")
    if not image_seqs:
        return
    rows = (await db.execute(select(TeamPostImageL.image_seq, TeamPostImageL.post_seq, TeamPostImageL.create_id).where(
        TeamPostImageL.image_seq.in_(image_seqs)))).all()
    usable = {r.image_seq for r in rows if r.post_seq == post_seq or (r.post_seq is None and r.create_id == userid)}
    if usable != set(image_seqs):
        raise HTTPException(status_code=400, detail="없거나 쓸 수 없는 사진이 있습니다. 사진을 다시 넣어주세요.")
    await db.execute(update(TeamPostImageL).where(
        TeamPostImageL.image_seq.in_(image_seqs), TeamPostImageL.post_seq.is_(None)).values(post_seq=post_seq))

async def get(db: AsyncSession, image_seq: int) -> TeamPostImageL:
    image = await db.get(TeamPostImageL, image_seq)
    if not image:
        raise HTTPException(status_code=404, detail="사진이 없습니다.")
    return image
