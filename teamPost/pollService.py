"""게시글 미니 투표"""
from datetime import datetime
from typing import Optional
from fastapi import HTTPException
from sqlalchemy import select, func, delete, JSON
from sqlalchemy.ext.asyncio import AsyncSession
from models.TeamPost import TeamPostPollL, TeamPostPollOptionL, TeamPostPollVoteL
from teamPost.teamPostRequest import PollInput

OPTION_MIN = 2  # 최대 개수 제한은 없음
QUESTION_LEN = 100
OPTION_LEN = 50
MINUTE_STEP = 10

def _bad(message: str) -> HTTPException:
    return HTTPException(status_code=400, detail=message)

def validate(poll: PollInput) -> tuple:
    """(질문, 항목 목록). 공백을 정리해 돌려줌"""
    question = poll.question.strip()
    options = [o.strip() for o in poll.options]
    if not question or len(question) > QUESTION_LEN:
        raise _bad(f"투표 질문을 {QUESTION_LEN}자 안으로 입력해주세요.")
    if len(options) < OPTION_MIN:
        raise _bad(f"투표 항목을 {OPTION_MIN}개 이상 입력해주세요.")
    if any(not o or len(o) > OPTION_LEN for o in options):
        raise _bad(f"투표 항목을 {OPTION_LEN}자 안으로 입력해주세요.")
    if len(set(options)) != len(options):
        raise _bad("같은 투표 항목이 있습니다.")
    if poll.end_dt.tzinfo is not None or poll.end_dt.minute % MINUTE_STEP or poll.end_dt.second or poll.end_dt.microsecond:
        raise _bad(f"종료 시간은 {MINUTE_STEP}분 단위로 정해주세요.")
    return question, options

async def _options(db: AsyncSession, post_seq: int) -> list:
    return (await db.execute(select(TeamPostPollOptionL).where(
        TeamPostPollOptionL.post_seq == post_seq).order_by(TeamPostPollOptionL.option_no))).scalars().all()

async def save(db: AsyncSession, post_seq: int, poll: Optional[PollInput], now: datetime) -> bool:
    """투표 추가·수정·빼기(None). 바뀌었으면 True.
    한 명이라도 투표했으면 종료 시간만 바꿀 수 있음 (항목이나 익명 여부가 바뀌면 이미 한 투표의 뜻이 달라지므로)"""
    question, options = validate(poll) if poll else (None, None)
    # 저장하는 사이 투표가 들어오지 않도록 잠금
    row = (await db.execute(select(TeamPostPollL).where(TeamPostPollL.post_seq == post_seq).with_for_update())).scalars().first()
    if row is None and poll is None:
        return False

    if row is not None:
        old = [o.content for o in await _options(db, post_seq)]
        same = poll is not None and (row.question, old, row.anonymous_yn, row.multiple_yn, row.hide_result_yn) == (
            question, options, _yn(poll.anonymous), _yn(poll.multiple), _yn(poll.hide_result))
        if same and row.end_dt == poll.end_dt:
            return False
        if not same:
            voted = (await db.execute(select(func.count()).select_from(TeamPostPollVoteL).where(
                TeamPostPollVoteL.post_seq == post_seq))).scalar()
            if voted:
                raise _bad("이미 투표한 사람이 있어 종료 시간만 바꿀 수 있습니다.")
    if poll is not None and (row is None or row.end_dt != poll.end_dt) and poll.end_dt <= now:
        raise _bad("종료 시간은 지금보다 뒤로 정해주세요.")

    if poll is None:
        await db.execute(delete(TeamPostPollOptionL).where(TeamPostPollOptionL.post_seq == post_seq))
        await db.delete(row)
        return True
    if row is None or not same:
        await db.execute(delete(TeamPostPollOptionL).where(TeamPostPollOptionL.post_seq == post_seq))
        for no, content in enumerate(options, 1):
            db.add(TeamPostPollOptionL(post_seq=post_seq, option_no=no, content=content))
    if row is None:
        row = TeamPostPollL(post_seq=post_seq)
        db.add(row)
    row.question, row.end_dt = question, poll.end_dt
    row.anonymous_yn, row.multiple_yn, row.hide_result_yn = _yn(poll.anonymous), _yn(poll.multiple), _yn(poll.hide_result)
    return True

def _yn(value: bool) -> str:
    return 'Y' if value else 'N'

def json_rows(query):
    """여러 행을 JSON 목록 하나로 (왕복 한 번에 함께 읽기 위함). 행이 없으면 None"""
    rows = query.subquery()
    return select(func.json_agg(func.row_to_json(rows.table_valued()), type_=JSON)).scalar_subquery()

def columns(post_seq) -> list:
    """투표·항목·참여를 다른 쿼리에 붙여 함께 읽는 컬럼. 결과는 view() 에 그대로 넘김"""
    P, O, V = TeamPostPollL, TeamPostPollOptionL, TeamPostPollVoteL
    return [json_rows(q) for q in (
        select(P).where(P.post_seq == post_seq),
        select(O).where(O.post_seq == post_seq).order_by(O.option_no),
        select(V).where(V.post_seq == post_seq).order_by(V.create_dt, V.voter_name),
    )]

def view(polls, options, votes, userid: str, now: datetime) -> Optional[dict]:
    """화면에 보낼 투표. 익명이면 이름을, 마감 전 비공개면 항목별 결과를 아예 보내지 않음"""
    if not polls:
        return None
    poll, options, votes = polls[0], options or [], votes or []
    end_dt = datetime.fromisoformat(poll['end_dt'])
    closed = now >= end_dt
    anonymous = poll['anonymous_yn'] == 'Y'
    visible = closed or poll['hide_result_yn'] != 'Y'
    return {
        'question': poll['question'], 'anonymous': anonymous, 'multiple': poll['multiple_yn'] == 'Y',
        'hide_result': poll['hide_result_yn'] == 'Y', 'end_dt': end_dt, 'closed': closed, 'result_visible': visible,
        'voter_count': len({v['userid'] for v in votes}),
        'my_options': [v['option_seq'] for v in votes if v['userid'] == userid],
        'options': [{
            'option_seq': o['option_seq'], 'content': o['content'],
            'count': sum(v['option_seq'] == o['option_seq'] for v in votes) if visible else None,
            'voters': [v['voter_name'] or '알 수 없음' for v in votes if v['option_seq'] == o['option_seq']] if visible and not anonymous else [],
        } for o in options],
    }

async def get(db: AsyncSession, post_seq: int, userid: str, now: datetime) -> Optional[dict]:
    return view(*(await db.execute(select(*columns(post_seq)))).one(), userid, now)

async def vote(db: AsyncSession, post_seq: int, option_seqs: list, userid: str, name: str, now: datetime):
    """투표하기. 마감 전에는 다시 골라 바꿀 수 있고, 빈 목록이면 취소"""
    poll = (await db.execute(select(TeamPostPollL).where(TeamPostPollL.post_seq == post_seq).with_for_update())).scalars().first()
    if poll is None:
        raise HTTPException(status_code=404, detail="투표가 없는 게시글입니다.")
    if now >= poll.end_dt:
        raise _bad("마감된 투표입니다.")
    chosen = set(option_seqs)
    if not chosen <= {o.option_seq for o in await _options(db, post_seq)}:
        raise _bad("투표 항목이 바뀌었습니다. 글을 다시 열어주세요.")
    if len(chosen) > 1 and poll.multiple_yn != 'Y':
        raise _bad("하나만 고를 수 있는 투표입니다.")
    await db.execute(delete(TeamPostPollVoteL).where(
        TeamPostPollVoteL.post_seq == post_seq, TeamPostPollVoteL.userid == userid))
    for seq in chosen:
        db.add(TeamPostPollVoteL(option_seq=seq, userid=userid, post_seq=post_seq, voter_name=name, create_dt=now))
