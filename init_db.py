"""
init_db.py - DB 초기화 스크립트
schema.sql(테이블 생성) + seed.sql(샘플 데이터)를 실행한다.

사용법:
  python init_db.py           # 테이블이 없을 때만 생성
  python init_db.py --reset   # 기존 데이터를 지우고 처음 상태로 다시 생성

※ 앱(app.py)도 첫 실행 시 테이블이 없으면 자동으로 생성하므로 필수는 아니다.
"""
import sys
from db import get_db, init_database

db = get_db()
reset = "--reset" in sys.argv
done = init_database(db, force=reset)
print(f"[{db.kind}] " + ("초기화 완료" if done else "이미 테이블이 있습니다. (--reset 으로 재생성 가능)"))
for t in ["genre", "director", "movie"]:
    print(f"  {t}: {db.query(f'SELECT COUNT(*) AS n FROM {t}')[0]['n']}건")
