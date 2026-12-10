from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List
from database import get_db
from teamPost.teamPostRequest import (
    PostListRequest, PostSaveRequest, PostSeqRequest, PostPinRequest, PostLikeRequest,
    CommentSaveRequest, CommentDeleteRequest, PollVoteRequest,
)
from teamPost.teamPostResponse import (
    PostListResponse, PostDetailResponse, PostLogResponse, PostSaveResponse, LikeResponse, ViewResponse, PollResponse, ImageResponse, MessageResponse,
)
from teamPost import postImageService, teamPostService

# 모든 기능은 팀 회원(선수 명단에 연결된 계정) 또는 관리자만 사용. 권한 확인은 서비스에서 글의 팀 기준으로 함
router = APIRouter(prefix='/team_post', tags=['TeamPost'])

@router.get('/list', response_model=PostListResponse)
async def get_list(request: Request, req: PostListRequest = Depends(), db: AsyncSession = Depends(get_db)):
    """게시글 목록 (고정 글 먼저, 최신순)"""
    await teamPostService.get_viewer(request, db, req.team_uid)
    return await teamPostService.get_list(db, req)

@router.get('/detail', response_model=PostDetailResponse)
async def get_detail(post_seq: int, request: Request, db: AsyncSession = Depends(get_db)):
    """게시글 본문과 덧글"""
    return await teamPostService.get_detail(request, db, post_seq)

@router.get('/log', response_model=List[PostLogResponse])
async def get_logs(team_uid: str, request: Request, db: AsyncSession = Depends(get_db)):
    """[관리자] 게시글 등록·수정·삭제·고정 로그"""
    return await teamPostService.get_logs(request, db, team_uid)

@router.post('/view', response_model=ViewResponse)
async def view(req: PostSeqRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """읽음 기록 (1인 1회). 읽은 인원수를 돌려줌"""
    return ViewResponse(view_count=await teamPostService.add_view(request, db, req.post_seq))

@router.post('/save', response_model=PostSaveResponse)
async def save(req: PostSaveRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """글 등록·수정. 수정은 본인 글만, 공지 카테고리는 관리자만"""
    post_seq = await teamPostService.save(request, db, req)
    return PostSaveResponse(message='게시글 저장 완료', post_seq=post_seq)

@router.post('/delete', response_model=MessageResponse)
async def delete(req: PostSeqRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """글 삭제 (본인 또는 관리자)"""
    await teamPostService.remove(request, db, req.post_seq)
    return MessageResponse(message='게시글 삭제 완료')

@router.post('/pin', response_model=MessageResponse)
async def pin(req: PostPinRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """[관리자] 상단 고정·해제"""
    await teamPostService.pin(request, db, req)
    return MessageResponse(message='상단 고정 변경 완료')

@router.post('/like', response_model=LikeResponse)
async def like(req: PostLikeRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """게시글·덧글 좋아요 / 취소"""
    return await teamPostService.like(request, db, req)

@router.post('/poll/vote', response_model=PollResponse)
async def vote(req: PollVoteRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """미니 투표 참여·변경·취소 (마감 전까지)"""
    return await teamPostService.vote(request, db, req)

@router.post('/image', response_model=ImageResponse)
async def upload_image(request: Request, team_uid: str = Form(...), file: UploadFile = File(...), db: AsyncSession = Depends(get_db)):
    """본문에 넣을 사진 올리기 (최대 500KB). 글을 저장할 때 글에 연결됨"""
    data = await file.read(postImageService.MAX_IMAGE_BYTES + 1)
    return ImageResponse(image_seq=await teamPostService.upload_image(request, db, team_uid, data))

@router.get('/image/{image_seq}')
async def get_image(image_seq: int, request: Request, db: AsyncSession = Depends(get_db)):
    """게시글 사진. 번호마다 내용이 바뀌지 않으므로 브라우저가 오래 저장해도 됨"""
    image = await teamPostService.get_image(request, db, image_seq)
    return Response(content=image.image, media_type=image.content_type, headers={
        'Cache-Control': 'private, max-age=31536000, immutable', 'X-Content-Type-Options': 'nosniff',
    })

@router.post('/comment/save', response_model=MessageResponse)
async def save_comment(req: CommentSaveRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """덧글 등록·수정 (수정은 본인 덧글만)"""
    await teamPostService.save_comment(request, db, req)
    return MessageResponse(message='덧글 저장 완료')

@router.post('/comment/delete', response_model=MessageResponse)
async def delete_comment(req: CommentDeleteRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """덧글 삭제 (본인 또는 관리자)"""
    await teamPostService.remove_comment(request, db, req.comment_seq)
    return MessageResponse(message='덧글 삭제 완료')
