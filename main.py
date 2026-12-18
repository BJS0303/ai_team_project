import os
import sqlite3
import hashlib
import secrets
import html

from fastapi import FastAPI, Request, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

app = FastAPI(title="AI 팀 협업 도우미")

app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SESSION_SECRET", "local-development-secret")
)
DB_NAME = "database.db"


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password, salt):
    return hashlib.pbkdf2_hmac(
        "sha256", password.encode(), salt.encode(), 100000
    ).hex()


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS teams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            team_name TEXT UNIQUE NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            team_name TEXT,
            username TEXT UNIQUE,
            password_hash TEXT,
            salt TEXT,
            role TEXT
        )
    """)

    cursor.execute(
        "SELECT id FROM users WHERE username = ?", ("master",)
    )

    if cursor.fetchone() is None:
        salt = secrets.token_hex(16)
        password_hash = hash_password("master1234", salt)

        cursor.execute("""
            INSERT INTO users
            (team_name, username, password_hash, salt, role)
            VALUES (?, ?, ?, ?, ?)
        """, (None, "master", password_hash, salt, "master"))

    conn.commit()
    conn.close()


init_db()


def page_style():
    return """
    <style>
        body {
            font-family: Arial, sans-serif;
            background: #f4f6f9;
            padding: 40px 20px;
        }
        .container {
            max-width: 850px;
            margin: auto;
        }
        .card {
            background: white;
            padding: 25px;
            border-radius: 12px;
            margin-bottom: 20px;
        }
        input, button {
            padding: 11px;
            margin: 5px 0;
            border-radius: 6px;
            border: 1px solid #ddd;
        }
        input { width: 95%; }
        button {
            background: #263b60;
            color: white;
            cursor: pointer;
            border: none;
        }
        .delete { background: #b43b3b; }
        .team {
            border-bottom: 1px solid #eee;
            padding: 12px 0;
        }
        .message { color: #263b60; }
    </style>
    """


def is_master(request):
    return request.session.get("role") == "master"


@app.get("/", response_class=HTMLResponse)
def login_page():
    return """
    <!DOCTYPE html>
    <html lang="ko">
    <head>
        <meta charset="UTF-8">
        <title>AI 팀 협업 도우미</title>
    </head>
    <body style="font-family:Arial;text-align:center;padding:80px;background:#f4f6f9">
        <h1>AI 팀 협업 도우미</h1>
        <p>계정 정보를 입력해 주세요.</p>
        <form action="/login" method="post">
            <input name="username" placeholder="아이디" required><br><br>
            <input name="password" type="password"
                   placeholder="비밀번호" required><br><br>
            <button type="submit">로그인</button>
        </form>
    </body>
    </html>
    """


@app.post("/login")
def login(request: Request,
          username: str = Form(...),
          password: str = Form(...)):

    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()
    conn.close()

    if user is None:
        return HTMLResponse("존재하지 않는 계정입니다. <a href='/'>돌아가기</a>")

    input_hash = hash_password(password, user["salt"])

    if not secrets.compare_digest(input_hash, user["password_hash"]):
        return HTMLResponse("비밀번호가 올바르지 않습니다. <a href='/'>돌아가기</a>")

    request.session.clear()
    request.session["username"] = user["username"]
    request.session["role"] = user["role"]
    request.session["team_name"] = user["team_name"]

    return RedirectResponse("/my-page", status_code=303)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):

    if "username" not in request.session:
        return RedirectResponse("/", status_code=303)

    if not is_master(request):
        return HTMLResponse("팀원 대시보드는 다음 단계에서 구현할 예정입니다.")

    conn = get_db()
    teams = conn.execute(
        "SELECT * FROM teams ORDER BY id DESC"
    ).fetchall()

    result = ""

    for team in teams:
        team_name = html.escape(team["team_name"])
        members = conn.execute(
            "SELECT username, role FROM users WHERE team_name = ?",
            (team["team_name"],)
        ).fetchall()

        member_text = ", ".join(
            html.escape(member["username"]) +
            (" (팀장)" if member["role"] == "leader" else " (팀원)")
            for member in members
        )

        result += f"""
        <div class="team">
            <h3>{team_name}</h3>
            <p>계정: {member_text or "계정 없음"}</p>
            <form action="/admin/delete-team" method="post">
                <input type="hidden" name="team_name" value="{team_name}">
                <button class="delete" type="submit">팀 삭제</button>
            </form>
        </div>
        """

    conn.close()

    return f"""
    <!DOCTYPE html>
    <html lang="ko">
    <head>
        <meta charset="UTF-8">
        <title>관리자 대시보드</title>
        {page_style()}
    </head>
    <body>
    <div class="container">
        <div class="card">
            <h1>관리자 대시보드</h1>
            <p>관리자 {html.escape(request.session["username"])}님, 환영합니다.</p>
            <form action="/logout" method="post">
                <button type="submit">로그아웃</button>
            </form>
        </div>

        <div class="card">
            <h2>새 팀 만들기</h2>
            <form action="/admin/create-team" method="post">
                <input name="team_name" placeholder="팀 이름" required>
                <input name="leader_username" placeholder="팀장 아이디" required>
                <input name="leader_password" type="password"
                       placeholder="팀장 비밀번호" required>
                <button type="submit">팀 생성</button>
            </form>
        </div>

        <div class="card">
            <h2>생성된 팀 목록 ({len(teams)}개)</h2>
            {result or "<p>아직 생성된 팀이 없습니다.</p>"}
        </div>
    </div>
    </body>
    </html>
    """


@app.post("/admin/create-team")
def create_team(
    request: Request,
    team_name: str = Form(...),
    leader_username: str = Form(...),
    leader_password: str = Form(...)
):
    if not is_master(request):
        return HTMLResponse("관리자 권한이 필요합니다.", status_code=403)

    team_name = team_name.strip()
    leader_username = leader_username.strip()

    if not team_name or not leader_username or len(leader_password) < 4:
        return HTMLResponse(
            "팀 이름과 아이디를 입력하고 비밀번호는 4자 이상으로 설정해 주세요."
        )

    conn = get_db()

    try:
        salt = secrets.token_hex(16)
        password_hash = hash_password(leader_password, salt)

        conn.execute(
            "INSERT INTO teams (team_name) VALUES (?)",
            (team_name,)
        )

        conn.execute("""
            INSERT INTO users
            (team_name, username, password_hash, salt, role)
            VALUES (?, ?, ?, ?, ?)
        """, (team_name, leader_username, password_hash, salt, "leader"))

        conn.commit()

    except sqlite3.IntegrityError:
        conn.rollback()
        return HTMLResponse(
            "이미 존재하는 팀 이름 또는 아이디입니다. <a href='/dashboard'>돌아가기</a>"
        )
    finally:
        conn.close()

    return RedirectResponse("/dashboard", status_code=303)


@app.post("/admin/delete-team")
def delete_team(
    request: Request,
    team_name: str = Form(...)
):
    if not is_master(request):
        return HTMLResponse("관리자 권한이 필요합니다.", status_code=403)

    conn = get_db()
    conn.execute("DELETE FROM users WHERE team_name = ?", (team_name,))
    conn.execute("DELETE FROM teams WHERE team_name = ?", (team_name,))
    conn.commit()
    conn.close()

    return RedirectResponse("/dashboard", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@app.get("/health")
def health():
    return {"status": "ok"}
# 팀장 대시보드
@app.get("/team-dashboard", response_class=HTMLResponse)
def team_dashboard(request: Request):
    if request.session.get("role") != "leader":
        return HTMLResponse("팀장 권한이 필요합니다.", status_code=403)

    team_name = request.session["team_name"]
    conn = get_db()

    members = conn.execute(
        "SELECT username, role FROM users WHERE team_name = ?",
        (team_name,)
    ).fetchall()

    shared_projects = conn.execute("""
        SELECT id, project_name, created_at
        FROM projects
        WHERE team_name = ?
        AND project_type = 'team'
        ORDER BY id DESC
    """, (team_name,)).fetchall()

    conn.close()

    member_list = ""

    for member in members:
        member_list += f"""
        <li>{html.escape(member["username"])} - {html.escape(member["role"])}</li>
        """

    project_list = ""

    for project in shared_projects:
        project_list += f"""
        <li>
            <a href="/project/{project['id']}">
                {html.escape(project['project_name'])}
            </a>
        </li>
        """

    if not project_list:
        project_list = "<li>아직 공유된 프로젝트가 없습니다.</li>"

    return f"""
    <!DOCTYPE html>
    <html lang="ko">
    <head>
        <meta charset="UTF-8">
        <title>팀 대시보드</title>
        {page_style()}
    </head>
    <body>
        <div class="container">
            <div class="card">
                <h1>{html.escape(team_name)} 팀 대시보드</h1>
                <p>팀장 {html.escape(request.session["username"])}님</p>
            </div>

            <div class="card">
                <h2>팀원 계정 생성</h2>
                <form action="/team/create-member" method="post">
                    <input name="username" placeholder="팀원 아이디" required>
                    <input name="password" type="password"
                           placeholder="비밀번호" required>
                    <button type="submit">팀원 생성</button>
                </form>
            </div>

            <div class="card">
                <h2>우리 팀원 목록</h2>
                <ul>{member_list}</ul>
            </div>

            <div class="card">
                <h2>팀 공유 프로젝트</h2>
                <ul>{project_list}</ul>
            </div>

            <div class="card">
                <form action="/logout" method="post">
                    <button type="submit">로그아웃</button>
                </form>
            </div>
        </div>
    </body>
    </html>
    """


# 팀원 계정 생성 처리
@app.post("/team/create-member")
def create_member(
    request: Request,
    username: str = Form(...),
    password: str = Form(...)
):
    if request.session.get("role") != "leader":
        return HTMLResponse("팀장 권한이 필요합니다.", status_code=403)

    username = username.strip()

    if not username or len(password) < 4:
        return HTMLResponse("아이디를 입력하고 비밀번호는 4자 이상으로 설정해 주세요.")

    team_name = request.session["team_name"]

    conn = get_db()

    try:
        salt = secrets.token_hex(16)
        password_hash = hash_password(password, salt)

        conn.execute("""
            INSERT INTO users
            (team_name, username, password_hash, salt, role)
            VALUES (?, ?, ?, ?, ?)
        """, (team_name, username, password_hash, salt, "member"))

        conn.commit()

    except sqlite3.IntegrityError:
        conn.rollback()
        conn.close()
        return HTMLResponse(
            "이미 사용 중인 아이디입니다. <a href='/team-dashboard'>돌아가기</a>"
        )

    conn.close()

    return RedirectResponse("/team-dashboard", status_code=303)


# 로그인 후 역할별 화면 이동
@app.get("/my-page")
def my_page(request: Request):
    role = request.session.get("role")

    if role == "master":
        return RedirectResponse("/dashboard", status_code=303)

    if role == "leader":
        return RedirectResponse("/team-dashboard", status_code=303)

    if role == "member":
        return RedirectResponse("/member-dashboard", status_code=303)

    return RedirectResponse("/", status_code=303)
    # 개인 프로젝트 데이터베이스 준비
def init_projects():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            team_name TEXT NOT NULL,
            owner_username TEXT NOT NULL,
            project_name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    columns = [
        row["name"]
        for row in conn.execute("PRAGMA table_info(projects)").fetchall()
    ]

    if "project_type" not in columns:
        conn.execute("""
            ALTER TABLE projects
            ADD COLUMN project_type TEXT NOT NULL DEFAULT 'personal'
        """)

    if "creator_username" not in columns:
        conn.execute("""
            ALTER TABLE projects
            ADD COLUMN creator_username TEXT
        """)

    conn.commit()
    conn.close()


init_projects()
def init_project_members():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS project_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            username TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'participant',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(project_id, username)
        )
    """)
    conn.execute("""
        INSERT OR IGNORE INTO project_members
        (project_id, username, role)
        SELECT id, owner_username, 'owner'
        FROM projects
    """)
    conn.commit()
    conn.close()


init_project_members()

# 팀원 개인 프로젝트 화면
@app.get("/member-dashboard", response_class=HTMLResponse)
def member_dashboard(request: Request):

    if request.session.get("role") != "member":
        return HTMLResponse("팀원 권한이 필요합니다.", status_code=403)

    username = request.session["username"]
    team_name = request.session["team_name"]

    conn = get_db()

    projects = conn.execute("""
    SELECT DISTINCT p.id, p.project_name, p.created_at
    FROM projects p
    JOIN project_members pm
        ON p.id = pm.project_id
    WHERE pm.username = ?
    AND p.team_name = ?
    ORDER BY p.id DESC
""", (username, team_name)).fetchall()

    conn.close()

    project_list = ""

    for project in projects:
        project_name = html.escape(project["project_name"])

        project_list += f"""
        <div class="team">
            <h3>{project_name}</h3>
            <a href="/project/{project["id"]}">프로젝트 열기</a>
            <a href="/project/{project["id"]}/chat">대화방</a>
            <form action="/project/share" method="post">
    <input type="hidden" name="project_id"
           value="{project['id']}">
    <button type="submit">팀 프로젝트로 전환</button>
</form>
            <p>프로젝트 번호: {project["id"]}</p>

            <form action="/project/delete" method="post">
                <input type="hidden" name="project_id"
                       value="{project["id"]}">
                <button class="delete" type="submit">프로젝트 삭제</button>
            </form>
        </div>
        """

    return f"""
    <!DOCTYPE html>
    <html lang="ko">
    <head>
        <meta charset="UTF-8">
        <title>개인 프로젝트</title>
        {page_style()}
    </head>
    <body>
        <div class="container">
            <div class="card">
                <h1>개인 프로젝트 관리</h1>
                <p>팀: {html.escape(team_name)}</p>
                <p>사용자: {html.escape(username)}</p>
            </div>

            <div class="card">
                <h2>새 프로젝트 만들기</h2>

                <form action="/project/create" method="post">
                    <input name="project_name"
                           placeholder="프로젝트 이름을 입력하세요"
                           required>
                    <button type="submit">프로젝트 생성</button>
                </form>
            </div>

            <div class="card">
                <h2>내 프로젝트 ({len(projects)}개)</h2>
                {project_list or "<p>아직 프로젝트가 없습니다.</p>"}
            </div>

            <div class="card">
                <form action="/logout" method="post">
                    <button type="submit">로그아웃</button>
                </form>
            </div>
        </div>
    </body>
    </html>
    """


# 개인 프로젝트 생성
@app.post("/project/create")
def create_project(
    request: Request,
    project_name: str = Form(...)
):
    if request.session.get("role") != "member":
        return HTMLResponse("팀원 권한이 필요합니다.", status_code=403)

    project_name = project_name.strip()

    if not project_name:
        return HTMLResponse("프로젝트 이름을 입력해 주세요.")

    username = request.session["username"]
    team_name = request.session["team_name"]

    conn = get_db()

    cursor = conn.execute("""
        INSERT INTO projects
        (team_name, owner_username, project_name, creator_username)
        VALUES (?, ?, ?, ?)
    """, (
        team_name,
        username,
        project_name,
        username
    ))

    project_id = cursor.lastrowid

    conn.execute("""
        INSERT INTO project_members
        (project_id, username, role)
        VALUES (?, ?, 'owner')
    """, (project_id, username))

    conn.commit()
    conn.close()

    return RedirectResponse("/member-dashboard", status_code=303)
@app.post("/project/share")
def share_project(
    request: Request,
    project_id: int = Form(...)
):
    if request.session.get("role") != "member":
        return HTMLResponse("팀원 권한이 필요합니다.", status_code=403)

    username = request.session["username"]
    team_name = request.session["team_name"]

    conn = get_db()

    project = conn.execute("""
        SELECT * FROM projects
        WHERE id = ?
        AND owner_username = ?
        AND team_name = ?
    """, (project_id, username, team_name)).fetchone()

    if project is None:
        conn.close()
        return HTMLResponse("프로젝트 소유자만 전환할 수 있습니다.", status_code=403)

    leader = conn.execute("""
        SELECT username FROM users
        WHERE team_name = ?
        AND role = 'leader'
    """, (team_name,)).fetchone()

    if leader is None:
        conn.close()
        return HTMLResponse("팀장을 찾을 수 없습니다.", status_code=404)

    conn.execute("""
        UPDATE projects
        SET project_type = 'team',
            owner_username = ?
        WHERE id = ?
    """, (leader["username"], project_id))

    conn.execute("""
        INSERT OR REPLACE INTO project_members
        (project_id, username, role)
        VALUES (?, ?, 'owner')
    """, (project_id, leader["username"]))

    conn.execute("""
        INSERT OR REPLACE INTO project_members
        (project_id, username, role)
        VALUES (?, ?, 'deputy')
    """, (project_id, username))

    conn.commit()
    conn.close()

    return RedirectResponse("/member-dashboard", status_code=303)

# 개인 프로젝트 삭제
@app.post("/project/delete")
def delete_project(
    request: Request,
    project_id: int = Form(...)
):

    if request.session.get("role") != "member":
        return HTMLResponse("팀원 권한이 필요합니다.", status_code=403)

    conn = get_db()

    conn.execute("""
        DELETE FROM projects
        WHERE id = ?
        AND owner_username = ?
        AND team_name = ?
    """, (
        project_id,
        request.session["username"],
        request.session["team_name"]
    ))

    conn.commit()
    conn.close()

    return RedirectResponse("/member-dashboard", status_code=303)
# 프로젝트 파일 데이터베이스 준비
def init_project_files():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS project_files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            team_name TEXT NOT NULL,
            owner_username TEXT NOT NULL,
            file_name TEXT NOT NULL,
            file_path TEXT NOT NULL DEFAULT '',
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


init_project_files()
conn = get_db()

columns = [
    row["name"]
    for row in conn.execute("PRAGMA table_info(project_files)").fetchall()
]

if "file_path" not in columns:
    conn.execute(
        "ALTER TABLE project_files ADD COLUMN file_path TEXT NOT NULL DEFAULT ''"
    )

conn.commit()
conn.close()
def init_project_folders():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS project_folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            team_name TEXT NOT NULL,
            owner_username TEXT NOT NULL,
            folder_name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


init_project_folders()
def init_project_folders():
    conn = get_db()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS project_folders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            owner_username TEXT NOT NULL,
            team_name TEXT NOT NULL,
            folder_name TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    conn.commit()
    conn.close()


init_project_folders()

# 현재 사용자가 접근할 수 있는 개인 프로젝트인지 확인
def get_owned_project(request, project_id):
    role = request.session.get("role")
    username = request.session.get("username")
    team_name = request.session.get("team_name")

    if role not in ["member", "leader"]:
        return None

    conn = get_db()

    if role == "leader":
        project = conn.execute("""
            SELECT *
            FROM projects
            WHERE id = ?
            AND team_name = ?
            AND owner_username = ?
        """, (project_id, team_name, username)).fetchone()

    else:
        project = conn.execute("""
            SELECT p.*
            FROM projects p
            JOIN project_members pm
                ON p.id = pm.project_id
            WHERE p.id = ?
            AND p.team_name = ?
            AND pm.username = ?
        """, (project_id, team_name, username)).fetchone()

    conn.close()
    return project


# 프로젝트 파일 목록 화면
@app.post("/project/invite")
def invite_project_member(
    request: Request,
    project_id: int = Form(...),
    username: str = Form(...)
):
    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    conn = get_db()

    current_user = request.session["username"]

    inviter = conn.execute("""
        SELECT role
        FROM project_members
        WHERE project_id = ?
        AND username = ?
    """, (project_id, current_user)).fetchone()

    if inviter is None or inviter["role"] not in ["owner", "deputy"]:
        conn.close()
        return HTMLResponse("초대 권한이 없습니다.", status_code=403)

    invited_user = conn.execute("""
        SELECT username
        FROM users
        WHERE username = ?
        AND team_name = ?
        AND role = 'member'
    """, (username, project["team_name"])).fetchone()

    if invited_user is None:
        conn.close()
        return HTMLResponse("해당 팀에 존재하지 않는 팀원입니다.")

    existing_member = conn.execute("""
        SELECT id
        FROM project_members
        WHERE project_id = ?
        AND username = ?
    """, (project_id, username)).fetchone()

    if existing_member:
        conn.close()
        return HTMLResponse("이미 프로젝트 참여자입니다.")

    conn.execute("""
        INSERT INTO project_members
        (project_id, username, role)
        VALUES (?, ?, 'participant')
    """, (project_id, username))

    conn.commit()
    conn.close()

    return RedirectResponse(
        url=f"/project/{project_id}",
        status_code=303
    )
@app.post("/project/transfer")
def transfer_project_owner(
    request: Request,
    project_id: int = Form(...),
    new_owner: str = Form(...)
):
    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    username = request.session.get("username")

    conn = get_db()

    current_member = conn.execute("""
        SELECT role FROM project_members
        WHERE project_id = ? AND username = ?
    """, (project_id, username)).fetchone()

    target_member = conn.execute("""
        SELECT role FROM project_members
        WHERE project_id = ? AND username = ?
    """, (project_id, new_owner)).fetchone()

    if current_member is None or current_member["role"] != "owner":
        conn.close()
        return HTMLResponse("소유자만 이전할 수 있습니다.", status_code=403)

    if target_member is None:
        conn.close()
        return HTMLResponse("프로젝트 참여자가 아닙니다.", status_code=400)

    conn.execute("""
        UPDATE project_members
        SET role = 'owner'
        WHERE project_id = ? AND username = ?
    """, (project_id, new_owner))

    conn.execute("""
        UPDATE project_members
        SET role = 'deputy'
        WHERE project_id = ? AND username = ?
    """, (project_id, username))

    conn.execute("""
        UPDATE projects
        SET owner_username = ?
        WHERE id = ?
    """, (new_owner, project_id))

    conn.commit()
    conn.close()

    return RedirectResponse(
        f"/project/{project_id}",
        status_code=303
    )
@app.get("/project/{project_id}", response_class=HTMLResponse)
def project_detail(request: Request, project_id: int, search: str = ""):

    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    conn = get_db()

    files = conn.execute("""
        SELECT id, file_name
        FROM project_files
        WHERE project_id = ?
        AND team_name = ?
        AND (file_name LIKE ? OR content LIKE ?)
        ORDER BY id DESC
    """, (
        project_id,
        request.session["team_name"],
        "%" + search + "%",
        "%" + search + "%"
    )).fetchall()

    folders = conn.execute("""
        SELECT id, folder_name
        FROM project_folders
        WHERE project_id = ?
        AND team_name = ?
        ORDER BY id DESC
    """, (
        project_id,
        request.session["team_name"]
    )).fetchall()

    project_members = conn.execute("""
        SELECT username, role
        FROM project_members
        WHERE project_id = ?
        ORDER BY id ASC
    """, (project_id,)).fetchall()

    conn.close()

    project_member_list = ""

    for member in project_members:
        project_member_list += f"""
        <li>
            {html.escape(member["username"])}
            - {html.escape(member["role"])}
        </li>
        """

    folder_list = ""

    for folder in folders:
        folder_list += f"""
<div class="team">
    <h3>📁 {html.escape(folder["folder_name"])}</h3>

    <form action="/project-folder/delete" method="post">
        <input type="hidden" name="folder_id" value="{folder['id']}">
        <input type="hidden" name="project_id" value="{project_id}">
        <button class="delete" type="submit">폴더 삭제</button>
    </form>
</div>
"""

    file_list = ""

    for item in files:
        name = html.escape(item["file_name"])

        file_list += f"""
        <div class="team">
            <h3>{name}</h3>
            <a href="/project-file/{item['id']}">파일 열기 및 수정</a>

            <form action="/project-file/delete" method="post">
                <input type="hidden" name="file_id" value="{item['id']}">
                <input type="hidden" name="project_id" value="{project_id}">
                <button class="delete" type="submit">파일 삭제</button>
            </form>
        </div>
        """

    return f"""
    <!DOCTYPE html>
    <html lang="ko">
    <head>
        <meta charset="UTF-8">
        <title>프로젝트 파일 관리</title>
        {page_style()}
    </head>
    <body>
        <div class="container">
            <div class="card">
                <h1>{html.escape(project["project_name"])}</h1>
                <p>프로젝트 파일 관리</p>
                <a href="/member-dashboard">프로젝트 목록으로</a>
            </div>
            <div class="card">
    <h2>프로젝트 참여자</h2>
    <ul>
        {project_member_list or "<li>참여자가 없습니다.</li>"}
    </ul>

    <h3>팀원 초대</h3>
    <form action="/project/invite" method="post">
        <input type="hidden" name="project_id" value="{project_id}">
        <input name="username" placeholder="초대할 팀원 아이디" required>
        <button type="submit">팀원 초대</button>
    </form>
    <hr>
    <h3>프로젝트 소유권 이전</h3>
    <form action="/project/transfer" method="post">
        <input type="hidden" name="project_id" value="{project_id}">
        <input name="new_owner"
               placeholder="소유권을 넘길 팀원 아이디"
               required>
        <button type="submit">소유권 이전</button>
    </form>
    <hr>
    <h3>팀장 소유권 회수</h3>
    <form action="/project/reclaim" method="post">
        <input type="hidden" name="project_id" value="{project_id}">
        <button type="submit">팀장 소유권 회수</button>
    </form>
</div>
            <div class="card">
                <h2>파일 업로드</h2>
                <p>TXT, MD, CSV 파일만 업로드할 수 있습니다.</p>

                <form action="/project-file/upload"
                      method="post" enctype="multipart/form-data">
                    <input type="hidden" name="project_id"
                           value="{project_id}">
                    <input type="file" name="uploaded_file"
                           accept=".txt,.md,.csv" required>
                    <button type="submit">파일 업로드</button>
                </form>
            </div>
            <div class="card">
                <h2>폴더 만들기</h2>

                <form action="/project-folder/create" method="post">
                    <input type="hidden" name="project_id"
                           value="{project_id}">
                    <input type="text" name="folder_name"
                           placeholder="폴더 이름 (예: 데이터)" required>
                    <button type="submit">폴더 생성</button>
                </form>
            </div>
            <div class="card">
                <h2>파일 검색</h2>
                <form action="/project/{project_id}" method="get">
                    <input name="search" placeholder="파일 이름 검색"
                           value="{html.escape(search, quote=True)}">
                    <button type="submit">검색</button>
                </form>
            </div>

            <div class="card">
    <h2>폴더 목록 ({len(folders)}개)</h2>
    {folder_list or "<p>등록된 폴더가 없습니다.</p>"}
</div>

<div class="card">
    <h2>파일 목록 ({len(files)}개)</h2>
    {file_list or "<p>등록된 파일이 없습니다.</p>"}
</div>
        </div>
    </body>
    </html>
    """


# 파일 업로드
@app.post("/project-file/upload")
async def upload_project_file(
    request: Request,
    project_id: int = Form(...),
    uploaded_file: UploadFile = File(...)
):

    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    filename = uploaded_file.filename or ""
    filename = filename.replace("\\", "/").split("/")[-1]

    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    if extension not in ["txt", "md", "csv"]:
        return HTMLResponse("TXT, MD, CSV 파일만 업로드할 수 있습니다.")

    raw_content = await uploaded_file.read()

    if len(raw_content) > 2 * 1024 * 1024:
        return HTMLResponse("파일 크기는 2MB 이하여야 합니다.")

    try:
        content = raw_content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return HTMLResponse("UTF-8 형식의 텍스트 파일만 업로드할 수 있습니다.")

    conn = get_db()

    conn.execute("""
        INSERT INTO project_files
        (project_id, team_name, owner_username, file_name, content)
        VALUES (?, ?, ?, ?, ?)
    """, (
        project_id,
        request.session["team_name"],
        request.session["username"],
        filename,
        content
    ))

    conn.commit()
    conn.close()

    return RedirectResponse(f"/project/{project_id}", status_code=303)
@app.post("/project-folder/create")
def create_project_folder(
    request: Request,
    project_id: int = Form(...),
    folder_name: str = Form(...)
):
    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    folder_name = folder_name.strip()

    if not folder_name:
        return RedirectResponse(
            f"/project/{project_id}",
            status_code=303
        )

    conn = get_db()

    conn.execute(
        """
        INSERT INTO project_folders
        (project_id, owner_username, team_name, folder_name)
        VALUES (?, ?, ?, ?)
        """,
        (
            project_id,
            request.session["username"],
            request.session["team_name"],
            folder_name
        )
    )

    conn.commit()
    conn.close()

    return RedirectResponse(f"/project/{project_id}", status_code=303)
@app.post("/project-folder/delete")
def delete_project_folder(
    request: Request,
    folder_id: int = Form(...),
    project_id: int = Form(...)
):
    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    conn = get_db()

    conn.execute(
        """
        DELETE FROM project_folders
        WHERE id = ? AND project_id = ? AND team_name = ?
        """,
        (
            folder_id,
            project_id,
            request.session["team_name"]
        )
    )

    conn.commit()
    conn.close()

    return RedirectResponse(
        f"/project/{project_id}",
        status_code=303
    )


# 파일 열기 및 수정 화면
@app.get("/project-file/{file_id}", response_class=HTMLResponse)
def open_project_file(request: Request, file_id: int):

    if request.session.get("role") not in ["member", "leader"]:
        return HTMLResponse("로그인이 필요합니다.", status_code=403)

    conn = get_db()

    item = conn.execute("""
        SELECT *
        FROM project_files
        WHERE id = ?
        AND team_name = ?
    """, (
        file_id,
        request.session["team_name"]
    )).fetchone()

    conn.close()

    if item is None:
        return HTMLResponse("파일을 찾을 수 없습니다.", status_code=404)

    project = get_owned_project(request, item["project_id"])

    if project is None:
        return HTMLResponse("파일 접근 권한이 없습니다.", status_code=403)

    filename = html.escape(item["file_name"])
    content = html.escape(item["content"], quote=False)

    return f"""
    <!DOCTYPE html>
    <html lang="ko">
    <head>
        <meta charset="UTF-8">
        <title>파일 편집</title>
        {page_style()}
    </head>
    <body>
        <div class="container">
            <div class="card">
                <h2>{filename}</h2>
                <form action="/project-file/save" method="post">
                    <input type="hidden" name="file_id"
                           value="{file_id}">
                    <textarea name="content" rows="20"
                              style="width:98%;box-sizing:border-box;">{content}</textarea>
                    <button type="submit">변경 내용 저장</button>
                </form>
                <p><a href="/project/{item["project_id"]}">프로젝트로 돌아가기</a></p>
            </div>
        </div>
    </body>
    </html>
    """


# 파일 내용 저장
@app.post("/project-file/save")
def save_project_file(
    request: Request,
    file_id: int = Form(...),
    content: str = Form(...)
):
    conn = get_db()

    item = conn.execute("""
        SELECT id, project_id
        FROM project_files
        WHERE id = ?
        AND team_name = ?
    """, (
        file_id,
        request.session["team_name"]
    )).fetchone()

    if item is None:
        conn.close()
        return HTMLResponse("파일을 찾을 수 없습니다.", status_code=404)

    project_id = item["project_id"]
    conn.close()

    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    conn = get_db()

    conn.execute("""
        UPDATE project_files
        SET content = ?
        WHERE id = ?
        AND project_id = ?
        AND team_name = ?
    """, (
        content,
        file_id,
        project_id,
        request.session["team_name"]
    ))

    conn.commit()
    conn.close()

    return RedirectResponse(
        f"/project/{project_id}",
        status_code=303
    )


# 파일 삭제
@app.post("/project-file/delete")
def delete_project_file(
    request: Request,
    file_id: int = Form(...),
    project_id: int = Form(...)
):
    if get_owned_project(request, project_id) is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    conn = get_db()

    conn.execute("""
        DELETE FROM project_files
        WHERE id = ?
        AND project_id = ?
        AND team_name = ?
    """, (
        file_id,
        project_id,
        request.session["team_name"]
    ))

    conn.commit()
    conn.close()

    return RedirectResponse(
        f"/project/{project_id}",
        status_code=303
    )
def init_chat_tables():
        conn = get_db()

        conn.execute("""
        CREATE TABLE IF NOT EXISTS project_threads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            owner_username TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '새 대화',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

        conn.execute("""
        CREATE TABLE IF NOT EXISTS project_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            thread_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

        conn.commit()
        conn.close()


init_chat_tables()
from fastapi.responses import HTMLResponse
from html import escape


@app.get("/project/{project_id}/chat")
def project_chat(request: Request, project_id: int):

    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    username = request.session.get("username")

    conn = get_db()

    threads = conn.execute(
        """
        SELECT * FROM project_threads
        WHERE project_id = ? AND owner_username = ?
        ORDER BY id DESC
        """,
        (project_id, username)
    ).fetchall()

    conn.close()

    thread_items = ""

    for thread in threads:
        thread_items += f"""
        <li style="margin:12px 0;">
            <a href="/project-thread/{thread['id']}">
                {escape(thread['title'])}
            </a>
        </li>
        """

    return HTMLResponse(f"""
    <!DOCTYPE html>
    <html lang="ko">
    <head>
        <meta charset="UTF-8">
        <title>프로젝트 대화방</title>
        {page_style()}
    </head>

    <body>
        <div class="container">
            <div class="card">
                <h2>{escape(project['project_name'])} - 대화방</h2>

                <h3>새 대화 시작</h3>

                <form action="/project-thread/create" method="post">
                    <input type="hidden" name="project_id" value="{project_id}">
                    <button type="submit">새 대화 만들기</button>
                </form>
            </div>

            <div class="card">
                <h3>내 대화 목록</h3>
                <ul>
                    {thread_items if thread_items else '<li>아직 대화가 없습니다.</li>'}
                </ul>
            </div>

            <div class="card">
                <a href="/project/{project_id}">프로젝트 파일 목록으로</a>
                <br><br>
                <a href="/member-dashboard">내 프로젝트 목록으로</a>
            </div>
        </div>
    </body>
    </html>
    """)
# 새 프로젝트 대화 생성
@app.post("/project-thread/create")
def create_project_thread(
    request: Request,
    project_id: int = Form(...)
):
    project = get_owned_project(request, project_id)

    if project is None:
        return HTMLResponse(
            "프로젝트 접근 권한이 없습니다.",
            status_code=403
        )

    username = request.session["username"]

    conn = get_db()

    cursor = conn.execute("""
        INSERT INTO project_threads
        (project_id, owner_username, title)
        VALUES (?, ?, ?)
    """, (
        project_id,
        username,
        "새 대화"
    ))

    thread_id = cursor.lastrowid

    conn.commit()
    conn.close()

    return RedirectResponse(
        f"/project-thread/{thread_id}",
        status_code=303
    )
@app.get("/project-thread/{thread_id}", response_class=HTMLResponse)
def open_project_thread(request: Request, thread_id: int):
    username = request.session.get("username")

    if not username:
        return RedirectResponse("/login", status_code=303)

    conn = get_db()

    thread = conn.execute("""
        SELECT *
        FROM project_threads
        WHERE id = ? AND owner_username = ?
    """, (thread_id, username)).fetchone()

    if thread is None:
        conn.close()
        return HTMLResponse("대화 접근 권한이 없습니다.", status_code=403)

    project = get_owned_project(request, thread["project_id"])

    if project is None:
        conn.close()
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    messages = conn.execute("""
        SELECT role, content
        FROM project_messages
        WHERE thread_id = ?
        ORDER BY id ASC
    """, (thread_id,)).fetchall()

    conn.close()

    message_list = ""

    for message in messages:
        message_list += f"""
        <div style="margin:12px 0; padding:12px; background:#f1f1f1;">
            <b>{escape(message["role"])}</b>
            <p>{escape(message["content"])}</p>
        </div>
        """

    return HTMLResponse(f"""
    <html>
    <body style="font-family:Arial; padding:30px;">
        <h2>{escape(thread["title"])}</h2>

        {message_list}

        <form action="/project-thread/{thread_id}/message" method="post">
            <div style="margin-bottom:15px;">
    <button type="button" onclick="setTemplate('다음 내용을 바탕으로 보고서를 작성해줘. 핵심 내용과 결론을 정리해줘.')">
        보고서 작성
    </button>

    <button type="button" onclick="setTemplate('다음 데이터를 분석하고 주요 특징과 패턴을 설명해줘.')">
        데이터 분석
    </button>

    <button type="button" onclick="setTemplate('다음 내용을 핵심만 간결하게 요약해줘.')">
        내용 요약
    </button>

    <button type="button" onclick="setTemplate('이 주제에 대한 창의적인 아이디어를 5가지 제안해줘.')">
        아이디어 도출
    </button>
</div>

<textarea id="message-content" name="content"
    placeholder="메시지를 입력하세요"
    required style="width:400px; height:100px;"></textarea>

<script>
function setTemplate(text) {{
    document.getElementById("message-content").value = text;
}}
</script>
            <br><br>
            <button type="submit">메시지 보내기</button>
        </form>

        <br>
        <a href="/project/{thread["project_id"]}/chat">대화 목록으로</a>
    </body>
    </html>
    """)
@app.post("/project-thread/{thread_id}/message")
def send_project_message(
    request: Request,
    thread_id: int,
    content: str = Form(...)
):
    username = request.session.get("username")

    if not username:
        return RedirectResponse("/login", status_code=303)

    content = content.strip()

    if not content:
        return RedirectResponse(
            f"/project-thread/{thread_id}",
            status_code=303
        )

    conn = get_db()

    thread = conn.execute("""
        SELECT *
        FROM project_threads
        WHERE id = ? AND owner_username = ?
    """, (thread_id, username)).fetchone()

    if thread is None:
        conn.close()
        return HTMLResponse("대화 접근 권한이 없습니다.", status_code=403)

    project = get_owned_project(request, thread["project_id"])

    if project is None:
        conn.close()
        return HTMLResponse("프로젝트 접근 권한이 없습니다.", status_code=403)

    conn.execute("""
        INSERT INTO project_messages
        (thread_id, role, content)
        VALUES (?, ?, ?)
    """, (thread_id, "user", content))

    conn.commit()
    conn.close()

    return RedirectResponse(
        f"/project-thread/{thread_id}",
        status_code=303
    )
@app.post("/project/reclaim")
def reclaim_project_owner(
    request: Request,
    project_id: int = Form(...)
):
    if request.session.get("role") != "leader":
        return HTMLResponse("팀장만 회수할 수 있습니다.", status_code=403)

    username = request.session.get("username")
    project = get_owned_project(request, project_id)

    if project is None or project["project_type"] != "team":
        return HTMLResponse("팀 프로젝트가 아닙니다.", status_code=403)

    conn = get_db()

    conn.execute("""
        UPDATE project_members
        SET role = 'deputy'
        WHERE project_id = ? AND role = 'owner'
    """, (project_id,))

    conn.execute("""
        UPDATE project_members
        SET role = 'owner'
        WHERE project_id = ? AND username = ?
    """, (project_id, username))

    conn.execute("""
        UPDATE projects
        SET owner_username = ?
        WHERE id = ?
    """, (username, project_id))

    conn.commit()
    conn.close()

    return RedirectResponse(
        f"/project/{project_id}",
        status_code=303
    )