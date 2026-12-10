from sqlalchemy import Column, String, Integer, DateTime, Text, LargeBinary
# 최상단의 database.py에서 Base를 가져옵니다.
from database import Base

class TeamPostL(Base):
    __tablename__ = 'team_post_l'
    __table_args__ = {'comment': '팀 게시글 리스트'}

    post_seq = Column(Integer, primary_key=True, autoincrement=True, comment='게시글 번호')
    team_uid = Column(String(50), nullable=False, comment='팀아이디')
    category_cd = Column(String(10), nullable=False, comment='카테고리 (notice: 공지, free: 자유)')
    title = Column(String(100), nullable=False, comment='제목')
    content = Column(Text, nullable=False, comment='본문')
    html_yn = Column(String(1), nullable=False, default='N', server_default='N', comment='본문 형식 (Y: 서식 있는 HTML, N: 글자만)')
    pin_yn = Column(String(1), nullable=False, default='N', comment='상단 고정 여부 (Y/N)')
    delete_yn = Column(String(1), nullable=False, default='N', comment='삭제 여부 (Y/N, 데이터는 남김)')
    create_id = Column(String(50), nullable=False, comment='작성자')
    create_name = Column(String(50), comment='작성 당시 이름')
    create_dt = Column(DateTime, nullable=False, comment='작성시간 (한국시간)')
    update_id = Column(String(50), comment='수정자')
    update_dt = Column(DateTime, comment='수정시간 (한국시간)')

class TeamPostCommentL(Base):
    __tablename__ = 'team_post_comment_l'
    __table_args__ = {'comment': '팀 게시글 덧글 리스트'}

    comment_seq = Column(Integer, primary_key=True, autoincrement=True, comment='덧글 번호')
    post_seq = Column(Integer, nullable=False, comment='게시글 번호')
    content = Column(String(500), nullable=False, comment='내용')
    delete_yn = Column(String(1), nullable=False, default='N', comment='삭제 여부 (Y/N, 데이터는 남김)')
    create_id = Column(String(50), nullable=False, comment='작성자')
    create_name = Column(String(50), comment='작성 당시 이름')
    create_dt = Column(DateTime, nullable=False, comment='작성시간 (한국시간)')
    update_id = Column(String(50), comment='수정자')
    update_dt = Column(DateTime, comment='수정시간 (한국시간)')

class TeamPostLikeL(Base):
    __tablename__ = 'team_post_like_l'
    __table_args__ = {'comment': '게시글·덧글 좋아요 리스트 (1인 1회)'}

    target_cd = Column(String(10), primary_key=True, comment='대상 (post: 게시글, comment: 덧글)')
    target_seq = Column(Integer, primary_key=True, autoincrement=False, comment='게시글 또는 덧글 번호')
    userid = Column(String(50), primary_key=True, comment='누른 사람')
    create_dt = Column(DateTime, comment='누른 시간 (한국시간)')

class TeamPostViewL(Base):
    __tablename__ = 'team_post_view_l'
    __table_args__ = {'comment': '게시글 읽음 리스트 (1인 1회, 화면에는 인원수만 표시)'}

    post_seq = Column(Integer, primary_key=True, autoincrement=False, comment='게시글 번호')
    userid = Column(String(50), primary_key=True, comment='읽은 사람')
    create_dt = Column(DateTime, comment='처음 읽은 시간 (한국시간)')

class TeamPostPollL(Base):
    __tablename__ = 'team_post_poll_l'
    __table_args__ = {'comment': '게시글 미니 투표 리스트 (글 하나에 투표 하나)'}

    post_seq = Column(Integer, primary_key=True, autoincrement=False, comment='게시글 번호')
    question = Column(String(100), nullable=False, comment='투표 질문')
    anonymous_yn = Column(String(1), nullable=False, comment='익명 여부 (Y: 익명, N: 실명)')
    multiple_yn = Column(String(1), nullable=False, comment='여러 개 선택 여부 (Y/N)')
    hide_result_yn = Column(String(1), nullable=False, comment='마감 전 결과 숨김 여부 (Y/N)')
    end_dt = Column(DateTime, nullable=False, comment='종료 일시 (한국시간, 10분 단위)')

class TeamPostPollOptionL(Base):
    __tablename__ = 'team_post_poll_option_l'
    __table_args__ = {'comment': '게시글 투표 항목 리스트'}

    option_seq = Column(Integer, primary_key=True, autoincrement=True, comment='항목 번호')
    post_seq = Column(Integer, nullable=False, index=True, comment='게시글 번호')
    option_no = Column(Integer, nullable=False, comment='순서')
    content = Column(String(50), nullable=False, comment='항목 내용')

class TeamPostPollVoteL(Base):
    __tablename__ = 'team_post_poll_vote_l'
    __table_args__ = {'comment': '게시글 투표 참여 리스트 (익명 투표도 중복을 막기 위해 저장하고 화면에는 보내지 않음)'}

    option_seq = Column(Integer, primary_key=True, autoincrement=False, comment='항목 번호')
    userid = Column(String(50), primary_key=True, comment='투표한 사람')
    post_seq = Column(Integer, nullable=False, index=True, comment='게시글 번호')
    voter_name = Column(String(50), comment='투표 당시 이름')
    create_dt = Column(DateTime, nullable=False, comment='투표시간 (한국시간)')

class TeamPostImageL(Base):
    __tablename__ = 'team_post_image_l'
    __table_args__ = {'comment': '게시글 사진 리스트 (브라우저에서 긴 변 1280px 로 줄인 이미지)'}

    image_seq = Column(Integer, primary_key=True, autoincrement=True, comment='사진 번호')
    team_uid = Column(String(50), nullable=False, comment='팀아이디')
    post_seq = Column(Integer, index=True, comment='게시글 번호 (비어 있으면 아직 글로 등록하지 않은 사진, 하루 뒤 삭제)')
    image = Column(LargeBinary, nullable=False, comment='이미지 바이너리')
    content_type = Column(String(30), nullable=False, comment='이미지 형식 (image/webp, image/jpeg, image/png)')
    image_size = Column(Integer, nullable=False, comment='이미지 크기 (byte)')
    create_id = Column(String(50), nullable=False, comment='올린 사람')
    create_dt = Column(DateTime, nullable=False, comment='올린 시간 (한국시간)')

class TeamPostH(Base):
    __tablename__ = 'team_post_h'
    __table_args__ = {'comment': '팀 게시글 로그 (수정·삭제는 바뀌기 전 내용)'}

    log_seq = Column(Integer, primary_key=True, autoincrement=True, comment='로그 번호')
    team_uid = Column(String(50), nullable=False, comment='팀아이디')
    post_seq = Column(Integer, nullable=False, comment='게시글 번호')
    action_cd = Column(String(10), nullable=False, comment='작업 (create, update, delete, pin, unpin)')
    category_cd = Column(String(10), comment='카테고리')
    title = Column(String(100), comment='제목')
    content = Column(Text, comment='본문')
    html_yn = Column(String(1), nullable=False, default='N', server_default='N', comment='본문 형식 (Y: 서식 있는 HTML, N: 글자만)')
    create_id = Column(String(50), comment='작업자')
    create_name = Column(String(50), comment='작업자 이름')
    create_dt = Column(DateTime, comment='작업시간 (한국시간)')
