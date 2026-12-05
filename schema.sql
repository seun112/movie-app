-- =========================================================
-- 영화 관리 시스템 (Movie Management System) - 스키마
-- DBMS: Turso (libSQL, SQLite 호환)
-- 테이블 3개: genre(장르), director(감독), movie(영화)
-- 관계: genre 1 : N movie,  director 1 : N movie
-- =========================================================

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS movie;
DROP TABLE IF EXISTS director;
DROP TABLE IF EXISTS genre;

-- 1) 장르 테이블
CREATE TABLE genre (
    genre_id     INTEGER PRIMARY KEY AUTOINCREMENT,      -- PK
    genre_name   TEXT    NOT NULL UNIQUE,                -- 장르명 (중복 불가)
    description  TEXT                                    -- 장르 설명
);

-- 2) 감독 테이블
CREATE TABLE director (
    director_id   INTEGER PRIMARY KEY AUTOINCREMENT,     -- PK
    director_name TEXT    NOT NULL,                      -- 감독명
    nationality   TEXT,                                  -- 국적
    birth_year    INTEGER CHECK (birth_year BETWEEN 1850 AND 2025)
);

-- 3) 영화 테이블 (genre, director를 참조하는 N쪽 테이블)
CREATE TABLE movie (
    movie_id      INTEGER PRIMARY KEY AUTOINCREMENT,     -- PK
    title         TEXT    NOT NULL,                      -- 영화 제목
    genre_id      INTEGER NOT NULL,                      -- FK → genre
    director_id   INTEGER NOT NULL,                      -- FK → director
    release_year  INTEGER NOT NULL CHECK (release_year BETWEEN 1888 AND 2100),
    running_time  INTEGER CHECK (running_time > 0),      -- 상영시간(분)
    rating        REAL    CHECK (rating BETWEEN 0 AND 10),  -- 평점(0~10)
    summary       TEXT,                                  -- 줄거리
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', '+9 hours')),
    FOREIGN KEY (genre_id)    REFERENCES genre(genre_id)       ON DELETE RESTRICT,
    FOREIGN KEY (director_id) REFERENCES director(director_id) ON DELETE RESTRICT
);

-- 검색 성능을 위한 인덱스
CREATE INDEX idx_movie_title    ON movie(title);
CREATE INDEX idx_movie_genre    ON movie(genre_id);
CREATE INDEX idx_movie_director ON movie(director_id);
