"""
영화 관리 시스템 (Movie Management System)
- Streamlit + Turso(SQLite 호환 클라우드 DB)
- 기능: 영화 검색/추가/수정/삭제(CRUD), 장르·감독 관리, 통계
"""
import datetime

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
             "release_year", "running_time", "rating"]]
    df.columns = ["영화ID", "제목", "장르", "감독", "개봉연도", "상영시간(분)", "평점"]
    df["평점"] = df["평점"].map(lambda v: f"{v:.1f}" if pd.notna(v) else "-")
    return df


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

    with st.form(key, clear_on_submit=(movie is None)):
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


def movie_detail(m):
    st.markdown(f"### 🎞️ {m['title']}")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("장르", m["genre_name"])
    c2.metric("감독", m["director_name"])
    c3.metric("개봉연도", m["release_year"])
    c4.metric("평점", f"{m['rating']:.1f}" if m["rating"] is not None else "-")
    st.caption(f"영화ID {m['movie_id']} · 상영시간 {m['running_time'] or '-'}분 · 등록일시 {m['created_at']}")
    if m["summary"]:
        st.write(m["summary"])


# ---------------------------------------------------------------
# 화면 1: 홈 (통계)
# ---------------------------------------------------------------
def page_home():
    st.title("🎬 영화 관리 시스템")
    st.write("영화·장르·감독 정보를 검색하고 등록·수정·삭제할 수 있는 웹 데이터베이스 응용시스템입니다.")
    stats = db.query("""
        SELECT (SELECT COUNT(*) FROM movie)    AS movies,
               (SELECT COUNT(*) FROM genre)    AS genres,
               (SELECT COUNT(*) FROM director) AS directors,
               (SELECT ROUND(AVG(rating), 2) FROM movie) AS avg_rating
    """)[0]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("전체 영화 수", f"{stats['movies']}편")
    c2.metric("장르 수", f"{stats['genres']}개")
    c3.metric("감독 수", f"{stats['directors']}명")
    c4.metric("평균 평점", stats["avg_rating"] if stats["avg_rating"] is not None else "-")

    left, right = st.columns(2)
    with left:
        st.subheader("장르별 영화 수")
        rows = db.query("""
            SELECT g.genre_name AS 장르, COUNT(m.movie_id) AS 영화수
            FROM genre g LEFT JOIN movie m ON g.genre_id = m.genre_id
            GROUP BY g.genre_id ORDER BY 영화수 DESC, g.genre_name
        """)
        if rows:
            st.bar_chart(pd.DataFrame(rows).set_index("장르"), horizontal=True)
    with right:
        st.subheader("평점 TOP 5")
        top = db.query(MOVIE_SELECT + " ORDER BY m.rating DESC, m.title LIMIT 5")
        st.dataframe(movie_table(top), hide_index=True, width="stretch")

    st.subheader("최근 등록된 영화")
    recent = db.query(MOVIE_SELECT + " ORDER BY m.movie_id DESC LIMIT 5")
    st.dataframe(movie_table(recent), hide_index=True, width="stretch")


# ---------------------------------------------------------------
# 화면 2: 영화 조회 (검색 - Read)
# ---------------------------------------------------------------
def page_search():
    st.title("🔍 영화 조회")
    st.caption("조건을 지정해 영화를 검색하고, 표에서 행을 선택하면 상세 정보를 볼 수 있습니다.")
    show_flash()

    genres = get_genres()
    g_opts = [None] + [g["genre_id"] for g in genres]
    g_name = {g["genre_id"]: g["genre_name"] for g in genres}

    with st.container(border=True):
        c1, c2 = st.columns([3, 1])
        keyword = c1.text_input("검색 키워드", placeholder="제목, 감독, 줄거리 등")
        field = c2.selectbox("검색 기준", ["전체", "제목", "감독", "줄거리"])
        c3, c4, c5, c6 = st.columns(4)
        genre_id = c3.selectbox("장르", g_opts,
                                format_func=lambda i: "전체 장르" if i is None else g_name[i])
        year_from, year_to = c4.slider("개봉연도", 1950, THIS_YEAR, (1950, THIS_YEAR))
        min_rating = c5.slider("최소 평점", 0.0, 10.0, 0.0, 0.5)
        order = c6.selectbox("정렬", ["최신 개봉순", "평점 높은순", "제목순", "등록순"])

    rows = search_movies(keyword, field, genre_id, year_from, year_to, min_rating, order)
    st.subheader(f"검색 결과 (총 {len(rows)}건)")
    if not rows:
        st.info("조건에 맞는 영화가 없습니다.")
        return

    event = st.dataframe(movie_table(rows), hide_index=True, width="stretch",
                         on_select="rerun", selection_mode="single-row", key="search_table")
    sel = event.selection.rows if event and event.selection else []
    if sel:
        m = rows[sel[0]]
        st.session_state["selected_movie"] = m["movie_id"]
        with st.container(border=True):
            movie_detail(m)
            same = db.query(MOVIE_SELECT + " WHERE m.director_id = ? AND m.movie_id <> ? "
                            "ORDER BY m.release_year DESC", [m["director_id"], m["movie_id"]])
            if same:
                st.markdown(f"**같은 감독({m['director_name']})의 다른 영화**")
                st.dataframe(movie_table(same), hide_index=True, width="stretch")
            st.caption("👉 이 영화를 수정·삭제하려면 왼쪽 메뉴의 [영화 수정]/[영화 삭제]로 이동하세요. (선택 상태가 유지됩니다)")


# ---------------------------------------------------------------
# 화면 3: 영화 등록 (Create)
# ---------------------------------------------------------------
def page_create():
    st.title("➕ 영화 등록")
    st.caption("필수 입력 항목은 별표(\\*)로 표시되어 있습니다.")
    show_flash()
    data = movie_form("create_form")
    if data:
        try:
            res = db.execute(
                "INSERT INTO movie (title, genre_id, director_id, release_year, running_time, rating, summary) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [data["title"], data["genre_id"], data["director_id"], data["release_year"],
                 data["running_time"], data["rating"], data["summary"]])
            flash(f"'{data['title']}' 영화가 등록되었습니다. (영화ID: {res['lastrowid']})")
            st.rerun()
        except DBError as e:
            st.error(f"등록 중 오류가 발생했습니다: {e}")


# ---------------------------------------------------------------
# 화면 4: 영화 수정 (Update)
# ---------------------------------------------------------------
def page_update():
    st.title("✏️ 영화 수정")
    show_flash()
    movie_id = movie_picker("수정할 영화 선택", "update_pick")
    if not movie_id:
        return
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


# ---------------------------------------------------------------
# 화면 5: 영화 삭제 (Delete)
# ---------------------------------------------------------------
def page_delete():
    st.title("🗑️ 영화 삭제")
    show_flash()
    movie_id = movie_picker("삭제할 영화 선택", "delete_pick")
    if not movie_id:
        return
    m = get_movie(movie_id)
    with st.container(border=True):
        movie_detail(m)

    if st.session_state.get("confirm_delete") != movie_id:
        if st.button("삭제", type="primary"):
            st.session_state["confirm_delete"] = movie_id
            st.rerun()
        return

    st.error(f"⚠️ 선택한 영화 '{m['title']}'을(를) 삭제하시겠습니까? 삭제 후에는 되돌릴 수 없습니다.")
    c1, c2, _ = st.columns([1, 1, 4])
    if c1.button("취소", width="stretch"):
        st.session_state.pop("confirm_delete", None)
        st.rerun()
    if c2.button("삭제하기", type="primary", width="stretch"):
        try:
            db.execute("DELETE FROM movie WHERE movie_id = ?", [movie_id])
            st.session_state.pop("confirm_delete", None)
            st.session_state.pop("selected_movie", None)
            flash(f"'{m['title']}' 영화가 삭제되었습니다.")
            st.rerun()
        except DBError as e:
            st.error(f"삭제 중 오류가 발생했습니다: {e}")


# ---------------------------------------------------------------
# 화면 6: 장르·감독 관리 (부모 테이블 CRUD + 참조 무결성)
# ---------------------------------------------------------------
def page_master():
    st.title("🗂️ 장르·감독 관리")
    st.caption("영화가 참조하고 있는 장르·감독은 삭제할 수 없습니다. (참조 무결성 보장)")
    show_flash()
    tab_g, tab_d = st.tabs(["장르", "감독"])

    # ---------------- 장르 ----------------
    with tab_g:
        rows = db.query("""
            SELECT g.genre_id AS 장르ID, g.genre_name AS 장르명, g.description AS 설명,
                   COUNT(m.movie_id) AS 영화수
            FROM genre g LEFT JOIN movie m ON g.genre_id = m.genre_id
            GROUP BY g.genre_id ORDER BY g.genre_id
        """)
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        c1, c2 = st.columns(2)
        with c1, st.form("genre_add", clear_on_submit=True):
            st.markdown("**장르 추가**")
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

        with c2:
            st.markdown("**장르 수정 / 삭제**")
            if rows:
                ids = [r["장르ID"] for r in rows]
                ginfo = {r["장르ID"]: r for r in rows}
                gid = st.selectbox("장르 선택", ids, key="genre_pick",
                                   format_func=lambda i: f"[{i}] {ginfo[i]['장르명']}")
                with st.form(f"genre_edit_{gid}"):
                    new_name = st.text_input("장르명", value=ginfo[gid]["장르명"], max_chars=30)
                    new_desc = st.text_input("설명", value=ginfo[gid]["설명"] or "", max_chars=100)
                    b1, b2 = st.columns(2)
                    upd = b1.form_submit_button("수정", width="stretch")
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

    # ---------------- 감독 ----------------
    with tab_d:
        rows = db.query("""
            SELECT d.director_id AS 감독ID, d.director_name AS 감독명, d.nationality AS 국적,
                   d.birth_year AS 출생연도, COUNT(m.movie_id) AS 영화수
            FROM director d LEFT JOIN movie m ON d.director_id = m.director_id
            GROUP BY d.director_id ORDER BY d.director_id
        """)
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

        c1, c2 = st.columns(2)
        with c1, st.form("director_add", clear_on_submit=True):
            st.markdown("**감독 추가**")
            name = st.text_input("감독명 *", max_chars=50)
            nat = st.text_input("국적", max_chars=30)
            by = st.number_input("출생연도", min_value=1850, max_value=2025, value=1975, step=1)
            if st.form_submit_button("추가", type="primary"):
                if not name.strip():
                    st.error("감독명을 입력하세요.")
                else:
                    db.execute("INSERT INTO director (director_name, nationality, birth_year) VALUES (?, ?, ?)",
                               [name.strip(), nat.strip() or None, int(by)])
                    flash(f"감독 '{name.strip()}'이(가) 추가되었습니다.")
                    st.rerun()

        with c2:
            st.markdown("**감독 수정 / 삭제**")
            if rows:
                ids = [r["감독ID"] for r in rows]
                dinfo = {r["감독ID"]: r for r in rows}
                did = st.selectbox("감독 선택", ids, key="director_pick",
                                   format_func=lambda i: f"[{i}] {dinfo[i]['감독명']}")
                with st.form(f"director_edit_{did}"):
                    new_name = st.text_input("감독명", value=dinfo[did]["감독명"], max_chars=50)
                    new_nat = st.text_input("국적", value=dinfo[did]["국적"] or "", max_chars=30)
                    new_by = st.number_input("출생연도", min_value=1850, max_value=2025, step=1,
                                             value=dinfo[did]["출생연도"] or 1975)
                    b1, b2 = st.columns(2)
                    upd = b1.form_submit_button("수정", width="stretch")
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


# ---------------------------------------------------------------
# 화면 7: 소개 (DB 구조)
# ---------------------------------------------------------------
def page_about():
    st.title("ℹ️ 시스템 소개")
    st.markdown(f"""
**영화 관리 시스템**은 데이터베이스 교과목 프로젝트로 제작한 웹 기반 데이터베이스 응용시스템입니다.

- **웹 프레임워크**: Streamlit
- **데이터베이스**: {db.kind}
- **주요 기능**: 영화 검색·등록·수정·삭제(CRUD), 장르·감독 관리, 통계

#### 데이터베이스 구조 (테이블 3개)
| 테이블 | 설명 | 기본키(PK) | 외래키(FK) |
|---|---|---|---|
| genre | 장르 | genre_id | - |
| director | 감독 | director_id | - |
| movie | 영화 | movie_id | genre_id → genre, director_id → director |

- 장르(1) : 영화(N) — 하나의 장르에 여러 영화가 속함
- 감독(1) : 영화(N) — 한 명의 감독이 여러 영화를 연출함
""")


# ---------------------------------------------------------------
# 메뉴
# ---------------------------------------------------------------
PAGES = {
    "🏠 홈": page_home,
    "🔍 영화 조회": page_search,
    "➕ 영화 등록": page_create,
    "✏️ 영화 수정": page_update,
    "🗑️ 영화 삭제": page_delete,
    "🗂️ 장르·감독 관리": page_master,
    "ℹ️ 소개": page_about,
}

with st.sidebar:
    st.header("🎬 영화 관리 시스템")
    choice = st.radio("메뉴", list(PAGES.keys()), label_visibility="collapsed", key="menu")
    st.divider()
    st.caption(f"DB: {db.kind}")

PAGES[choice]()
