from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime

class PostSummary(BaseModel):
    post_seq: int
    category_cd: str
    title: str
    pinned: bool
    writer_name: str
    create_dt: datetime
    update_dt: Optional[datetime] = None
    view_count: int
    like_count: int
    comment_count: int
    has_poll: bool

class PostListResponse(BaseModel):
    total: int
    items: List[PostSummary]

class CommentResponse(BaseModel):
    comment_seq: int
    content: str
    writer_name: str
    create_dt: datetime
    update_dt: Optional[datetime] = None
    like_count: int
    liked: bool
    can_edit: bool
    can_delete: bool

class PollOptionResponse(BaseModel):
    option_seq: int
    content: str
    count: Optional[int] = None  # 마감 전 비공개면 없음
    voters: List[str]  # 익명이면 항상 빈 목록

class PollResponse(BaseModel):
    question: str
    anonymous: bool
    multiple: bool
    hide_result: bool
    end_dt: datetime
    closed: bool
    result_visible: bool
    voter_count: int
    my_options: List[int]
    options: List[PollOptionResponse]

class PostDetailResponse(PostSummary):
    content: str
    html: bool
    poll: Optional[PollResponse] = None
    liked: bool
    can_edit: bool
    can_delete: bool
    can_pin: bool
    comments: List[CommentResponse]

class PostLogResponse(BaseModel):
    log_seq: int
    post_seq: int
    action_cd: str
    category_cd: Optional[str] = None
    title: Optional[str] = None
    content: Optional[str] = None
    html: bool
    worker_name: str
    create_dt: datetime

class PostSaveResponse(BaseModel):
    message: str
    post_seq: int

class ImageResponse(BaseModel):
    image_seq: int

class LikeResponse(BaseModel):
    liked: bool
    like_count: int

class ViewResponse(BaseModel):
    view_count: int

class MessageResponse(BaseModel):
    message: str
