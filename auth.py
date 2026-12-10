"""공통 인증 / 권한 확인"""
from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import or_, select
from database import get_db
from models.UserB import UserB
from models.TeamMemberL import TeamMemberL
from models.AuthRolePermissionL import AuthRolePermissionL
from permission.permissionCatalog import ALL_CODES

ADMIN_AUTH_CD = "01"  # 관리자

def get_session_userid(request: Request) -> str:
    userid = request.session.get("userid")
    if not userid:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    return userid

async def get_auth_cd(db: AsyncSession, userid: str):
    result = await db.execute(select(UserB.auth_cd).where(UserB.userid == userid))
    return result.scalar()

async def get_admin_userid(request: Request, db: AsyncSession) -> str:
    userid = get_session_userid(request)
    if await get_auth_cd(db, userid) != ADMIN_AUTH_CD:
        raise HTTPException(status_code=403, detail="관리자만 접근할 수 있습니다.")
    return userid

async def get_permissions(db: AsyncSession, userid: str) -> list:
    """유저의 기능 권한 목록 (관리자는 전체)"""
    auth_cd = await get_auth_cd(db, userid)
    if auth_cd == ADMIN_AUTH_CD:
        return list(ALL_CODES)
    # 승인 대기 계정은 역할에 권한이 있어도 쓸 수 없음
    if not auth_cd or not await is_approved(db, userid):
        return []
    result = await db.execute(select(AuthRolePermissionL.perm_cd).where(AuthRolePermissionL.auth_cd == auth_cd))
    return list(result.scalars().all())

async def is_approved(db: AsyncSession, userid: str) -> bool:
    """가입한 계정 중 선수 명단(탈퇴하지 않은 멤버)에 연결됐거나 관리자인지. 아니면 가입 승인 대기"""
    linked = select(TeamMemberL.member_uid).where(
        TeamMemberL.user_id == userid, TeamMemberL.terminate_dt.is_(None)).exists()
    result = await db.execute(select(or_(UserB.auth_cd == ADMIN_AUTH_CD, linked)).where(UserB.userid == userid))
    return bool(result.scalar())

async def require_member(request: Request, db: AsyncSession = Depends(get_db)) -> str:
    """로그인 + 승인된 팀원(또는 관리자)만. 카카오 로그인만 하면 누구나 세션이 생기므로 팀 정보 조회에는 이것을 사용
    사용법: @router.get('/search', dependencies=[Depends(require_member)])"""
    userid = get_session_userid(request)
    if not await is_approved(db, userid):
        raise HTTPException(status_code=403, detail="가입 승인 후 이용할 수 있습니다.")
    return userid

async def has_permission(db: AsyncSession, userid: str, perm_cd: str) -> bool:
    return perm_cd in await get_permissions(db, userid)

async def require_permission(request: Request, db: AsyncSession, perm_cd: str) -> str:
    """로그인 + 기능 권한 확인. 통과하면 userid 반환"""
    userid = get_session_userid(request)
    if not await has_permission(db, userid, perm_cd):
        raise HTTPException(status_code=403, detail="이 기능을 사용할 권한이 없습니다.")
    return userid

async def require_self_or_permission(request: Request, db: AsyncSession, team_uid: str, member_uid: str, perm_cd: str) -> str:
    """본인(멤버와 연결된 유저)이면 통과, 아니면 기능 권한 확인. 통과하면 userid 반환"""
    userid = get_session_userid(request)
    owner = (await db.execute(
        select(TeamMemberL.user_id).where(TeamMemberL.team_uid == team_uid, TeamMemberL.member_uid == member_uid)
    )).scalar()
    if owner and owner == userid:
        return userid
    return await require_permission(request, db, perm_cd)
