from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, Literal, List

class PostListRequest(BaseModel):
    team_uid: str
    category_cd: Optional[Literal['notice', 'free']] = None
    offset: int = Field(0, ge=0)
    limit: int = Field(10, ge=1, le=50)

class PollInput(BaseModel):
    question: str
    options: List[str]
    anonymous: bool
    multiple: bool = False
    hide_result: bool = False  # 마감 전에는 결과를 숨김
    end_dt: datetime  # 한국시간, 10분 단위

class PostSaveRequest(BaseModel):
    team_uid: str
    post_seq: Optional[int] = None  # 없으면 새 글
    category_cd: Literal['notice', 'free']
    title: str
    content: str
    html: bool = False  # True: 서식 있는 HTML
    # 보내지 않으면 투표를 그대로 두고, null 이면 투표를 뺌 (투표를 모르는 예전 화면에서 수정해도 투표가 사라지지 않도록)
    poll: Optional[PollInput] = None

class PollVoteRequest(BaseModel):
    post_seq: int
    option_seqs: List[int]  # 빈 목록이면 투표 취소

class PostSeqRequest(BaseModel):
    post_seq: int

class PostPinRequest(BaseModel):
    post_seq: int
    pin: bool

class PostLikeRequest(BaseModel):
    target_cd: Literal['post', 'comment']
    target_seq: int
    like: bool  # True: 좋아요, False: 취소

class CommentSaveRequest(BaseModel):
    post_seq: int
    comment_seq: Optional[int] = None  # 없으면 새 덧글
    content: str

class CommentDeleteRequest(BaseModel):
    comment_seq: int
