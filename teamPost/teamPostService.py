from datetime import datetime, timedelta, timezone
from fastapi import HTTPException, Request
from sqlalchemy import select, func, delete, exists
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from auth import ADMIN_AUTH_CD, get_session_userid
from models.UserB import UserB
from models.TeamMemberL import TeamMemberL
from models.TeamPost import TeamPostL, TeamPostCommentL, TeamPostLikeL, TeamPostViewL, TeamPostH, TeamPostPollL
from teamPost import teamPostRequest, pollService, postImageService, richText

TITLE_MAX = 100
CONTENT_MAX = 5000  # 서식을 뺀 글자 수
HTML_MAX = 100000
COMMENT_MAX = 500
LOG_LIMIT = 100
KST = timezone(timedelta(hours=9))

class Viewer:
    """요청한 사람: 계정, 화면에 보일 이름, 게시판 관리 권한(post.manage: 관리자 전용이라 역할만 보면 됨)"""
    def __init__(self, userid: str, name: str, manager: bool):
        self.userid = userid
        self.name = name
        self.manager = manager

def _now() -> datetime:
    """작성일시를 화면에 그대로 보여주므로 서버 시간대와 상관없이 한국시간으로 저장"""
    return datetime.now(KST).replace(tzinfo=None, microsecond=0)

# 서버와 DB 사이 왕복이 느리므로(한 번에 약 0.17초) 글·권한·개수를 쿼리 한 번으로 함께 읽음

def _viewer_columns(userid: str, team_uid) -> list:
    """_viewer() 에 넘길 컬럼: 팀 선수 명단의 이름, 역할, 계정 이름"""
    return [
        select(TeamMemberL.member_name).where(
            TeamMemberL.team_uid == team_uid, TeamMemberL.user_id == userid, TeamMemberL.terminate_dt.is_(None),
        ).limit(1).scalar_subquery(),
        select(UserB.auth_cd).where(UserB.userid == userid).scalar_subquery(),
        select(UserB.username).where(UserB.userid == userid).scalar_subquery(),
    ]

def _viewer(userid: str, member_name, auth_cd, username) -> Viewer:
    """팀 선수 명단에 연결된 회원(또는 관리자)만 게시판을 쓸 수 있음"""
    manager = auth_cd == ADMIN_AUTH_CD
    if member_name is None and not manager:
        raise HTTPException(status_code=403, detail="팀 회원만 이용할 수 있습니다.")
    return Viewer(userid, member_name or username or '알 수 없음', manager)

async def get_viewer(request: Request, db: AsyncSession, team_uid: str) -> Viewer:
    userid = get_session_userid(request)
    return _viewer(userid, *(await db.execute(select(*_viewer_columns(userid, team_uid)))).one())

async def _open(request: Request, db: AsyncSession, post_seq: int, *extra) -> tuple:
    """글을 읽고 권한을 확인. (글, 요청한 사람, *extra 값)"""
    userid = get_session_userid(request)
    row = (await db.execute(select(TeamPostL, *_viewer_columns(userid, TeamPostL.team_uid), *extra).where(
        TeamPostL.post_seq == post_seq, TeamPostL.delete_yn == 'N'))).first()
    if not row:
        raise HTTPException(status_code=404, detail="삭제되었거나 없는 게시글입니다.")
    return row[0], _viewer(userid, *row[1:4]), *row[4:]

async def _open_comment(request: Request, db: AsyncSession, comment_seq: int, *extra) -> tuple:
    """덧글을 읽고 권한을 확인. (덧글, 요청한 사람, *extra 값)"""
    userid = get_session_userid(request)
    row = (await db.execute(
        select(TeamPostCommentL, *_viewer_columns(userid, TeamPostL.team_uid), *extra)
        .join(TeamPostL, TeamPostL.post_seq == TeamPostCommentL.post_seq)
        .where(TeamPostCommentL.comment_seq == comment_seq, TeamPostCommentL.delete_yn == 'N', TeamPostL.delete_yn == 'N')
    )).first()
    if not row:
        raise HTTPException(status_code=404, detail="삭제되었거나 없는 덧글입니다.")
    return row[0], _viewer(userid, *row[1:4]), *row[4:]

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

def _count(model, *where):
    return select(func.count()).select_from(model).where(*where).scalar_subquery()

def _likes(target_cd: str, target_seq) -> list:
    return [TeamPostLikeL.target_cd == target_cd, TeamPostLikeL.target_seq == target_seq]

def _liked(target_cd: str, target_seq, userid: str):
    return exists().where(*_likes(target_cd, target_seq), TeamPostLikeL.userid == userid)

def _summary_columns() -> list:
    """목록·상세 공통: 글마다 붙는 조회·좋아요·덧글 수, 투표 여부"""
    P = TeamPostL.post_seq
    return [
        _count(TeamPostViewL, TeamPostViewL.post_seq == P).label('view_count'),
        _count(TeamPostLikeL, *_likes('post', P)).label('like_count'),
        _count(TeamPostCommentL, TeamPostCommentL.post_seq == P, TeamPostCommentL.delete_yn == 'N').label('comment_count'),
        exists().where(TeamPostPollL.post_seq == P).label('has_poll'),
    ]

async def get_list(request: Request, db: AsyncSession, req: teamPostRequest.PostListRequest):
    """고정 글 먼저, 그다음 최신순"""
    userid = get_session_userid(request)
    where = [TeamPostL.team_uid == req.team_uid, TeamPostL.delete_yn == 'N']
    if req.category_cd:
        where.append(TeamPostL.category_cd == req.category_cd)
    posts = select(
        TeamPostL.post_seq, TeamPostL.category_cd, TeamPostL.title, (TeamPostL.pin_yn == 'Y').label('pinned'),
        func.coalesce(TeamPostL.create_name, '알 수 없음').label('writer_name'), TeamPostL.create_dt, TeamPostL.update_dt,
        *_summary_columns(),
    ).where(*where).order_by(TeamPostL.pin_yn.desc(), TeamPostL.post_seq.desc()).offset(req.offset).limit(req.limit)
    *viewer, total, items = (await db.execute(select(
        *_viewer_columns(userid, req.team_uid), _count(TeamPostL, *where), pollService.json_rows(posts)))).one()
    _viewer(userid, *viewer)
    return {'total': total, 'items': items or []}

def _comment_view(c: dict, viewer: Viewer) -> dict:
    own = c['create_id'] == viewer.userid
    return {
        'comment_seq': c['comment_seq'], 'content': c['content'], 'writer_name': c['create_name'] or '알 수 없음',
        'create_dt': c['create_dt'], 'update_dt': c['update_dt'], 'like_count': c['like_count'], 'liked': c['liked'],
        'can_edit': own, 'can_delete': own or viewer.manager,
    }

async def get_detail(request: Request, db: AsyncSession, post_seq: int):
    userid = get_session_userid(request)
    C = TeamPostCommentL
    comments = select(
        C.comment_seq, C.content, C.create_id, C.create_name, C.create_dt, C.update_dt,
        _count(TeamPostLikeL, *_likes('comment', C.comment_seq)).label('like_count'),
        _liked('comment', C.comment_seq, userid).label('liked'),
    ).where(C.post_seq == post_seq, C.delete_yn == 'N').order_by(C.comment_seq)
    post, viewer, view_count, like_count, comment_count, has_poll, liked, comments, *poll = await _open(
        request, db, post_seq, *_summary_columns(), _liked('post', TeamPostL.post_seq, userid),
        pollService.json_rows(comments), *pollService.columns(post_seq))
    own = post.create_id == viewer.userid
    return {
        'post_seq': post.post_seq, 'category_cd': post.category_cd, 'title': post.title, 'pinned': post.pin_yn == 'Y',
        'writer_name': post.create_name or '알 수 없음', 'create_dt': post.create_dt, 'update_dt': post.update_dt,
        'view_count': view_count, 'like_count': like_count, 'comment_count': comment_count, 'has_poll': has_poll,
        'content': post.content,
        'html': post.html_yn == 'Y',
        'poll': pollService.view(*poll, viewer.userid, _now()),
        'liked': liked,
        'can_edit': own and (post.category_cd != 'notice' or viewer.manager),
        'can_delete': own or viewer.manager,
        'can_pin': viewer.manager,
        'comments': [_comment_view(c, viewer) for c in comments or []],
    }

async def add_view(request: Request, db: AsyncSession, post_seq: int) -> int:
    """읽음 기록: 같은 사람은 한 번만 셈"""
    _, viewer, others = await _open(request, db, post_seq, _count(
        TeamPostViewL, TeamPostViewL.post_seq == post_seq, TeamPostViewL.userid != get_session_userid(request)))
    await db.execute(insert(TeamPostViewL).values(
        post_seq=post_seq, userid=viewer.userid, create_dt=_now()).on_conflict_do_nothing())
    await db.commit()
    return others + 1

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
        post, viewer = await _open(request, db, req.post_seq)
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
    post, viewer = await _open(request, db, post_seq)
    if post.create_id != viewer.userid and not viewer.manager:
        raise HTTPException(status_code=403, detail="자신이 쓴 글만 삭제할 수 있습니다.")
    _log(db, post, 'delete', viewer)
    post.delete_yn = 'Y'
    await db.commit()

async def pin(request: Request, db: AsyncSession, req: teamPostRequest.PostPinRequest):
    post, viewer = await _open(request, db, req.post_seq)
    if not viewer.manager:
        raise HTTPException(status_code=403, detail="상단 고정은 관리자만 할 수 있습니다.")
    pin_yn = 'Y' if req.pin else 'N'
    if post.pin_yn != pin_yn:
        post.pin_yn = pin_yn
        _log(db, post, 'pin' if req.pin else 'unpin', viewer)
    await db.commit()

async def like(request: Request, db: AsyncSession, req: teamPostRequest.PostLikeRequest):
    _, viewer, others = await (_open if req.target_cd == 'post' else _open_comment)(request, db, req.target_seq, _count(
        TeamPostLikeL, *_likes(req.target_cd, req.target_seq), TeamPostLikeL.userid != get_session_userid(request)))
    if req.like:
        await db.execute(insert(TeamPostLikeL).values(
            target_cd=req.target_cd, target_seq=req.target_seq, userid=viewer.userid, create_dt=_now(),
        ).on_conflict_do_nothing())
    else:
        await db.execute(delete(TeamPostLikeL).where(
            *_likes(req.target_cd, req.target_seq), TeamPostLikeL.userid == viewer.userid))
    await db.commit()
    return {'liked': req.like, 'like_count': others + (1 if req.like else 0)}

async def vote(request: Request, db: AsyncSession, req: teamPostRequest.PollVoteRequest):
    _, viewer = await _open(request, db, req.post_seq)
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
        _, viewer = await _open(request, db, req.post_seq)
        comment = TeamPostCommentL(post_seq=req.post_seq, content=content, delete_yn='N',
                                   create_id=viewer.userid, create_name=viewer.name, create_dt=_now())
        db.add(comment)
        like_count, liked = 0, False
    else:
        comment, viewer, like_count, liked = await _open_comment(
            request, db, req.comment_seq, _count(TeamPostLikeL, *_likes('comment', req.comment_seq)),
            _liked('comment', req.comment_seq, get_session_userid(request)))
        if comment.create_id != viewer.userid:
            raise HTTPException(status_code=403, detail="자신이 쓴 덧글만 수정할 수 있습니다.")
        if comment.content != content:
            comment.content = content
            comment.update_id, comment.update_dt = viewer.userid, _now()
    await db.commit()
    return _comment_view({
        'comment_seq': comment.comment_seq, 'content': comment.content, 'create_id': comment.create_id, 'create_name': comment.create_name,
        'create_dt': comment.create_dt, 'update_dt': comment.update_dt, 'like_count': like_count, 'liked': liked,
    }, viewer)

async def remove_comment(request: Request, db: AsyncSession, comment_seq: int):
    comment, viewer = await _open_comment(request, db, comment_seq)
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
