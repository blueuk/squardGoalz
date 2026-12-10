"""
게시판 2단계: 미니 투표 테이블 3개 생성, 게시글 본문 형식(html_yn) 컬럼 추가
- 이미 있는 테이블·컬럼은 건드리지 않으므로 여러 번 실행해도 안전합니다. 기존 글은 글자만 있는 글(N)로 유지됩니다.
- 먼저 migrate_team_post.py 가 실행되어 있어야 합니다.
실행: .\\venv\\Scripts\\python.exe migrate_post_poll.py
"""
import asyncio
from sqlalchemy import text
from database import engine
from models.TeamPost import TeamPostPollL, TeamPostPollOptionL, TeamPostPollVoteL

async def migrate():
    async with engine.begin() as conn:
        for table in ('team_post_l', 'team_post_h'):
            await conn.execute(text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS html_yn VARCHAR(1) NOT NULL DEFAULT 'N'"))
            await conn.execute(text(f"COMMENT ON COLUMN {table}.html_yn IS '본문 형식 (Y: 서식 있는 HTML, N: 글자만)'"))
            print(f"{table}.html_yn 확인/추가")
        for model in (TeamPostPollL, TeamPostPollOptionL, TeamPostPollVoteL):
            await conn.run_sync(model.__table__.create, checkfirst=True)
            print(f"{model.__tablename__} 확인/생성")
    await engine.dispose()
    print("완료")

if __name__ == "__main__":
    asyncio.run(migrate())
