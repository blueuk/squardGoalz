"""
소식 탭 게시판 테이블 생성 스크립트 (게시글, 덧글, 좋아요, 읽음, 로그)
- 이미 있는 테이블은 건드리지 않으므로 여러 번 실행해도 안전합니다.
실행: .\\venv\\Scripts\\python.exe migrate_team_post.py
"""
import asyncio
from database import engine
from models.TeamPost import TeamPostL, TeamPostCommentL, TeamPostLikeL, TeamPostViewL, TeamPostH
from sqlalchemy import Index

TABLES = [m.__table__ for m in (TeamPostL, TeamPostCommentL, TeamPostLikeL, TeamPostViewL, TeamPostH)]
INDEXES = [
    Index('ix_team_post_l_list', TeamPostL.team_uid, TeamPostL.delete_yn, TeamPostL.pin_yn, TeamPostL.post_seq),
    Index('ix_team_post_comment_l_post', TeamPostCommentL.post_seq),
    Index('ix_team_post_h_team', TeamPostH.team_uid, TeamPostH.log_seq),
]

async def migrate():
    async with engine.begin() as conn:
        for table in TABLES:
            await conn.run_sync(table.create, checkfirst=True)
            print(f"{table.name} 확인/생성")
        for index in INDEXES:
            await conn.run_sync(index.create, checkfirst=True)
    await engine.dispose()
    print("완료")

if __name__ == "__main__":
    asyncio.run(migrate())
