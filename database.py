import os
import time
from sqlalchemy import event, exc
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import declarative_base
from dotenv import load_dotenv

load_dotenv(override=True)

DB_USER = os.getenv("DB_USER")
DB_PASSWORD = os.getenv("DB_PASSWORD")
DB_HOST = os.getenv("DB_HOST")
DB_NAME = os.getenv("DB_NAME")

# 비동기 통신을 위해 postgresql+asyncpg 드라이버를 사용합니다.
SQLALCHEMY_DATABASE_URL = f"postgresql+asyncpg://{DB_USER}:{DB_PASSWORD}@{DB_HOST}/{DB_NAME}"

# 성능 최적화:
# 1. echo=False 로 I/O 로깅 병목 제거
# 2. pool_size=20, max_overflow=20 으로 동시 요청 시 큐 대기 방지
# 3. pool_use_lifo=True 로 방금 쓴 연결부터 다시 사용 (준비된 쿼리가 남아 있어 빠름)
# 서버와 DB 가 멀리 떨어져 있어 왕복 한 번에 약 0.17초가 걸리므로, 왕복 횟수를 줄이는 것이 중요함
engine = create_async_engine(
    SQLALCHEMY_DATABASE_URL, 
    echo=False, 
    future=True,
    pool_size=20,
    max_overflow=20,
    pool_timeout=30,
    pool_use_lifo=True,
    pool_recycle=1800
)

# 유휴 끊김 방지: 매번 확인하면 요청마다 왕복이 한 번 늘어나므로, 한동안 쉰 연결만 확인
PING_AFTER_SECONDS = 30

@event.listens_for(engine.sync_engine, "checkin")
def _mark_idle(dbapi_connection, record):
    record.info["idle_from"] = time.monotonic()

@event.listens_for(engine.sync_engine, "checkout")
def _check_idle(dbapi_connection, record, proxy):
    idle_from = record.info.get("idle_from")
    if idle_from is None:
        return  # 방금 새로 연결함
    try:
        if record.driver_connection.is_closed():
            raise ConnectionError("closed")
        if time.monotonic() - idle_from > PING_AFTER_SECONDS:
            engine.dialect.do_ping(dbapi_connection)
    except Exception as e:
        raise exc.InvalidatePoolError() from e  # 풀이 새로 연결함

# 비동기 세션을 생성하는 팩토리
async_session = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False, autoflush=False
)

Base = declarative_base()

# 쿼리마다 바로 반영되는 세션 (BEGIN·COMMIT 왕복이 없어 빠름)
autocommit_session = async_sessionmaker(
    engine.execution_options(isolation_level="AUTOCOMMIT"), class_=AsyncSession, expire_on_commit=False, autoflush=False
)

async def get_fast_db():
    """조회만 하거나 한 번에 한 건만 저장하는 API 용. 여러 건을 함께 저장해야 하면 get_db 를 써야 함 (중간에 실패해도 되돌리지 못함)"""
    async with autocommit_session() as session:
        yield session

async def get_db():
    """FastAPI 의존성 주입(Dependency Injection)을 위한 비동기 DB 세션 함수"""
    async with async_session() as session:
        yield session
