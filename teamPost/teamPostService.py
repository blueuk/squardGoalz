from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, Request
from sqlalchemy import select, func, delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from auth import get_session_userid, has_permission
from models.UserB import UserB
from models.TeamMemberL import TeamMemberL
from models.TeamPost import TeamPostL, TeamPostCommentL, TeamPostLikeL, TeamPostViewL, TeamPostH, TeamPostPollL
from teamPost import teamPostRequest, pollService, postImageService, richText

MANAGE = 'post.manage'  # 관리자 전용: 공지 등록, 상단 고정, 다른 사람 글·덧글 삭제, 로그 조회
TITLE_MAX = 100
CONTENT_MAX = 5000  # 서식을 뺀 글자 수
HTML_MAX = 100000
COMMENT_MAX = 500
LOG_LIMIT = 100
KST = timezone(timedelta(hours=9))

class Viewer:
    """요청한 사람: 계정, 화면에 보일 이름, 게시판 관리 권한"""
    def __init__(self, userid: str, name: str, manager: bool):
        self.userid = userid
        self.name = name
        self.manager = manager

def _now() -> datetime:
    """작성일시를 화면에 그대로 보여주므로 서버 시간대와 상관없이 한국시간으로 저장"""
    return datetime.now(KST).replace(tzinfo=None, microsecond=0)

async def get_viewer(request: Request, db: AsyncSession, team_uid: str) -> Viewer:
    """로그인 + 팀 선수 명단에 연결된 회원(또는 관리자)만 게시판을 쓸 수 있음"""
    userid = get_session_userid(request)
    member_name = (await db.execute(select(TeamMemberL.member_name).where(
        TeamMemberL.team_uid == team_uid, TeamMemberL.user_id == userid, TeamMemberL.terminate_dt.is_(None),
    ).limit(1))).scalar()
    manager = await has_permission(db, userid, MANAGE)
    if member_name is None and not manager:
        raise HTTPException(status_code=403, detail="팀 회원만 이용할 수 있습니다.")
    name = member_name or (await db.execute(select(UserB.username).where(UserB.userid == userid))).scalar()
    return Viewer(userid, name or '알 수 없음', manager)

async def _post(db: AsyncSession, post_seq: int) -> TeamPostL:
    post = (await db.execute(select(TeamPostL).where(
        TeamPostL.post_seq == post_seq, TeamPostL.delete_yn == 'N'))).scalars().first()
    if not post:
        raise HTTPException(status_code=404, detail="삭제되었거나 없는 게시글입니다.")
    return post

async def _comment(db: AsyncSession, comment_seq: int) -> TeamPostCommentL:
    comment = (await db.execute(select(TeamPostCommentL).where(
        TeamPostCommentL.comment_seq == comment_seq, TeamPostCommentL.delete_yn == 'N'))).scalars().first()
    if not comment:
        raise HTTPException(status_code=404, detail="삭제되었거나 없는 덧글입니다.")
    return comment

def _text(value: str, label: str, limit: int) -> str:
    value = value.strip()
    if not value:
        raise HTTPException(status_code=400, detail=f"{label}을 입력해주세요.")
    if len(value) > limit:
        raise HTTPException(status_code=400, detail=f"{label}은 {limit}자까지 쓸 수 있습니다.")
    return value

def _log(db: AsyncSession, post: TeamPostL, action_cd: str, viewer: Viewer):
    db.add(TeamPostH(
        team_uid=post.team_uid, post_seq=post.post_seq, action_cd=action_cd, category_cd=post.category_cd,
        title=post.title, content=post.content, html_yn=post.html_yn, create_id=viewer.userid, create_name=viewer.name, create_dt=_now(),
    ))

async def _like_count(db: AsyncSession, target_cd: str, target_seq: int) -> int:
    return (await db.execute(select(func.count()).select_from(TeamPostLikeL).where(
        TeamPostLikeL.target_cd == target_cd, TeamPostLikeL.target_seq == target_seq))).scalar()

async def _summaries(db: AsyncSession, posts: list) -> list:
    """목록·상세 공통: 조회·좋아요·덧글 수를 한 번에 붙임"""
    seqs = [p.post_seq for p in posts]
    if not seqs:
        return []
    views = dict((await db.execute(select(TeamPostViewL.post_seq, func.count()).where(
        TeamPostViewL.post_seq.in_(seqs)).group_by(TeamPostViewL.post_seq))).all())
    likes = dict((await db.execute(select(TeamPostLikeL.target_seq, func.count()).where(
        TeamPostLikeL.target_cd == 'post', TeamPostLikeL.target_seq.in_(seqs)).group_by(TeamPostLikeL.target_seq))).all())
    comments = dict((await db.execute(select(TeamPostCommentL.post_seq, func.count()).where(
        TeamPostCommentL.post_seq.in_(seqs), TeamPostCommentL.delete_yn == 'N').group_by(TeamPostCommentL.post_seq))).all())
    polls = set((await db.execute(select(TeamPostPollL.post_seq).where(TeamPostPollL.post_seq.in_(seqs)))).scalars().all())
    return [{
        'post_seq': p.post_seq, 'category_cd': p.category_cd, 'title': p.title, 'pinned': p.pin_yn == 'Y',
        'writer_name': p.create_name or '알 수 없음', 'create_dt': p.create_dt, 'update_dt': p.update_dt,
        'view_count': views.get(p.post_seq, 0), 'like_count': likes.get(p.post_seq, 0), 'comment_count': comments.get(p.post_seq, 0),
        'has_poll': p.post_seq in polls,
    } for p in posts]

async def get_list(db: AsyncSession, req: teamPostRequest.PostListRequest):
    """고정 글 먼저, 그다음 최신순"""
    where = [TeamPostL.team_uid == req.team_uid, TeamPostL.delete_yn == 'N']
    if req.category_cd:
        where.append(TeamPostL.category_cd == req.category_cd)
    total = (await db.execute(select(func.count()).select_from(TeamPostL).where(*where))).scalar()
    posts = (await db.execute(
        select(TeamPostL).where(*where).order_by(TeamPostL.pin_yn.desc(), TeamPostL.post_seq.desc())
        .offset(req.offset).limit(req.limit)
    )).scalars().all()
    return {'total': total, 'items': await _summaries(db, posts)}

async def get_detail(request: Request, db: AsyncSession, post_seq: int):
    post = await _post(db, post_seq)
    viewer = await get_viewer(request, db, post.team_uid)
    comments = (await db.execute(select(TeamPostCommentL).where(
        TeamPostCommentL.post_seq == post_seq, TeamPostCommentL.delete_yn == 'N',
    ).order_by(TeamPostCommentL.comment_seq.asc()))).scalars().all()
    seqs = [c.comment_seq for c in comments]
    likes, mine = {}, set()
    if seqs:
        is_comment = [TeamPostLikeL.target_cd == 'comment', TeamPostLikeL.target_seq.in_(seqs)]
        likes = dict((await db.execute(select(TeamPostLikeL.target_seq, func.count()).where(*is_comment)
                                       .group_by(TeamPostLikeL.target_seq))).all())
        mine = set((await db.execute(select(TeamPostLikeL.target_seq).where(
            *is_comment, TeamPostLikeL.userid == viewer.userid))).scalars().all())
    liked = await db.get(TeamPostLikeL, ('post', post_seq, viewer.userid)) is not None
    own = post.create_id == viewer.userid
    return {
        **(await _summaries(db, [post]))[0],
        'content': post.content,
        'html': post.html_yn == 'Y',
        'poll': await pollService.get(db, post_seq, viewer.userid, _now()),
        'liked': liked,
        'can_edit': own and (post.category_cd != 'notice' or viewer.manager),
        'can_delete': own or viewer.manager,
        'can_pin': viewer.manager,
        'comments': [{
            'comment_seq': c.comment_seq, 'content': c.content, 'writer_name': c.create_name or '알 수 없음',
            'create_dt': c.create_dt, 'update_dt': c.update_dt,
            'like_count': likes.get(c.comment_seq, 0), 'liked': c.comment_seq in mine,
            'can_edit': c.create_id == viewer.userid, 'can_delete': c.create_id == viewer.userid or viewer.manager,
        } for c in comments],
    }

async def add_view(request: Request, db: AsyncSession, post_seq: int) -> int:
    """읽음 기록: 같은 사람은 한 번만 셈"""
    post = await _post(db, post_seq)
    viewer = await get_viewer(request, db, post.team_uid)
    await db.execute(insert(TeamPostViewL).values(
        post_seq=post_seq, userid=viewer.userid, create_dt=_now()).on_conflict_do_nothing())
    await db.commit()
    return (await db.execute(select(func.count()).select_from(TeamPostViewL).where(TeamPostViewL.post_seq == post_seq))).scalar()

async def save(request: Request, db: AsyncSession, req: teamPostRequest.PostSaveRequest) -> int:
    title = _text(req.title, '제목', TITLE_MAX)
    if req.html:
        if len(req.content) > HTML_MAX:
            raise HTTPException(status_code=400, detail="본문 서식이 너무 많습니다. 서식을 줄여주세요.")
        cleaned = richText.clean(req.content)
        content, images = cleaned.html, cleaned.images
        if cleaned.text.strip() or not cleaned.media:  # 사진이나 영상만 있는 글은 글자가 없어도 됨
            _text(cleaned.text, '본문', CONTENT_MAX)
    else:
        content, images = _text(req.content, '본문', CONTENT_MAX), []
    html_yn = 'Y' if req.html else 'N'
    if req.post_seq is None:
        viewer = await get_viewer(request, db, req.team_uid)
        post = TeamPostL(team_uid=req.team_uid, pin_yn='N', delete_yn='N',
                         create_id=viewer.userid, create_name=viewer.name, create_dt=_now())
    else:
        post = await _post(db, req.post_seq)
        viewer = await get_viewer(request, db, post.team_uid)
        if post.create_id != viewer.userid:
            raise HTTPException(status_code=403, detail="자신이 쓴 글만 수정할 수 있습니다.")
    if 'notice' in (req.category_cd, post.category_cd) and not viewer.manager:
        raise HTTPException(status_code=403, detail="공지사항은 관리자만 쓸 수 있습니다.")

    values = (req.category_cd, title, content, html_yn)
    if req.post_seq is None:
        post.category_cd, post.title, post.content, post.html_yn = values
        db.add(post)
        await db.flush()  # 글 번호를 받아 로그와 투표에 씀
        if req.poll:
            await pollService.save(db, post.post_seq, req.poll, _now())
        await postImageService.attach(db, post.post_seq, images, viewer.userid)
        _log(db, post, 'create', viewer)
    else:
        await postImageService.attach(db, post.post_seq, images, viewer.userid)
        poll_changed = 'poll' in req.model_fields_set and await pollService.save(db, post.post_seq, req.poll, _now())
        if poll_changed or (post.category_cd, post.title, post.content, post.html_yn) != values:
            _log(db, post, 'update', viewer)  # 바뀌기 전 내용을 보관
            post.category_cd, post.title, post.content, post.html_yn = values
            post.update_id, post.update_dt = viewer.userid, _now()
    await db.commit()
    return post.post_seq

async def remove(request: Request, db: AsyncSession, post_seq: int):
    post = await _post(db, post_seq)
    viewer = await get_viewer(request, db, post.team_uid)
    if post.create_id != viewer.userid and not viewer.manager:
        raise HTTPException(status_code=403, detail="자신이 쓴 글만 삭제할 수 있습니다.")
    _log(db, post, 'delete', viewer)
    post.delete_yn = 'Y'
    await db.commit()

async def pin(request: Request, db: AsyncSession, req: teamPostRequest.PostPinRequest):
    post = await _post(db, req.post_seq)
    viewer = await get_viewer(request, db, post.team_uid)
    if not viewer.manager:
        raise HTTPException(status_code=403, detail="상단 고정은 관리자만 할 수 있습니다.")
    pin_yn = 'Y' if req.pin else 'N'
    if post.pin_yn != pin_yn:
        post.pin_yn = pin_yn
        _log(db, post, 'pin' if req.pin else 'unpin', viewer)
    await db.commit()

async def like(request: Request, db: AsyncSession, req: teamPostRequest.PostLikeRequest):
    post_seq = req.target_seq if req.target_cd == 'post' else (await _comment(db, req.target_seq)).post_seq
    viewer = await get_viewer(request, db, (await _post(db, post_seq)).team_uid)
    if req.like:
        await db.execute(insert(TeamPostLikeL).values(
            target_cd=req.target_cd, target_seq=req.target_seq, userid=viewer.userid, create_dt=_now(),
        ).on_conflict_do_nothing())
    else:
        await db.execute(delete(TeamPostLikeL).where(
            TeamPostLikeL.target_cd == req.target_cd, TeamPostLikeL.target_seq == req.target_seq,
            TeamPostLikeL.userid == viewer.userid))
    await db.commit()
    return {'liked': req.like, 'like_count': await _like_count(db, req.target_cd, req.target_seq)}

async def vote(request: Request, db: AsyncSession, req: teamPostRequest.PollVoteRequest):
    post = await _post(db, req.post_seq)
    viewer = await get_viewer(request, db, post.team_uid)
    await pollService.vote(db, req.post_seq, req.option_seqs, viewer.userid, viewer.name, _now())
    await db.commit()
    return await pollService.get(db, req.post_seq, viewer.userid, _now())

async def upload_image(request: Request, db: AsyncSession, team_uid: str, data: bytes) -> int:
    viewer = await get_viewer(request, db, team_uid)
    return await postImageService.upload(db, team_uid, data, viewer.userid, _now())

async def get_image(request: Request, db: AsyncSession, image_seq: int):
    """팀 회원만 볼 수 있음. 글로 등록하기 전 사진은 올린 사람만, 삭제된 글의 사진은 로그를 보는 관리자만"""
    get_session_userid(request)
    image = await postImageService.get(db, image_seq)
    viewer = await get_viewer(request, db, image.team_uid)
    if image.post_seq is None:
        allowed = image.create_id == viewer.userid
    else:
        deleted = (await db.execute(select(TeamPostL.delete_yn).where(TeamPostL.post_seq == image.post_seq))).scalar() != 'N'
        allowed = viewer.manager or not deleted
    if not allowed:
        raise HTTPException(status_code=404, detail="사진이 없습니다.")
    return image

async def save_comment(request: Request, db: AsyncSession, req: teamPostRequest.CommentSaveRequest):
    content = _text(req.content, '덧글', COMMENT_MAX)
    if req.comment_seq is None:
        viewer = await get_viewer(request, db, (await _post(db, req.post_seq)).team_uid)
        db.add(TeamPostCommentL(post_seq=req.post_seq, content=content, delete_yn='N',
                                create_id=viewer.userid, create_name=viewer.name, create_dt=_now()))
    else:
        comment = await _comment(db, req.comment_seq)
        viewer = await get_viewer(request, db, (await _post(db, comment.post_seq)).team_uid)
        if comment.create_id != viewer.userid:
            raise HTTPException(status_code=403, detail="자신이 쓴 덧글만 수정할 수 있습니다.")
        if comment.content != content:
            comment.content = content
            comment.update_id, comment.update_dt = viewer.userid, _now()
    await db.commit()

async def remove_comment(request: Request, db: AsyncSession, comment_seq: int):
    comment = await _comment(db, comment_seq)
    viewer = await get_viewer(request, db, (await _post(db, comment.post_seq)).team_uid)
    if comment.create_id != viewer.userid and not viewer.manager:
        raise HTTPException(status_code=403, detail="자신이 쓴 덧글만 삭제할 수 있습니다.")
    comment.delete_yn = 'Y'
    comment.update_id, comment.update_dt = viewer.userid, _now()
    await db.commit()

async def get_logs(request: Request, db: AsyncSession, team_uid: str):
    """최근 게시글 로그 (삭제된 글 포함)"""
    viewer = await get_viewer(request, db, team_uid)
    if not viewer.manager:
        raise HTTPException(status_code=403, detail="게시글 로그는 관리자만 볼 수 있습니다.")
    rows = (await db.execute(select(TeamPostH).where(TeamPostH.team_uid == team_uid)
                             .order_by(TeamPostH.log_seq.desc()).limit(LOG_LIMIT))).scalars().all()
    return [{
        'log_seq': r.log_seq, 'post_seq': r.post_seq, 'action_cd': r.action_cd, 'category_cd': r.category_cd,
        'title': r.title, 'content': r.content, 'html': r.html_yn == 'Y', 'worker_name': r.create_name or '알 수 없음', 'create_dt': r.create_dt,
    } for r in rows]
