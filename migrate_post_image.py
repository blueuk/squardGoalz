"""
게시글 사진 테이블 생성 스크립트
- 이미 있으면 건드리지 않으므로 여러 번 실행해도 안전합니다.
실행: .\\venv\\Scripts\\python.exe migrate_post_image.py
"""
import asyncio
from database import engine
from models.TeamPost import TeamPostImageL

async def migrate():
    async with engine.begin() as conn:
        await conn.run_sync(TeamPostImageL.__table__.create, checkfirst=True)
        print(f"{TeamPostImageL.__tablename__} 확인/생성")
    await engine.dispose()
    print("완료")

if __name__ == "__main__":
    asyncio.run(migrate())
