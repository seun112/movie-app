# 🎬 영화 관리 시스템 (Movie Management System)

데이터베이스 교과목 프로젝트: **웹 기반 데이터베이스 응용시스템**

영화·장르·감독 정보를 **검색 / 추가 / 수정 / 삭제(CRUD)** 할 수 있는 웹 애플리케이션입니다.

| 구분 | 내용 |
|---|---|
| 웹 프레임워크 | Streamlit (Python) |
| 데이터베이스 | Turso (libSQL, SQLite 호환 클라우드 DB) |
| 배포 | GitHub + Streamlit Community Cloud |
| 공개 URL | `https://<내-앱-이름>.streamlit.app` ← 배포 후 기입 |

---

## 1. 주요 기능

| 메뉴 | 기능 | 사용 SQL |
|---|---|---|
| 🏠 홈 | 전체 영화/장르/감독 수, 평균 평점, 장르별 영화 수, 평점 TOP 5 | `SELECT … COUNT/AVG`, `LEFT JOIN … GROUP BY` |
| 🔍 영화 조회 | 키워드 검색(제목/감독/줄거리), 장르·개봉연도·평점 조건, 정렬, 상세 보기 | `SELECT … JOIN … WHERE … LIKE ? ORDER BY` |
| ➕ 영화 등록 | 입력 폼 + 유효성 검증(필수값, 범위, 중복) | `INSERT INTO movie …` |
| ✏️ 영화 수정 | 기존 값이 채워진 수정 폼 | `UPDATE movie SET … WHERE movie_id = ?` |
| 🗑️ 영화 삭제 | 삭제 확인(취소/삭제하기) 후 삭제 | `DELETE FROM movie WHERE movie_id = ?` |
| 🗂️ 장르·감독 관리 | 부모 테이블 CRUD, 참조 중인 장르·감독 삭제 차단 | `INSERT/UPDATE/DELETE`, FK `ON DELETE RESTRICT` |

## 2. 데이터베이스 설계

![ERD](docs/erd.png)

- **genre(장르)** 1 : N **movie(영화)**
- **director(감독)** 1 : N **movie(영화)**
- 모든 테이블에 PK, movie 테이블에 FK 2개
- 제약조건: `NOT NULL`, `UNIQUE`(장르명), `CHECK`(연도·평점·상영시간 범위), `ON DELETE RESTRICT`
- 정규화: 장르·감독 정보를 별도 테이블로 분리해 이행적 종속을 제거 → **3NF**
- 샘플 데이터: 장르 8건, 감독 12건, 영화 20건 (`seed.sql`)

## 3. 파일 구성

```
movie-app/
├── app.py                 # Streamlit 웹 앱 (화면 + CRUD)
├── db.py                  # DB 접속 모듈 (Turso HTTP API / 로컬 SQLite)
├── init_db.py             # DB 초기화 스크립트 (선택)
├── schema.sql             # 테이블 생성 SQL
├── seed.sql               # 샘플 데이터 SQL
├── requirements.txt       # 필요한 패키지
├── .streamlit/
│   └── secrets.toml.example   # Turso 접속정보 예시 (실제 secrets.toml은 업로드 금지)
└── docs/
    ├── erd.png            # ERD
    └── screenshots/       # 화면 캡처
```

## 4. 로컬에서 실행하기

```bash
pip install -r requirements.txt
streamlit run app.py
```

- 브라우저에서 `http://localhost:8501` 접속
- Turso 접속 정보가 없으면 **로컬 SQLite 파일(movie_local.db)** 로 자동 실행됩니다. (테스트용)
- 첫 실행 시 테이블과 샘플 데이터가 자동으로 생성됩니다.

## 5. Turso 데이터베이스 만들기

**방법 A: 웹 대시보드 (Windows에서 권장)**
1. https://turso.tech 에서 GitHub 계정으로 가입 및 로그인합니다.
2. Dashboard에서 **Create Database** 를 누르고 이름은 `movie-db`, 지역은 가까운 곳(예: Tokyo)을 고릅니다.
3. 생성된 DB 화면에서 **URL** (`libsql://movie-db-xxxx.turso.io`) 을 복사합니다.
4. **Create Token**(또는 Generate Token)으로 토큰을 만듭니다. 권한은 *Read & Write*, 만료는 *Never* 또는 평가 기간 이후로 설정하고 토큰을 복사합니다.

**방법 B: Turso CLI (macOS/Linux/WSL)**
```bash
turso auth signup                 # 또는 turso auth login
turso db create movie-db
turso db show movie-db --url      # → TURSO_DATABASE_URL
turso db tokens create movie-db   # → TURSO_AUTH_TOKEN
```

**테이블 생성**: 앱이 처음 실행될 때 자동으로 생성됩니다.
직접 만들고 싶다면 대시보드 SQL 콘솔(또는 `turso db shell movie-db`)에 `schema.sql`, `seed.sql` 내용을 차례로 붙여넣어 실행합니다.

**로컬에서 Turso로 실행해 보기**: `.streamlit/secrets.toml.example` 을 복사해 `.streamlit/secrets.toml` 로 이름을 바꾸고 URL과 토큰을 넣은 뒤 `streamlit run app.py` 를 실행합니다. 사이드바 하단에 `DB: Turso (클라우드)` 로 표시되면 연결된 것입니다.

## 6. GitHub 업로드

```bash
git init
git add .
git commit -m "영화 관리 시스템 초기 버전"
git branch -M main
git remote add origin https://github.com/<내아이디>/movie-app.git
git push -u origin main
```
> ⚠️ `.streamlit/secrets.toml` 은 `.gitignore` 에 포함되어 업로드되지 않습니다. 토큰을 코드나 README에 절대 적지 마세요.

## 7. Streamlit Community Cloud 배포

1. https://share.streamlit.io 에 GitHub 계정으로 로그인합니다.
2. **Create app** 을 누르고 *"Yup, I have an app"* 를 선택합니다.
3. Repository: `<내아이디>/movie-app`, Branch: `main`, Main file path: `app.py` 를 입력합니다.
4. App URL 에서 원하는 주소(예: `jnu-movie-db`)를 정합니다.
5. **Advanced settings** 의 Secrets 에 아래 두 줄을 붙여넣습니다.
   ```toml
   TURSO_DATABASE_URL = "libsql://movie-db-xxxx.turso.io"
   TURSO_AUTH_TOKEN   = "eyJhbGciOi..."
   ```
6. **Deploy** 를 누르면 몇 분 뒤 `https://<앱주소>.streamlit.app` 으로 접속할 수 있습니다.
7. 사이드바 하단에 `DB: Turso (클라우드)` 가 표시되는지 확인합니다.

## 8. 자주 발생하는 오류

| 증상 | 해결 |
|---|---|
| 사이드바에 `로컬 SQLite (테스트)` 로 표시됨 | Secrets 이름 오타 확인 (`TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`) 후 앱 Reboot |
| `HTTP 401` 오류 | 토큰 만료 또는 잘못 복사됨 → 새 토큰 발급 후 Secrets 수정 |
| `HTTP 404` 오류 | URL 오타 확인 (`libsql://` 로 시작하는 DB URL 사용) |
| 배포 후 데이터가 초기화됨 | Turso 연결이 안 되어 로컬 SQLite로 실행된 경우 → 위 첫 번째 항목 확인 |
| 샘플 데이터를 처음 상태로 되돌리고 싶음 | 로컬에서 secrets.toml 설정 후 `python init_db.py --reset` |
