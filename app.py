"""
영화 관리 시스템 (Movie Management System)
- Streamlit + Turso(SQLite 호환 클라우드 DB)
- 기능: 영화 검색/추가/수정/삭제(CRUD), 장르·감독 관리, 통계
"""
import datetime
import html

import altair as alt
import pandas as pd
import streamlit as st

from db import DBError, get_db, init_database

st.set_page_config(page_title="영화 관리 시스템", page_icon="🎬", layout="wide")

THIS_YEAR = datetime.date.today().year


# ---------------------------------------------------------------
# DB 연결 (앱 실행 시 1회) - 테이블이 없으면 자동 생성 + 샘플 데이터 입력
# ---------------------------------------------------------------
@st.cache_resource
def connect():
    db = get_db()
    init_database(db)
    return db


try:
    db = connect()
except Exception as e:
    st.error(f"데이터베이스 연결에 실패했습니다: {e}")
    st.stop()


# ---------------------------------------------------------------
# 공통 조회 함수
# ---------------------------------------------------------------
MOVIE_SELECT = """
SELECT m.movie_id, m.title, g.genre_name, d.director_name,
       m.release_year, m.running_time, m.rating, m.summary,
       m.genre_id, m.director_id, m.created_at
FROM movie m
JOIN genre g    ON m.genre_id = g.genre_id
JOIN director d ON m.director_id = d.director_id
"""


def get_genres():
    return db.query("SELECT genre_id, genre_name, description FROM genre ORDER BY genre_name")


def get_directors():
    return db.query(
        "SELECT director_id, director_name, nationality, birth_year FROM director ORDER BY director_name")


def get_movie(movie_id):
    rows = db.query(MOVIE_SELECT + " WHERE m.movie_id = ?", [movie_id])
    return rows[0] if rows else None


def search_movies(keyword="", field="전체", genre_id=None, year_from=None,
                  year_to=None, min_rating=0.0, order="최신 개봉순"):
    sql = MOVIE_SELECT + " WHERE 1=1"
    params = []
    if keyword:
        like = f"%{keyword.strip()}%"
        if field == "제목":
            sql += " AND m.title LIKE ?"
            params.append(like)
        elif field == "감독":
            sql += " AND d.director_name LIKE ?"
            params.append(like)
        elif field == "줄거리":
            sql += " AND m.summary LIKE ?"
            params.append(like)
        else:
            sql += " AND (m.title LIKE ? OR d.director_name LIKE ? OR m.summary LIKE ?)"
            params += [like, like, like]
    if genre_id:
        sql += " AND m.genre_id = ?"
        params.append(genre_id)
    if year_from:
        sql += " AND m.release_year >= ?"
        params.append(year_from)
    if year_to:
        sql += " AND m.release_year <= ?"
        params.append(year_to)
    if min_rating:
        sql += " AND m.rating >= ?"
        params.append(float(min_rating))
    sql += {
        "최신 개봉순": " ORDER BY m.release_year DESC, m.movie_id DESC",
        "평점 높은순": " ORDER BY m.rating DESC, m.title",
        "제목순": " ORDER BY m.title",
        "등록순": " ORDER BY m.movie_id",
    }[order]
    return db.query(sql, params)


def movie_table(rows):
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df = df[["movie_id", "title", "genre_name", "director_name",
             "release_year", "running_time", "rating"]].copy()
    df.columns = ["영화ID", "제목", "장르", "감독", "개봉연도", "상영시간(분)", "평점"]
    df["추천"] = df["평점"].map(grade)
    return df


def grade(r):
    if r is None or pd.isna(r):
        return "-"
    return "명작" if r >= 9.0 else ("추천" if r >= 8.0 else "보통")


BADGE = {"명작": "background-color:#dcfce7;color:#15803d;font-weight:600",
         "추천": "background-color:#dbeafe;color:#1d4ed8;font-weight:600",
         "보통": "background-color:#f1f5f9;color:#475569"}

TABLE_CONFIG = {
    "영화ID": st.column_config.NumberColumn(width="small"),
    "평점": st.column_config.ProgressColumn(min_value=0.0, max_value=10.0, format="%.1f"),
    "추천": st.column_config.TextColumn(width="small"),
}


def show_table(df, **kw):
    """추천 등급을 색 배지처럼 표시하는 표"""
    styled = df.style.map(lambda v: BADGE.get(v, ""), subset=["추천"]) if "추천" in df else df
    return st.dataframe(styled, hide_index=True, width="stretch", column_config=TABLE_CONFIG, **kw)


def flash(msg, kind="success"):
    """페이지 이동/새로고침 후에도 보이는 알림 메시지"""
    st.session_state["_flash"] = (msg, kind)


def show_flash():
    if "_flash" in st.session_state:
        msg, kind = st.session_state.pop("_flash")
        getattr(st, kind)(msg)


# ---------------------------------------------------------------
# 입력값 유효성 검증
# ---------------------------------------------------------------
def validate_movie(title, release_year, running_time, rating, exclude_id=None):
    errors = []
    if not title or not title.strip():
        errors.append("영화 제목은 필수 입력 항목입니다.")
    elif len(title.strip()) > 100:
        errors.append("영화 제목은 100자 이내로 입력하세요.")
    if not (1888 <= release_year <= THIS_YEAR + 5):
        errors.append(f"개봉연도는 1888 ~ {THIS_YEAR + 5} 사이여야 합니다.")
    if running_time is not None and running_time <= 0:
        errors.append("상영시간은 1분 이상이어야 합니다.")
    if rating is not None and not (0 <= rating <= 10):
        errors.append("평점은 0 ~ 10 사이여야 합니다.")
    if title and title.strip():
        sql = "SELECT COUNT(*) AS cnt FROM movie WHERE title = ? AND release_year = ?"
        params = [title.strip(), release_year]
        if exclude_id:
            sql += " AND movie_id <> ?"
            params.append(exclude_id)
        if db.query(sql, params)[0]["cnt"] > 0:
            errors.append("같은 제목과 개봉연도의 영화가 이미 등록되어 있습니다.")
    return errors


# ---------------------------------------------------------------
# 영화 입력 폼 (등록/수정 공용)
# ---------------------------------------------------------------
def movie_form(key, movie=None):
    genres, directors = get_genres(), get_directors()
    if not genres or not directors:
        st.warning("먼저 [장르·감독 관리]에서 장르와 감독을 1개 이상 등록하세요.")
        return None

    g_ids = [g["genre_id"] for g in genres]
    d_ids = [d["director_id"] for d in directors]
    g_name = {g["genre_id"]: g["genre_name"] for g in genres}
    d_name = {d["director_id"]: d["director_name"] for d in directors}

    with st.form(key, clear_on_submit=(movie is None), border=False):
        title = st.text_input("영화 제목 *", value=movie["title"] if movie else "",
                              max_chars=100, placeholder="예: 기생충")
        c1, c2 = st.columns(2)
        genre_id = c1.selectbox(
            "장르 *", g_ids, format_func=lambda i: g_name[i],
            index=g_ids.index(movie["genre_id"]) if movie else 0)
        director_id = c2.selectbox(
            "감독 *", d_ids, format_func=lambda i: d_name[i],
            index=d_ids.index(movie["director_id"]) if movie else 0)
        c3, c4, c5 = st.columns(3)
        release_year = c3.number_input(
            "개봉연도 *", min_value=1888, max_value=THIS_YEAR + 5, step=1,
            value=movie["release_year"] if movie else THIS_YEAR)
        running_time = c4.number_input(
            "상영시간(분)", min_value=1, max_value=600, step=1,
            value=movie["running_time"] if movie and movie["running_time"] else 120)
        rating = c5.number_input(
            "평점 (0~10)", min_value=0.0, max_value=10.0, step=0.1, format="%.1f",
            value=float(movie["rating"]) if movie and movie["rating"] is not None else 8.0)
        summary = st.text_area("줄거리", value=(movie["summary"] or "") if movie else "",
                               max_chars=500, height=100)
        submitted = st.form_submit_button(
            "수정하기" if movie else "등록하기", type="primary", width="stretch")

    if not submitted:
        return None
    data = dict(title=title.strip(), genre_id=genre_id, director_id=director_id,
                release_year=int(release_year), running_time=int(running_time),
                rating=round(float(rating), 1), summary=summary.strip() or None)
    errors = validate_movie(data["title"], data["release_year"], data["running_time"],
                            data["rating"], exclude_id=movie["movie_id"] if movie else None)
    if errors:
        for e in errors:
            st.error(e)
        return None
    return data


# ===============================================================
# 화면 디자인 (CSS)
# ===============================================================
CSS = """
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css');
.stApp :is(p, h1, h2, h3, h4, h5, label, input, textarea, li, td, th, div.brand) {
    font-family: 'Pretendard', 'Noto Sans KR', -apple-system, sans-serif !important;
}
.stApp { background: #f4f6fb; }
.block-container { padding-top: 1.2rem; max-width: 1440px; }
header[data-testid="stHeader"] { background: transparent; }

/* ---------- 상단 메뉴바 ---------- */
.st-key-topbar {
    background: #1e3a5f; border-radius: 12px; padding: 10px 18px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, .15);
}
.st-key-topbar .brand { color: #fff; font-size: 1.45rem; font-weight: 800; white-space: nowrap; }
.st-key-topbar button {
    background: transparent !important; color: #e2e8f0 !important; border: none !important;
    font-weight: 600; white-space: nowrap; padding: 6px 4px; min-height: 40px;
}
.st-key-topbar button p { font-size: .98rem; }
.st-key-topbar button:hover { background: rgba(255,255,255,.12) !important; color: #fff !important; }
.st-key-topbar button[kind="primary"] { background: #2563eb !important; color: #fff !important; }

/* ---------- 왼쪽 항목 메뉴 ---------- */
section[data-testid="stSidebar"] { background: #ffffff; border-right: 1px solid #e5e7eb; }
.side-title { font-size: .85rem; font-weight: 700; color: #64748b; margin: 4px 0 6px 4px; }
.st-key-sidemenu button {
    justify-content: flex-start; border: none; background: transparent;
    font-size: 1.02rem; font-weight: 600; color: #1f2937; padding: 10px 14px;
}
.st-key-sidemenu button > div { justify-content: flex-start; }
.st-key-sidemenu button:hover { background: #eff6ff; color: #1d4ed8; }
.st-key-sidemenu button[kind="primary"] { background: #2563eb; color: #fff; }
.db-chip { font-size: .8rem; color: #64748b; padding: 6px 10px; background: #f1f5f9;
           border-radius: 8px; display: inline-block; }

/* ---------- 페이지 제목 ---------- */
.page-title { font-size: 2rem; font-weight: 800; color: #0f172a; margin: 18px 0 2px 0; }
.page-sub { color: #475569; margin-bottom: 14px; font-size: 1.02rem; }

/* ---------- 카드(섹션) ---------- */
[class*="st-key-card-"] { background: #fff; border-radius: 12px !important;
                          border: 1px solid #e2e8f0 !important; }
[class*="st-key-card-"] > div:first-child {
    margin: -15px -15px 2px -15px; width: calc(100% + 30px) !important; max-width: none;
    padding: 12px 18px !important; border-bottom: 1px solid #e2e8f0; border-radius: 12px 12px 0 0;
    box-sizing: border-box;
}
[class*="st-key-card-"] > div:first-child p { font-size: 1.1rem; font-weight: 700; margin: 0; line-height: 1.5; }
[class*="st-key-card-blue"]   > div:first-child { background: #eff6ff; } [class*="st-key-card-blue"]   > div:first-child p { color: #1d4ed8; }
[class*="st-key-card-green"]  > div:first-child { background: #f0fdf4; } [class*="st-key-card-green"]  > div:first-child p { color: #15803d; }
[class*="st-key-card-purple"] > div:first-child { background: #f5f3ff; } [class*="st-key-card-purple"] > div:first-child p { color: #6d28d9; }
[class*="st-key-card-orange"] > div:first-child { background: #fff7ed; } [class*="st-key-card-orange"] > div:first-child p { color: #c2410c; }
[class*="st-key-card-red"]    > div:first-child { background: #fef2f2; } [class*="st-key-card-red"]    > div:first-child p { color: #b91c1c; }

/* ---------- 통계 카드 ---------- */
.stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
.stat { border-radius: 10px; padding: 14px 10px; text-align: center; border: 1px solid; }
.stat .lbl { font-size: .92rem; font-weight: 600; }
.stat .val { font-size: 2rem; font-weight: 800; line-height: 1.3; }
.stat.blue   { background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8; }
.stat.red    { background: #fef2f2; border-color: #fecaca; color: #b91c1c; }
.stat.green  { background: #f0fdf4; border-color: #bbf7d0; color: #15803d; }
.stat.orange { background: #fff7ed; border-color: #fed7aa; color: #c2410c; }

/* ---------- 상세 정보 표 ---------- */
table.kv { width: 100%; border-collapse: collapse; font-size: .95rem; }
table.kv th { width: 30%; text-align: left; background: #f8fafc; color: #334155;
              padding: 8px 10px; border-bottom: 1px solid #eef2f7; font-weight: 600; }
table.kv td { padding: 8px 10px; border-bottom: 1px solid #eef2f7; color: #0f172a; }
.badge { padding: 2px 10px; border-radius: 999px; font-size: .85rem; font-weight: 700; }
.badge.명작 { background: #dcfce7; color: #15803d; }
.badge.추천 { background: #dbeafe; color: #1d4ed8; }
.badge.보통 { background: #f1f5f9; color: #475569; }

/* ---------- 홈 배너 ---------- */
.hero { background: linear-gradient(120deg, #1e3a5f 0%, #2563eb 100%); color: #fff;
        border-radius: 14px; padding: 26px 30px; margin: 16px 0 14px 0; }
.hero h2 { color: #fff !important; margin: 0 0 6px 0; font-size: 1.7rem; font-weight: 800; }
.hero p { color: #dbeafe !important; margin: 0; font-size: 1.02rem; }

/* ---------- 버튼 색 ---------- */
.stApp button[kind="primary"], .stApp button[kind="primaryFormSubmit"] {
    background: #2563eb; border-color: #2563eb; color: #fff; }
.stApp button[kind="primary"]:hover, .stApp button[kind="primaryFormSubmit"]:hover {
    background: #1d4ed8; border-color: #1d4ed8; }
.st-key-qa-create button { border: 1.5px solid #2563eb; color: #1d4ed8; background: #eff6ff; font-weight: 700; }
.st-key-qa-update button { border: 1.5px solid #f59e0b; color: #b45309; background: #fffbeb; font-weight: 700; }
.st-key-qa-delete button { border: 1.5px solid #ef4444; color: #b91c1c; background: #fef2f2; font-weight: 700; }
.st-key-btn-delete button, .st-key-btn-delete-ask button {
    background: #dc2626 !important; border-color: #dc2626 !important; color: #fff !important; font-weight: 700; }
.st-key-btn-cancel button { background: #e5e7eb; border-color: #e5e7eb; color: #111827; font-weight: 700; }
.confirm-box { border: 2px solid #fecaca; background: #fef2f2; border-radius: 12px;
               padding: 22px; text-align: center; margin: 8px 0 12px 0; }
.confirm-box .icon { font-size: 2.6rem; }
.confirm-box .msg { color: #b91c1c; font-size: 1.25rem; font-weight: 800; }
.confirm-box .sub { color: #7f1d1d; margin-top: 4px; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


# ===============================================================
# 화면 공통 요소
# ===============================================================
PAGES = [
    # (id, 상단 메뉴 이름, 왼쪽 메뉴 이름, 아이콘)
    ("home",   "홈",        None,             ":material/home:"),
    ("search", "영화 조회",  "영화 조회",       ":material/search:"),
    ("create", "영화 등록",  "영화 등록",       ":material/add_circle:"),
    ("update", "영화 수정",  "영화 수정",       ":material/edit:"),
    ("delete", "영화 삭제",  "영화 삭제",       ":material/delete:"),
    ("master", "장르·감독",  "장르·감독 관리",  ":material/category:"),
    ("about",  "소개",       None,             ":material/info:"),
]

if "page" not in st.session_state:
    st.session_state.page = "home"


def go(page_id):
    st.session_state.page = page_id


def top_bar():
    with st.container(key="topbar"):
        cols = st.columns([1.9] + [1] * len(PAGES), vertical_alignment="center", gap="small")
        cols[0].markdown("<div class='brand'>🎬 영화관리시스템</div>", unsafe_allow_html=True)
        for col, (pid, top, _, icon) in zip(cols[1:], PAGES):
            col.button(top, key=f"top-{pid}", on_click=go, args=(pid,),
                       type="primary" if st.session_state.page == pid else "secondary",
                       width="stretch")


def side_menu():
    with st.sidebar:
        st.markdown("<div class='side-title'>항목 메뉴</div>", unsafe_allow_html=True)
        with st.container(key="sidemenu"):
            for pid, _, side, icon in PAGES:
                if side:
                    st.button(side, icon=icon, key=f"side-{pid}", on_click=go, args=(pid,),
                              type="primary" if st.session_state.page == pid else "secondary",
                              width="stretch")
        st.divider()
        st.markdown(f"<span class='db-chip'>DB: {db.kind}</span>", unsafe_allow_html=True)


def page_header(title, sub):
    st.markdown(f"<div class='page-title'>{title}</div><div class='page-sub'>{sub}</div>",
                unsafe_allow_html=True)


def card(tone, slug, title, icon):
    """색 머리띠가 있는 카드 섹션. with card(...): 로 사용"""
    c = st.container(border=True, key=f"card-{tone}-{slug}")
    c.markdown(f"{icon} {title}")
    return c


def esc(v):
    return html.escape("-" if v is None else str(v))


def stat_tiles(items):
    cells = "".join(f"<div class='stat {tone}'><div class='lbl'>{esc(lbl)}</div>"
                    f"<div class='val'>{esc(val)}</div></div>" for tone, lbl, val in items)
    st.markdown(f"<div class='stats'>{cells}</div>", unsafe_allow_html=True)


def detail_table(m):
    g = grade(m["rating"])
    rating = f"{m['rating']:.1f}" if m["rating"] is not None else "-"
    rows = [("영화ID", esc(m["movie_id"])), ("제목", f"<b>{esc(m['title'])}</b>"),
            ("장르", esc(m["genre_name"])), ("감독", esc(m["director_name"])),
            ("개봉연도", esc(m["release_year"])), ("상영시간", f"{esc(m['running_time'])}분"),
            ("평점", f"{rating} &nbsp;<span class='badge {g}'>{g}</span>"),
            ("줄거리", esc(m["summary"])), ("등록일시", esc(m["created_at"]))]
    body = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    st.markdown(f"<table class='kv'>{body}</table>", unsafe_allow_html=True)


def movie_picker(label, key):
    rows = db.query("SELECT movie_id, title, release_year FROM movie ORDER BY movie_id")
    if not rows:
        st.info("등록된 영화가 없습니다.")
        return None
    ids = [r["movie_id"] for r in rows]
    names = {r["movie_id"]: f"[{r['movie_id']}] {r['title']} ({r['release_year']})" for r in rows}
    default = st.session_state.get("selected_movie")
    idx = ids.index(default) if default in ids else 0
    return st.selectbox(label, ids, index=idx, format_func=lambda i: names[i], key=key)


def get_stats():
    return db.query("""
        SELECT (SELECT COUNT(*) FROM movie)    AS movies,
               (SELECT COUNT(*) FROM genre)    AS genres,
               (SELECT COUNT(*) FROM director) AS directors,
               (SELECT ROUND(AVG(rating), 2) FROM movie) AS avg_rating,
               (SELECT COUNT(*) FROM movie WHERE rating >= 9.0) AS masterpieces
    """)[0]


# ===============================================================
# 화면 1: 홈
# ===============================================================
def page_home():
    st.markdown("""<div class='hero'><h2>🎬 영화 관리 시스템</h2>
        <p>영화·장르·감독 정보를 검색하고 등록·수정·삭제할 수 있는 웹 데이터베이스 응용시스템입니다.</p></div>""",
                unsafe_allow_html=True)
    show_flash()
    s = get_stats()
    stat_tiles([("blue", "전체 영화 수", f"{s['movies']}편"),
                ("green", "평균 평점", s["avg_rating"] if s["avg_rating"] is not None else "-"),
                ("orange", "장르 수", f"{s['genres']}개"),
                ("red", "감독 수", f"{s['directors']}명")])
    st.write("")

    left, right = st.columns([1, 1.25])
    with left, card("blue", "genre-chart", "장르별 영화 수", ":material/bar_chart:"):
        rows = db.query("""
            SELECT g.genre_name AS 장르, COUNT(m.movie_id) AS 영화수
            FROM genre g LEFT JOIN movie m ON g.genre_id = m.genre_id
            GROUP BY g.genre_id ORDER BY 영화수 DESC, g.genre_name
        """)
        if rows:
            chart = alt.Chart(pd.DataFrame(rows)).mark_bar(
                cornerRadiusEnd=4, color="#2563eb").encode(
                x=alt.X("영화수:Q", title=None, axis=alt.Axis(tickMinStep=1)),
                y=alt.Y("장르:N", sort="-x", title=None),
                tooltip=["장르", "영화수"]).properties(height=300, background="#ffffff")
            st.altair_chart(chart, width="stretch")
    with right, card("green", "top5", "평점 TOP 5", ":material/star:"):
        top5 = movie_table(db.query(MOVIE_SELECT + " ORDER BY m.rating DESC, m.title LIMIT 5"))
        show_table(top5[["제목", "감독", "평점", "추천"]])
        st.caption("평점 9.0 이상 '명작', 8.0 이상 '추천'으로 표시됩니다.")

    with card("purple", "recent", "최근 등록된 영화", ":material/schedule:"):
        show_table(movie_table(db.query(MOVIE_SELECT + " ORDER BY m.movie_id DESC LIMIT 5")))


# ===============================================================
# 화면 2: 영화 조회 (Read)
# ===============================================================
def page_search():
    page_header("영화 조회", "등록된 영화를 검색하고 목록으로 조회할 수 있습니다.")
    show_flash()
    genres = get_genres()
    g_opts = [None] + [g["genre_id"] for g in genres]
    g_name = {g["genre_id"]: g["genre_name"] for g in genres}
    f = st.session_state.setdefault("filters", dict(
        keyword="", field="전체", genre_id=None, year=(1950, THIS_YEAR), min_rating=0.0, order="최신 개봉순"))

    main, side = st.columns([2, 1])
    with main:
        with card("blue", "search-cond", "검색 조건", ":material/search:"):
            with st.form("search_form", border=False):
                c1, c2, c3 = st.columns([3, 1.3, 0.8], vertical_alignment="bottom")
                keyword = c1.text_input("검색 키워드", value=f["keyword"], placeholder="제목, 감독, 줄거리 등")
                fields = ["전체", "제목", "감독", "줄거리"]
                field = c2.selectbox("검색 기준", fields, index=fields.index(f["field"]))
                submitted = c3.form_submit_button("검색", icon=":material/search:", type="primary",
                                                  width="stretch")
                c4, c5, c6, c7 = st.columns(4)
                genre_id = c4.selectbox("장르", g_opts, index=g_opts.index(f["genre_id"]) if f["genre_id"] in g_opts else 0,
                                        format_func=lambda i: "전체 장르" if i is None else g_name[i])
                year = c5.slider("개봉연도", 1950, THIS_YEAR, f["year"])
                min_rating = c6.slider("최소 평점", 0.0, 10.0, f["min_rating"], 0.5)
                orders = ["최신 개봉순", "평점 높은순", "제목순", "등록순"]
                order = c7.selectbox("정렬", orders, index=orders.index(f["order"]))
            if submitted:
                st.session_state.filters = dict(keyword=keyword, field=field, genre_id=genre_id,
                                                year=year, min_rating=min_rating, order=order)
                st.session_state.search_page = 1
                st.rerun()

        rows = search_movies(f["keyword"], f["field"], f["genre_id"], f["year"][0], f["year"][1],
                             f["min_rating"], f["order"])
        with card("green", "search-result", f"검색 결과 (총 {len(rows)}건)", ":material/list:"):
            if not rows:
                st.info("조건에 맞는 영화가 없습니다.")
                sel_movie = None
            else:
                per = st.session_state.get("per_page", 10)
                pages = max(1, (len(rows) + per - 1) // per)
                cur = min(st.session_state.get("search_page", 1), pages)
                part = rows[(cur - 1) * per: cur * per]
                event = show_table(movie_table(part).drop(columns=["상영시간(분)"]), on_select="rerun", selection_mode="single-row",
                                   key=f"result_{cur}_{per}")
                sel = event.selection.rows if event and event.selection else []
                sel_movie = part[sel[0]] if sel else None
                if sel_movie:
                    st.session_state.selected_movie = sel_movie["movie_id"]

                p1, p2, p3, _, p4 = st.columns([0.8, 0.6, 0.8, 1.6, 1.6], vertical_alignment="center")
                if p1.button("이전", disabled=cur <= 1, width="stretch"):
                    st.session_state.search_page = cur - 1
                    st.rerun()
                p2.markdown(f"<div style='text-align:center;font-weight:700;color:#1d4ed8'>{cur} / {pages}</div>",
                            unsafe_allow_html=True)
                if p3.button("다음", disabled=cur >= pages, width="stretch"):
                    st.session_state.search_page = cur + 1
                    st.rerun()
                new_per = p4.selectbox("페이지당", [5, 10, 20], index=[5, 10, 20].index(per),
                                       label_visibility="collapsed",
                                       format_func=lambda n: f"페이지당 {n}개")
                if new_per != per:
                    st.session_state.per_page = new_per
                    st.session_state.search_page = 1
                    st.rerun()
                st.caption("표의 왼쪽 칸을 눌러 영화를 선택하면 오른쪽에 상세 정보가 표시됩니다.")

    with side:
        with card("blue", "detail", "선택한 영화 상세 정보", ":material/description:"):
            m = sel_movie if rows else None
            if m is None and st.session_state.get("selected_movie"):
                m = get_movie(st.session_state.selected_movie)
            if m:
                detail_table(m)
            else:
                st.info("검색 결과에서 영화를 선택하세요.")
        with card("purple", "related", "관련 영화 (같은 감독)", ":material/link:"):
            if m:
                same = db.query(MOVIE_SELECT + " WHERE m.director_id = ? AND m.movie_id <> ? "
                                "ORDER BY m.release_year DESC", [m["director_id"], m["movie_id"]])
                if same:
                    df = pd.DataFrame(same)[["movie_id", "title", "release_year"]]
                    df.columns = ["영화ID", "제목", "개봉연도"]
                    st.dataframe(df, hide_index=True, width="stretch")
                else:
                    st.caption(f"{m['director_name']} 감독의 다른 영화가 없습니다.")
            else:
                st.caption("영화를 선택하면 같은 감독의 다른 영화가 표시됩니다.")

    s = get_stats()
    b1, b2 = st.columns([1.25, 1])
    with b1, card("orange", "stats", "영화 통계", ":material/monitoring:"):
        stat_tiles([("blue", "총 영화 수", s["movies"]), ("green", "명작(9.0↑)", s["masterpieces"]),
                    ("orange", "장르 수", s["genres"]), ("red", "감독 수", s["directors"])])
    with b2, card("purple", "quick", "빠른 작업", ":material/bolt:"):
        q1, q2, q3 = st.columns(3)
        q1.button("새 등록", icon=":material/add:", key="qa-create", on_click=go, args=("create",), width="stretch")
        has = st.session_state.get("selected_movie") is not None
        q2.button("선택 수정", icon=":material/edit:", key="qa-update", on_click=go, args=("update",),
                  disabled=not has, width="stretch")
        q3.button("선택 삭제", icon=":material/delete:", key="qa-delete", on_click=go, args=("delete",),
                  disabled=not has, width="stretch")


# ===============================================================
# 화면 3: 영화 등록 (Create)
# ===============================================================
def page_create():
    page_header("영화 등록", "새로운 영화 정보를 입력해 등록합니다. 별표(*)는 필수 항목입니다.")
    show_flash()
    left, right = st.columns([2, 1])
    with left, card("blue", "create", "영화 정보 입력", ":material/add_circle:"):
        data = movie_form("create_form")
        if data:
            try:
                res = db.execute(
                    "INSERT INTO movie (title, genre_id, director_id, release_year, running_time, rating, summary) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [data["title"], data["genre_id"], data["director_id"], data["release_year"],
                     data["running_time"], data["rating"], data["summary"]])
                st.session_state.selected_movie = res["lastrowid"]
                flash(f"'{data['title']}' 영화가 등록되었습니다. (영화ID: {res['lastrowid']})")
                st.rerun()
            except DBError as e:
                st.error(f"등록 중 오류가 발생했습니다: {e}")
    with right, card("green", "create-help", "입력 규칙", ":material/rule:"):
        st.markdown(f"""
- **제목**: 필수, 100자 이내
- **개봉연도**: 1888 ~ {THIS_YEAR + 5}
- **상영시간**: 1분 이상
- **평점**: 0.0 ~ 10.0
- 같은 **제목 + 개봉연도**는 중복 등록할 수 없습니다.
- 장르·감독이 목록에 없으면 **장르·감독 관리**에서 먼저 추가하세요.
""")


# ===============================================================
# 화면 4: 영화 수정 (Update)
# ===============================================================
def page_update():
    page_header("영화 수정", "등록된 영화를 선택해 정보를 수정합니다.")
    show_flash()
    left, right = st.columns([2, 1])
    with left, card("orange", "update", "수정할 영화 선택 및 정보 수정", ":material/edit:"):
        movie_id = movie_picker("수정할 영화 선택", "update_pick")
        if movie_id:
            m = get_movie(movie_id)
            data = movie_form(f"update_form_{movie_id}", movie=m)
            if data:
                try:
                    db.execute(
                        "UPDATE movie SET title=?, genre_id=?, director_id=?, release_year=?, "
                        "running_time=?, rating=?, summary=? WHERE movie_id=?",
                        [data["title"], data["genre_id"], data["director_id"], data["release_year"],
                         data["running_time"], data["rating"], data["summary"], movie_id])
                    flash(f"'{data['title']}' 영화 정보가 수정되었습니다.")
                    st.rerun()
                except DBError as e:
                    st.error(f"수정 중 오류가 발생했습니다: {e}")
    with right, card("blue", "update-now", "현재 저장된 정보", ":material/description:"):
        if movie_id:
            detail_table(get_movie(movie_id))


# ===============================================================
# 화면 5: 영화 삭제 (Delete)
# ===============================================================
def page_delete():
    page_header("영화 삭제", "등록된 영화를 선택해 삭제합니다. 삭제 전에 확인 절차를 거칩니다.")
    show_flash()
    left, right = st.columns([1.2, 1])
    with left, card("red", "delete", "삭제할 영화 선택", ":material/delete:"):
        movie_id = movie_picker("삭제할 영화 선택", "delete_pick")
        if movie_id:
            m = get_movie(movie_id)
            detail_table(m)
    with right, card("red", "delete-confirm", "삭제 확인", ":material/warning:"):
        if not movie_id:
            st.info("삭제할 영화가 없습니다.")
            return
        if st.session_state.get("confirm_delete") != movie_id:
            st.write("선택한 영화를 삭제하려면 아래 버튼을 누르세요.")
            if st.button("삭제", key="btn-delete-ask", icon=":material/delete:", width="stretch"):
                st.session_state.confirm_delete = movie_id
                st.rerun()
            return
        st.markdown(f"""<div class='confirm-box'><div class='icon'>⚠️</div>
            <div class='msg'>선택한 영화를 삭제하시겠습니까?</div>
            <div class='sub'>'{esc(m['title'])}' · 삭제 후에는 되돌릴 수 없습니다.</div></div>""",
                    unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        if c1.button("취소", key="btn-cancel", width="stretch"):
            st.session_state.pop("confirm_delete", None)
            st.rerun()
        if c2.button("삭제하기", key="btn-delete", width="stretch"):
            try:
                db.execute("DELETE FROM movie WHERE movie_id = ?", [movie_id])
                st.session_state.pop("confirm_delete", None)
                st.session_state.pop("selected_movie", None)
                flash(f"'{m['title']}' 영화가 삭제되었습니다.")
                st.rerun()
            except DBError as e:
                st.error(f"삭제 중 오류가 발생했습니다: {e}")


# ===============================================================
# 화면 6: 장르·감독 관리 (부모 테이블 CRUD + 참조 무결성)
# ===============================================================
def page_master():
    page_header("장르·감독 관리",
                "영화가 참조하는 장르와 감독을 관리합니다. 영화가 사용 중인 장르·감독은 삭제할 수 없습니다. (참조 무결성)")
    show_flash()
    tab_g, tab_d = st.tabs(["장르", "감독"])

    with tab_g:
        rows = db.query("""
            SELECT g.genre_id AS 장르ID, g.genre_name AS 장르명, g.description AS 설명,
                   COUNT(m.movie_id) AS 영화수
            FROM genre g LEFT JOIN movie m ON g.genre_id = m.genre_id
            GROUP BY g.genre_id ORDER BY g.genre_id
        """)
        with card("blue", "genre-list", f"장르 목록 (총 {len(rows)}개)", ":material/list:"):
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        with c1, card("green", "genre-add", "장르 추가", ":material/add_circle:"):
            with st.form("genre_add", clear_on_submit=True, border=False):
                name = st.text_input("장르명 *", max_chars=30)
                desc = st.text_input("설명", max_chars=100)
                if st.form_submit_button("추가", type="primary"):
                    if not name.strip():
                        st.error("장르명을 입력하세요.")
                    else:
                        try:
                            db.execute("INSERT INTO genre (genre_name, description) VALUES (?, ?)",
                                       [name.strip(), desc.strip() or None])
                            flash(f"장르 '{name.strip()}'이(가) 추가되었습니다.")
                            st.rerun()
                        except DBError as e:
                            st.error("이미 존재하는 장르명입니다." if "UNIQUE" in str(e) else f"오류: {e}")
        with c2, card("orange", "genre-edit", "장르 수정 / 삭제", ":material/edit:"):
            if rows:
                ids = [r["장르ID"] for r in rows]
                ginfo = {r["장르ID"]: r for r in rows}
                gid = st.selectbox("장르 선택", ids, key="genre_pick",
                                   format_func=lambda i: f"[{i}] {ginfo[i]['장르명']}")
                with st.form(f"genre_edit_{gid}", border=False):
                    new_name = st.text_input("장르명", value=ginfo[gid]["장르명"], max_chars=30)
                    new_desc = st.text_input("설명", value=ginfo[gid]["설명"] or "", max_chars=100)
                    b1, b2 = st.columns(2)
                    upd = b1.form_submit_button("수정", type="primary", width="stretch")
                    dele = b2.form_submit_button("삭제", width="stretch")
                if upd:
                    if not new_name.strip():
                        st.error("장르명을 입력하세요.")
                    else:
                        try:
                            db.execute("UPDATE genre SET genre_name=?, description=? WHERE genre_id=?",
                                       [new_name.strip(), new_desc.strip() or None, gid])
                            flash("장르 정보가 수정되었습니다.")
                            st.rerun()
                        except DBError as e:
                            st.error("이미 존재하는 장르명입니다." if "UNIQUE" in str(e) else f"오류: {e}")
                if dele:
                    if ginfo[gid]["영화수"] > 0:
                        st.error(f"이 장르를 사용하는 영화가 {ginfo[gid]['영화수']}편 있어 삭제할 수 없습니다. "
                                 "먼저 해당 영화의 장르를 변경하거나 영화를 삭제하세요.")
                    else:
                        try:
                            db.execute("DELETE FROM genre WHERE genre_id=?", [gid])
                            flash(f"장르 '{ginfo[gid]['장르명']}'이(가) 삭제되었습니다.")
                            st.rerun()
                        except DBError as e:
                            st.error(f"삭제할 수 없습니다: {e}")

    with tab_d:
        rows = db.query("""
            SELECT d.director_id AS 감독ID, d.director_name AS 감독명, d.nationality AS 국적,
                   d.birth_year AS 출생연도, COUNT(m.movie_id) AS 영화수
            FROM director d LEFT JOIN movie m ON d.director_id = m.director_id
            GROUP BY d.director_id ORDER BY d.director_id
        """)
        with card("blue", "director-list", f"감독 목록 (총 {len(rows)}명)", ":material/list:"):
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        c1, c2 = st.columns(2)
        with c1, card("green", "director-add", "감독 추가", ":material/person_add:"):
            with st.form("director_add", clear_on_submit=True, border=False):
                name = st.text_input("감독명 *", max_chars=50)
                nat = st.text_input("국적", max_chars=30)
                by = st.number_input("출생연도", min_value=1850, max_value=2025, value=1975, step=1)
                if st.form_submit_button("추가", type="primary"):
                    if not name.strip():
                        st.error("감독명을 입력하세요.")
                    else:
                        try:
                            db.execute("INSERT INTO director (director_name, nationality, birth_year) "
                                       "VALUES (?, ?, ?)", [name.strip(), nat.strip() or None, int(by)])
                            flash(f"감독 '{name.strip()}'이(가) 추가되었습니다.")
                            st.rerun()
                        except DBError as e:
                            st.error(f"오류: {e}")
        with c2, card("orange", "director-edit", "감독 수정 / 삭제", ":material/edit:"):
            if rows:
                ids = [r["감독ID"] for r in rows]
                dinfo = {r["감독ID"]: r for r in rows}
                did = st.selectbox("감독 선택", ids, key="director_pick",
                                   format_func=lambda i: f"[{i}] {dinfo[i]['감독명']}")
                with st.form(f"director_edit_{did}", border=False):
                    new_name = st.text_input("감독명", value=dinfo[did]["감독명"], max_chars=50)
                    new_nat = st.text_input("국적", value=dinfo[did]["국적"] or "", max_chars=30)
                    new_by = st.number_input("출생연도", min_value=1850, max_value=2025, step=1,
                                             value=dinfo[did]["출생연도"] or 1975)
                    b1, b2 = st.columns(2)
                    upd = b1.form_submit_button("수정", type="primary", width="stretch")
                    dele = b2.form_submit_button("삭제", width="stretch")
                if upd:
                    if not new_name.strip():
                        st.error("감독명을 입력하세요.")
                    else:
                        db.execute("UPDATE director SET director_name=?, nationality=?, birth_year=? "
                                   "WHERE director_id=?",
                                   [new_name.strip(), new_nat.strip() or None, int(new_by), did])
                        flash("감독 정보가 수정되었습니다.")
                        st.rerun()
                if dele:
                    if dinfo[did]["영화수"] > 0:
                        st.error(f"이 감독의 영화가 {dinfo[did]['영화수']}편 등록되어 있어 삭제할 수 없습니다. "
                                 "먼저 해당 영화를 삭제하거나 감독을 변경하세요.")
                    else:
                        try:
                            db.execute("DELETE FROM director WHERE director_id=?", [did])
                            flash(f"감독 '{dinfo[did]['감독명']}'이(가) 삭제되었습니다.")
                            st.rerun()
                        except DBError as e:
                            st.error(f"삭제할 수 없습니다: {e}")


# ===============================================================
# 화면 7: 소개
# ===============================================================
def page_about():
    page_header("시스템 소개", "데이터베이스 교과목 프로젝트로 제작한 웹 기반 데이터베이스 응용시스템입니다.")
    left, right = st.columns(2)
    with left, card("blue", "about-tech", "사용 기술", ":material/build:"):
        st.markdown(f"""
<table class='kv'>
<tr><th>웹 프레임워크</th><td>Streamlit (Python)</td></tr>
<tr><th>데이터베이스</th><td>{esc(db.kind)} · Turso (SQLite 호환 클라우드 DB)</td></tr>
<tr><th>코드 저장소</th><td>GitHub</td></tr>
<tr><th>배포</th><td>Streamlit Community Cloud</td></tr>
<tr><th>주요 기능</th><td>영화 검색·등록·수정·삭제(CRUD), 장르·감독 관리, 통계</td></tr>
</table>""", unsafe_allow_html=True)
    with right, card("green", "about-db", "데이터베이스 구조 (테이블 3개)", ":material/database:"):
        st.markdown("""
<table class='kv'>
<tr><th>genre (장르)</th><td>PK genre_id</td></tr>
<tr><th>director (감독)</th><td>PK director_id</td></tr>
<tr><th>movie (영화)</th><td>PK movie_id · FK genre_id → genre · FK director_id → director</td></tr>
<tr><th>관계</th><td>장르 1 : N 영화, 감독 1 : N 영화</td></tr>
</table>""", unsafe_allow_html=True)


# ===============================================================
# 실행
# ===============================================================
ROUTES = {"home": page_home, "search": page_search, "create": page_create, "update": page_update,
          "delete": page_delete, "master": page_master, "about": page_about}

top_bar()
side_menu()
ROUTES[st.session_state.page]()
