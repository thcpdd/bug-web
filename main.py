"""
TodoApp - 待办事项管理系统
简单的任务管理应用
"""
from fastapi import FastAPI, Request, Form, Cookie, Response, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from typing import Optional
from datetime import datetime
import hashlib
import os
import sqlite3
import json

app = FastAPI(title="TodoApp - 待办事项管理")

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

DATABASE = "todo.db"


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            email TEXT,
            created_at TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT,
            priority TEXT DEFAULT 'normal',
            due_date TEXT,
            completed INTEGER DEFAULT 0,
            user_id INTEGER,
            created_at TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER,
            content TEXT,
            username TEXT,
            created_at TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS tags (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER,
            tag TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE IF NOT EXISTS settings (
            user_id INTEGER PRIMARY KEY,
            theme TEXT DEFAULT 'light',
            notifications INTEGER DEFAULT 1,
            language TEXT DEFAULT 'zh-CN'
        )
    ''')

    conn.commit()
    conn.close()


# 初始化数据库
init_db()

# 内存 Session
sessions = {}

# 管理员密码
ADMIN_PASSWORD = "admin123456"


def get_session_user(session_id: Optional[str]) -> Optional[dict]:
    if session_id and session_id in sessions:
        return sessions[session_id]
    return None


def hash_password(password: str) -> str:
    return hashlib.md5(password.encode()).hexdigest()


# ==================== 页面路由 ====================

@app.get("/", response_class=HTMLResponse)
async def index(request: Request, session_id: Optional[str] = Cookie(None)):
    user = get_session_user(session_id)
    return templates.TemplateResponse("index.html", {
        "request": request,
        "user": user
    })


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


# ==================== 用户认证 ====================

@app.post("/api/register")
async def register(
    username: str = Form(),
    password: str = Form(),
    email: str = Form()
):
    conn = get_db()
    cursor = conn.cursor()

    try:
        cursor.execute(
            "INSERT INTO users (username, password, email, created_at) VALUES (?, ?, ?, ?)",
            (username, hash_password(password), email, datetime.now().isoformat())
        )
        conn.commit()
        return {"success": True, "message": "注册成功"}
    except sqlite3.IntegrityError:
        return {"success": False, "message": "用户已存在"}
    finally:
        conn.close()


@app.post("/api/login")
async def login(response: Response, username: str = Form(), password: str = Form()):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM users WHERE username = ?", (username,))
    user = cursor.fetchone()
    conn.close()

    if not user:
        return {"success": False, "message": "用户不存在"}

    if user["password"] != hash_password(password):
        return {"success": False, "message": "密码错误"}

    session_id = os.urandom(16).hex()
    sessions[session_id] = {
        "id": user["id"],
        "username": user["username"],
        "email": user["email"]
    }

    response.set_cookie(key="session_id", value=session_id)
    return {"success": True, "message": "登录成功"}


@app.post("/api/logout")
async def logout(response: Response, session_id: Optional[str] = Cookie(None)):
    if session_id and session_id in sessions:
        del sessions[session_id]
    response.delete_cookie("session_id")
    return {"success": True}


# ==================== 任务管理 ====================

@app.post("/api/tasks")
async def create_task(
    title: str = Form(),
    description: str = Form(""),
    priority: str = Form("normal"),
    due_date: str = Form(""),
    session_id: Optional[str] = Cookie(None)
):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)
    user_id = user["id"] if user else None

    cursor.execute('''
        INSERT INTO tasks (title, description, priority, due_date, completed, user_id, created_at)
        VALUES (?, ?, ?, ?, 0, ?, ?)
    ''', (title, description, priority, due_date, user_id, datetime.now().isoformat()))

    task_id = cursor.lastrowid
    conn.commit()

    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    task = dict(cursor.fetchone())
    conn.close()

    task["completed"] = bool(task["completed"])
    return {"success": True, "task": task}


@app.get("/api/tasks")
async def get_tasks(session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)

    if user:
        cursor.execute("SELECT * FROM tasks WHERE user_id = ?", (user["id"],))
    else:
        cursor.execute("SELECT * FROM tasks")

    tasks = [dict(row) for row in cursor.fetchall()]
    conn.close()

    for task in tasks:
        task["completed"] = bool(task["completed"])

    return {"tasks": tasks}


@app.put("/api/tasks/{task_id}")
async def update_task(
    task_id: int,
    title: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    priority: Optional[str] = Form(None),
    completed: Optional[str] = Form(None),
    session_id: Optional[str] = Cookie(None)
):
    conn = get_db()
    cursor = conn.cursor()

    updates = []
    values = []

    if title is not None:
        updates.append("title = ?")
        values.append(title)
    if description is not None:
        updates.append("description = ?")
        values.append(description)
    if priority is not None:
        updates.append("priority = ?")
        values.append(priority)
    if completed is not None:
        updates.append("completed = ?")
        values.append(1 if completed == "true" else 0)

    if not updates:
        conn.close()
        return {"success": False, "message": "没有要更新的字段"}

    values.append(task_id)
    query = f"UPDATE tasks SET {', '.join(updates)} WHERE id = ?"

    cursor.execute(query, values)
    conn.commit()

    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    task = dict(cursor.fetchone()) if cursor.fetchone else None
    conn.close()

    if task:
        task["completed"] = bool(task["completed"])

    return {"success": True, "task": task}


@app.delete("/api/tasks/{task_id}")
async def delete_task(task_id: int, session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    cursor.execute("DELETE FROM comments WHERE task_id = ?", (task_id,))
    cursor.execute("DELETE FROM tags WHERE task_id = ?", (task_id,))

    conn.commit()
    conn.close()

    return {"success": True}


# ==================== 搜索功能 ====================

@app.get("/api/tasks/search")
async def search_tasks(q: str, session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)

    # SQL 注入漏洞 - 直接拼接字符串
    query = f"SELECT * FROM tasks WHERE title LIKE '%{q}%'"
    if user:
        query += f" AND user_id = {user['id']}"

    cursor.execute(query)
    tasks = [dict(row) for row in cursor.fetchall()]
    conn.close()

    for task in tasks:
        task["completed"] = bool(task["completed"])

    return {"results": tasks}


@app.get("/api/tasks/filter")
async def filter_tasks(
    priority: Optional[str] = None,
    completed: Optional[str] = None,
    session_id: Optional[str] = Cookie(None)
):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)

    conditions = []
    values = []

    if user:
        conditions.append("user_id = ?")
        values.append(user["id"])

    if priority:
        conditions.append("priority = ?")
        values.append(priority)

    if completed is not None:
        conditions.append("completed = ?")
        values.append(1 if completed.lower() == "true" else 0)

    query = "SELECT * FROM tasks"
    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    cursor.execute(query, values)
    tasks = [dict(row) for row in cursor.fetchall()]
    conn.close()

    for task in tasks:
        task["completed"] = bool(task["completed"])

    return {"results": tasks}


# ==================== 统计功能 ====================

@app.get("/api/stats")
async def get_stats(session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)

    if user:
        cursor.execute("SELECT COUNT(*) as total FROM tasks WHERE user_id = ?", (user["id"],))
    else:
        cursor.execute("SELECT COUNT(*) as total FROM tasks")

    total = cursor.fetchone()["total"]

    if user:
        cursor.execute("SELECT COUNT(*) as completed FROM tasks WHERE completed = 1 AND user_id = ?", (user["id"],))
    else:
        cursor.execute("SELECT COUNT(*) as completed FROM tasks WHERE completed = 1")

    completed = cursor.fetchone()["completed"]

    if user:
        cursor.execute("SELECT priority, COUNT(*) as count FROM tasks WHERE user_id = ? GROUP BY priority", (user["id"],))
    else:
        cursor.execute("SELECT priority, COUNT(*) as count FROM tasks GROUP BY priority")

    priority_counts = {row["priority"]: row["count"] for row in cursor.fetchall()}
    conn.close()

    # 当 total 为 0 时返回 0 避免除零错误
    completion_rate = (completed / total * 100) if total > 0 else 0

    return {
        "total": total,
        "completed": completed,
        "pending": total - completed,
        "completion_rate": completion_rate,
        "by_priority": priority_counts
    }


# ==================== 导出功能 ====================

@app.get("/api/export")
async def export_tasks(format: str = "json", session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)

    if user:
        cursor.execute("SELECT * FROM tasks WHERE user_id = ?", (user["id"],))
    else:
        cursor.execute("SELECT * FROM tasks")

    tasks = [dict(row) for row in cursor.fetchall()]
    conn.close()

    for task in tasks:
        task["completed"] = bool(task["completed"])

    if format == "json":
        return {"tasks": tasks}
    elif format == "csv":
        csv_data = "id,title,description,priority,completed,due_date\n"
        for task in tasks:
            csv_data += f"{task['id']},{task['title']},{task['description']},{task['priority']},{task['completed']},{task['due_date']}\n"
        return {"csv": csv_data}
    else:
        return {"error": "不支持的格式"}


# ==================== 批量操作 ====================

@app.post("/api/tasks/batch-delete")
async def batch_delete_tasks(task_ids: str = Form(), session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    # Bug: 没有验证输入，如果包含非数字会报错
    ids = [int(id.strip()) for id in task_ids.split(",")]

    placeholders = ",".join("?" * len(ids))
    cursor.execute(f"DELETE FROM tasks WHERE id IN ({placeholders})", ids)
    cursor.execute(f"DELETE FROM comments WHERE task_id IN ({placeholders})", ids)
    cursor.execute(f"DELETE FROM tags WHERE task_id IN ({placeholders})", ids)

    deleted_count = cursor.rowcount
    conn.commit()
    conn.close()

    return {"success": True, "deleted_count": deleted_count}


@app.post("/api/tasks/batch-complete")
async def batch_complete_tasks(task_ids: str = Form(), session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    # 验证输入格式
    if not task_ids or not task_ids.strip():
        raise HTTPException(status_code=400, detail="Task IDs cannot be empty")
    
    ids = []
    for id_str in task_ids.split(","):
        id_clean = id_str.strip()
        if not id_clean.isdigit():
            raise HTTPException(status_code=400, detail=f"Invalid task ID format: '{id_clean}'. Task IDs must be numeric.")
        ids.append(int(id_clean))

    placeholders = ",".join("?" * len(ids))
    cursor.execute(f"UPDATE tasks SET completed = 1 WHERE id IN ({placeholders})", ids)

    updated_count = cursor.rowcount
    conn.commit()
    conn.close()

    return {"success": True, "updated_count": updated_count}


# ==================== 分享功能 ====================

shared_tasks = {}

@app.post("/api/tasks/{task_id}/share")
async def share_task(task_id: int, session_id: Optional[str] = Cookie(None)):
    share_code = os.urandom(8).hex()
    shared_tasks[share_code] = task_id

    return {"success": True, "share_code": share_code}


@app.get("/api/shared/{share_code}")
async def get_shared_task(share_code: str):
    if share_code not in shared_tasks:
        return {"error": "分享链接无效"}

    task_id = shared_tasks[share_code]

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    task = cursor.fetchone()
    conn.close()

    if not task:
        return {"error": "任务不存在"}

    result = dict(task)
    result["completed"] = bool(result["completed"])
    return {"task": result}


# ==================== 评论功能 ====================

@app.post("/api/tasks/{task_id}/comments")
async def add_comment(
    task_id: int,
    content: str = Form(),
    session_id: Optional[str] = Cookie(None)
):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)
    username = user["username"] if user else "匿名"

    cursor.execute('''
        INSERT INTO comments (task_id, content, username, created_at)
        VALUES (?, ?, ?, ?)
    ''', (task_id, content, username, datetime.now().isoformat()))

    comment_id = cursor.lastrowid
    conn.commit()

    cursor.execute("SELECT * FROM comments WHERE id = ?", (comment_id,))
    comment = dict(cursor.fetchone())
    conn.close()

    return {"success": True, "comment": comment}


@app.get("/api/tasks/{task_id}/comments")
async def get_comments(task_id: int):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM comments WHERE task_id = ?", (task_id,))
    comments = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return {"comments": comments}


# ==================== 标签功能 ====================

@app.post("/api/tasks/{task_id}/tags")
async def add_tag(task_id: int, tag: str = Form(), session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM tasks WHERE id = ?", (task_id,))
    if not cursor.fetchone():
        conn.close()
        return {"success": False, "message": "任务不存在"}

    cursor.execute("SELECT id FROM tags WHERE task_id = ? AND tag = ?", (task_id, tag))
    if cursor.fetchone():
        conn.close()
        return {"success": False, "message": "标签已存在"}

    cursor.execute("INSERT INTO tags (task_id, tag) VALUES (?, ?)", (task_id, tag))
    conn.commit()

    cursor.execute("SELECT tag FROM tags WHERE task_id = ?", (task_id,))
    tags = [row["tag"] for row in cursor.fetchall()]
    conn.close()

    return {"success": True, "tags": tags}


@app.get("/api/tags")
async def get_all_tags(session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)

    if user:
        cursor.execute('''
            SELECT DISTINCT t.tag FROM tags t
            JOIN tasks tk ON t.task_id = tk.id
            WHERE tk.user_id = ?
        ''', (user["id"],))
    else:
        cursor.execute("SELECT DISTINCT tag FROM tags")

    tags = [row["tag"] for row in cursor.fetchall()]
    conn.close()

    return {"tags": tags}


# ==================== 提醒功能 ====================

@app.post("/api/tasks/{task_id}/reminder")
async def set_reminder(
    task_id: int,
    remind_at: str = Form(),
    session_id: Optional[str] = Cookie(None)
):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("UPDATE tasks SET due_date = ? WHERE id = ?", (remind_at, task_id))
    conn.commit()
    conn.close()

    return {"success": True, "reminder": remind_at}


# ==================== 模板功能 ====================

task_templates = [
    {"id": 1, "name": "日常任务", "title": "日常任务", "priority": "normal"},
    {"id": 2, "name": "紧急任务", "title": "紧急任务", "priority": "high"},
    {"id": 3, "name": "学习计划", "title": "完成学习计划", "priority": "normal"},
]

@app.get("/api/templates")
async def get_templates():
    return {"templates": task_templates}


@app.post("/api/tasks/from-template/{template_id}")
async def create_from_template(
    template_id: int,
    session_id: Optional[str] = Cookie(None)
):
    conn = get_db()
    cursor = conn.cursor()

    template = next((t for t in task_templates if t["id"] == template_id), None)
    if not template:
        conn.close()
        return {"success": False, "message": "模板不存在"}

    user = get_session_user(session_id)
    user_id = user["id"] if user else None

    cursor.execute('''
        INSERT INTO tasks (title, description, priority, completed, user_id, created_at)
        VALUES (?, '', ?, 0, ?, ?)
    ''', (template["title"], template["priority"], user_id, datetime.now().isoformat()))

    task_id = cursor.lastrowid
    conn.commit()

    cursor.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    task = dict(cursor.fetchone())
    conn.close()

    task["completed"] = bool(task["completed"])
    return {"success": True, "task": task}


# ==================== 用户设置 ====================

@app.get("/api/settings")
async def get_settings(session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)
    if not user:
        conn.close()
        return {"error": "未登录"}

    cursor.execute("SELECT * FROM settings WHERE user_id = ?", (user["id"],))
    row = cursor.fetchone()

    if row:
        settings = dict(row)
    else:
        settings = {
            "user_id": user["id"],
            "theme": "light",
            "notifications": 1,
            "language": "zh-CN"
        }

    conn.close()

    settings["notifications"] = bool(settings["notifications"])
    return {"settings": settings}


@app.post("/api/settings")
async def update_settings(
    theme: Optional[str] = Form(None),
    notifications: Optional[str] = Form(None),
    language: Optional[str] = Form(None),
    session_id: Optional[str] = Cookie(None)
):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)
    if not user:
        conn.close()
        return {"error": "未登录"}

    cursor.execute("SELECT id FROM settings WHERE user_id = ?", (user["id"],))
    exists = cursor.fetchone()

    if exists:
        updates = []
        values = []
        if theme:
            updates.append("theme = ?")
            values.append(theme)
        if notifications:
            updates.append("notifications = ?")
            values.append(1 if notifications.lower() == "true" else 0)
        if language:
            updates.append("language = ?")
            values.append(language)

        if updates:
            values.append(user["id"])
            query = f"UPDATE settings SET {', '.join(updates)} WHERE user_id = ?"
            cursor.execute(query, values)
    else:
        cursor.execute('''
            INSERT INTO settings (user_id, theme, notifications, language)
            VALUES (?, ?, ?, ?)
        ''', (
            user["id"],
            theme or "light",
            1 if (notifications and notifications.lower() == "true") else 0,
            language or "zh-CN"
        ))

    conn.commit()
    conn.close()

    return {"success": True}


# ==================== 数据备份 ====================

@app.get("/api/backup")
async def backup_data(session_id: Optional[str] = Cookie(None)):
    conn = get_db()
    cursor = conn.cursor()

    user = get_session_user(session_id)
    if not user:
        conn.close()
        return {"error": "未登录"}

    # Bug: 泄露密码哈希
    cursor.execute("SELECT * FROM users WHERE id = ?", (user["id"],))
    user_data = dict(cursor.fetchone())

    cursor.execute("SELECT * FROM tasks WHERE user_id = ?", (user["id"],))
    tasks = [dict(row) for row in cursor.fetchall()]

    cursor.execute("SELECT * FROM settings WHERE user_id = ?", (user["id"],))
    settings_row = cursor.fetchone()
    settings = dict(settings_row) if settings_row else {}

    conn.close()

    for task in tasks:
        task["completed"] = bool(task["completed"])

    if settings:
        settings["notifications"] = bool(settings["notifications"])

    # Bug: 返回密码哈希
    return {
        "backup": {
            "user": user_data,
            "tasks": tasks,
            "settings": settings,
            "backup_time": datetime.now().isoformat()
        }
    }


# ==================== 管理员功能 ====================

@app.post("/api/admin/login")
async def admin_login(password: str = Form()):
    if password == ADMIN_PASSWORD:
        return {"success": True, "message": "管理员登录成功"}
    return {"success": False, "message": "密码错误"}


@app.get("/api/admin/users")
async def admin_get_users(password: str):
    if password != ADMIN_PASSWORD:
        return {"error": "权限不足"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users")
    users = [dict(row) for row in cursor.fetchall()]
    conn.close()

    return {"users": users}


@app.get("/api/admin/tasks")
async def admin_get_tasks(password: str):
    if password != ADMIN_PASSWORD:
        return {"error": "权限不足"}

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM tasks")
    tasks = [dict(row) for row in cursor.fetchall()]
    conn.close()

    for task in tasks:
        task["completed"] = bool(task["completed"])

    return {"tasks": tasks}


@app.delete("/api/admin/users/{username}")
async def admin_delete_user(username: str, password: str):
    if password != ADMIN_PASSWORD:
        return {"error": "权限不足"}

    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM users WHERE username = ?", (username,))
    user = cursor.fetchone()

    if not user:
        conn.close()
        return {"success": False, "message": "用户不存在"}

    user_id = user["id"]
    cursor.execute("DELETE FROM tasks WHERE user_id = ?", (user_id,))
    cursor.execute("DELETE FROM comments WHERE username = ?", (username,))
    cursor.execute("DELETE FROM settings WHERE user_id = ?", (user_id,))
    cursor.execute("DELETE FROM users WHERE id = ?", (user_id,))

    conn.commit()
    conn.close()

    return {"success": True}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)