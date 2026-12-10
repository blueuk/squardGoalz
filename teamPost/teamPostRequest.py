from pydantic import BaseModel, Field
from typing import Optional, Literal

class PostListRequest(BaseModel):
    team_uid: str
    category_cd: Optional[Literal['notice', 'free']] = None
    offset: int = Field(0, ge=0)
    limit: int = Field(10, ge=1, le=50)

class PostSaveRequest(BaseModel):
    team_uid: str
    post_seq: Optional[int] = None  # 없으면 새 글
    category_cd: Literal['notice', 'free']
    title: str
    content: str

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
