from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Form, Header
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
import os
import secrets
import socket
import base64

from backend import models, database
from backend.database import engine, get_db

models.Base.metadata.create_all(bind=engine)

app = FastAPI()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
MAPS_DIR = os.path.join(UPLOAD_DIR, "maps")
os.makedirs(MAPS_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "frontend")), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")

ADMIN_PIN = os.getenv("ADMIN_PIN", "2412")
COLAB_PIN = os.getenv("COLAB_PIN", "3333")

# token -> sesion: {"role": ...} y, si es un equipo, group_id/tournament_id
SESSIONS = {}


@app.post("/auth/login")
def login(pin: str = Form(...), db: Session = Depends(get_db)):
    if pin == ADMIN_PIN:
        session = {"role": "ADMIN"}
    elif pin == COLAB_PIN:
        session = {"role": "COLAB"}
    else:
        team_key = db.query(models.TeamKey).filter(models.TeamKey.key == pin).first()
        if not team_key:
            raise HTTPException(status_code=401, detail="PIN incorrecto")
        session = {"role": "TEAM", "group_id": team_key.group_id, "tournament_id": team_key.tournament_id}
    token = secrets.token_hex(16)
    SESSIONS[token] = session
    return {"role": session["role"], "token": token, "group_id": session.get("group_id"), "tournament_id": session.get("tournament_id")}


def get_session(x_auth_token: str = Header(default="")) -> dict:
    session = SESSIONS.get(x_auth_token)
    if not session:
        raise HTTPException(status_code=401, detail="No autenticado")
    return session


def get_role(x_auth_token: str = Header(default="")) -> str:
    return get_session(x_auth_token)["role"]


def require_admin(role: str = Depends(get_role)) -> str:
    if role != "ADMIN":
        raise HTTPException(status_code=403, detail="Se requiere rol ADMIN")
    return role


def require_scorer(role: str = Depends(get_role)) -> str:
    if role not in ("ADMIN", "COLAB"):
        raise HTTPException(status_code=403, detail="No tienes permiso para puntuar")
    return role


def check_team_tournament(session: dict, tid: int) -> None:
    if session["role"] == "TEAM" and session["tournament_id"] != tid:
        raise HTTPException(status_code=403, detail="Acceso no permitido")


# --- VISIBILIDAD DE LA CLASIFICACIÓN ---
def ranking_key(tid: int) -> str:
    return f"ranking_visible_{tid}"


def is_ranking_visible(db: Session, tid: int) -> bool:
    row = db.query(models.Setting).filter(models.Setting.key == ranking_key(tid)).first()
    return row is not None and row.value == "1"


def set_ranking_visible(db: Session, tid: int, visible: bool) -> None:
    key = ranking_key(tid)
    row = db.query(models.Setting).filter(models.Setting.key == key).first()
    if row:
        row.value = "1" if visible else "0"
    else:
        db.add(models.Setting(key=key, value="1" if visible else "0"))
    db.commit()


# --- CLAVES ALEATORIAS DE EQUIPOS ---
def generate_unique_key(db: Session) -> str:
    existing = {r.key for r in db.query(models.TeamKey).all()}
    while True:
        key = "".join(secrets.choice("0123456789") for _ in range(4))
        if key not in existing:
            return key


def ensure_team_keys(db: Session, tid: int) -> list:
    groups = db.query(models.Group).filter(models.Group.tournament_id == tid).all()
    result = []
    for g in groups:
        tk = db.query(models.TeamKey).filter(models.TeamKey.group_id == g.id).first()
        if not tk:
            tk = models.TeamKey(key=generate_unique_key(db), group_id=g.id, tournament_id=tid)
            db.add(tk)
            db.flush()
        result.append({"group_id": g.id, "name": g.name, "key": tk.key})
    db.commit()
    return result


@app.get("/")
def root():
    return RedirectResponse(url="/static/index.html")


def get_local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = '127.0.0.1'
    finally:
        s.close()
    return ip


@app.get("/network-info/")
def network_info(role: str = Depends(require_admin)):
    return {"local_ip": get_local_ip(), "port": 8000}


@app.post("/tournaments/")
def create_tournament(name: str = Form(...), num_groups: int = Form(...), num_challenges: int = Form(...), db: Session = Depends(get_db), role: str = Depends(require_admin)):
    try:
        existing = db.query(models.Tournament).filter(models.Tournament.name == name).first()
        if existing: raise HTTPException(status_code=400, detail=f"Nombre ya en uso.")
        tourney = models.Tournament(name=name, num_groups=int(num_groups), num_challenges=int(num_challenges))
        db.add(tourney)
        db.commit()
        db.refresh(tourney)
        for i in range(1, tourney.num_challenges + 1):
            db.add(models.Challenge(number=i, tournament_id=tourney.id))
        db.commit()
        db.refresh(tourney)
        return tourney
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/tournaments/")
def list_tournaments(db: Session = Depends(get_db), session: dict = Depends(get_session)):
    if session["role"] == "TEAM":
        raise HTTPException(status_code=403, detail="Acceso no permitido")
    return db.query(models.Tournament).all()


@app.get("/tournaments/{tid}")
def get_tournament(tid: int, db: Session = Depends(get_db), session: dict = Depends(get_session)):
    check_team_tournament(session, tid)
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    return tourney


@app.delete("/tournaments/{tid}")
def delete_tournament(tid: int, db: Session = Depends(get_db), role: str = Depends(require_admin)):
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404, detail="Torneo no encontrado")
    try:
        challenge_ids = [c.id for c in db.query(models.Challenge).filter(models.Challenge.tournament_id == tid).all()]
        group_ids = [g.id for g in db.query(models.Group).filter(models.Group.tournament_id == tid).all()]

        if group_ids:
            db.query(models.Score).filter(models.Score.group_id.in_(group_ids)).delete(synchronize_session=False)
        if challenge_ids:
            db.query(models.Score).filter(models.Score.challenge_id.in_(challenge_ids)).delete(synchronize_session=False)

        db.query(models.Challenge).filter(models.Challenge.tournament_id == tid).delete(synchronize_session=False)
        db.query(models.Group).filter(models.Group.tournament_id == tid).delete(synchronize_session=False)
        db.query(models.Tournament).filter(models.Tournament.id == tid).delete(synchronize_session=False)

        db.commit()
        return {"status": "OK", "message": "Torneo eliminado correctamente"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


# --- VISIBILIDAD DE LA CLASIFICACIÓN (endpoints) ---
@app.get("/tournaments/{tid}/ranking-visibility/")
def get_ranking_visibility(tid: int, db: Session = Depends(get_db), session: dict = Depends(get_session)):
    check_team_tournament(session, tid)
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    return {"visible": is_ranking_visible(db, tid)}


@app.post("/tournaments/{tid}/ranking-visibility/")
def set_ranking_visibility(tid: int, visible: bool = Form(...), db: Session = Depends(get_db), role: str = Depends(require_admin)):
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    set_ranking_visible(db, tid, visible)
    return {"visible": visible}


# --- CLAVES DE EQUIPOS (solo admin) ---
@app.get("/tournaments/{tid}/team-keys/")
def get_team_keys(tid: int, db: Session = Depends(get_db), role: str = Depends(require_admin)):
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    return ensure_team_keys(db, tid)


@app.post("/tournaments/{tid}/team-keys/regenerate/")
def regenerate_team_keys(tid: int, db: Session = Depends(get_db), role: str = Depends(require_admin)):
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    groups = db.query(models.Group).filter(models.Group.tournament_id == tid).all()
    group_ids = [g.id for g in groups]
    if group_ids:
        db.query(models.TeamKey).filter(models.TeamKey.group_id.in_(group_ids)).delete(synchronize_session=False)
        db.commit()
    return ensure_team_keys(db, tid)


# --- PUNTUACIONES DE UN EQUIPO (lectura) ---
@app.get("/tournaments/{tid}/groups/{gid}/scores/")
def get_group_scores(tid: int, gid: int, db: Session = Depends(get_db), session: dict = Depends(get_session)):
    check_team_tournament(session, tid)
    if session["role"] == "TEAM" and session["group_id"] != gid:
        raise HTTPException(status_code=403, detail="Solo puedes ver las puntuaciones de tu equipo")
    group = db.query(models.Group).filter(models.Group.id == gid, models.Group.tournament_id == tid).first()
    if not group: raise HTTPException(status_code=404)
    scores = db.query(models.Score).filter(models.Score.group_id == gid).all()
    return [{"challenge_id": s.challenge_id, "points": s.points} for s in scores]


# --- CARGAR GRUPOS ---
@app.get("/tournaments/{tid}/groups/")
def get_groups(tid: int, challenge_num: int = None, active_only: bool = True, db: Session = Depends(get_db), session: dict = Depends(get_session)):
    check_team_tournament(session, tid)
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    groups = db.query(models.Group).filter(models.Group.tournament_id == tid)
    if active_only: groups = groups.filter(models.Group.is_active == True)
    results = groups.all()
    if session["role"] == "TEAM" and not is_ranking_visible(db, tid):
        # Clasificación oculta: el equipo solo ve la lista de nombres, sin puntuaciones
        return [{"id": g.id, "name": g.name} for g in sorted(results, key=lambda x: x.name)]
    cid = None
    if challenge_num:
        ch = db.query(models.Challenge).filter(models.Challenge.tournament_id == tid, models.Challenge.number == challenge_num).first()
        if ch: cid = ch.id
    for g in results:
        total = db.query(func.sum(models.Score.points)).filter(models.Score.group_id == g.id).scalar() or 0
        g.total_score = total
        g.current_points = 0
        if cid:
            s = db.query(models.Score).filter(models.Score.group_id == g.id, models.Score.challenge_id == cid).first()
            if s: g.current_points = s.points
    results.sort(key=lambda x: x.total_score, reverse=True)
    return results


# --- ACTUALIZAR URL DEL MAPA ---
@app.post("/tournaments/{tid}/map-url/")
def update_map_url(tid: int, url: str = Form(...), db: Session = Depends(get_db), role: str = Depends(require_admin)):
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    tourney.map_url = url
    db.commit()
    return {"status": "OK", "url": url}


@app.get("/tournaments/{tid}/audit/")
def get_audit(tid: int, db: Session = Depends(get_db), role: str = Depends(require_admin)):
    scores = db.query(models.Score).join(models.Challenge).filter(models.Challenge.tournament_id == tid).all()
    return [{"group_id": s.group_id, "challenge_num": db.query(models.Challenge).filter(models.Challenge.id == s.challenge_id).first().number, "points": s.points} for s in scores]


@app.post("/tournaments/{tid}/upload-csv/")
async def upload_csv(tid: int, file: UploadFile = File(...), db: Session = Depends(get_db), role: str = Depends(require_admin)):
    try:
        tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
        if not tourney: raise HTTPException(status_code=404)
        contents = await file.read()
        raw_text = ""
        for encoding in ["utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-8", "latin-1", "cp1252"]:
            try:
                raw_text = contents.decode(encoding)
                if raw_text: break
            except: continue
        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
        names = []
        for l in lines[1:]:
            parts = l.split(',') if ',' in l else (l.split(';') if ';' in l else l.split('\t'))
            name = parts[0].strip().replace('"', '').replace("'", "")
            if name: names.append(name)
        db.query(models.Group).filter(models.Group.tournament_id == tid).delete()
        for idx, n in enumerate(names):
            db.add(models.Group(name=n, is_active=(idx < tourney.num_groups), tournament_id=tid))
        db.commit()
        return {"status": "OK", "count": len(names)}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/tournaments/{tid}/upload-map/")
async def upload_map(tid: int, file: UploadFile = File(...), db: Session = Depends(get_db), role: str = Depends(require_admin)):
    tourney = db.query(models.Tournament).filter(models.Tournament.id == tid).first()
    if not tourney: raise HTTPException(status_code=404)
    contents = await file.read()
    b64 = base64.b64encode(contents).decode("utf-8")
    ext = "png"
    if file.filename and "." in file.filename:
        ext = file.filename.split(".")[-1]
    data_uri = f"data:image/{ext};base64,{b64}"
    tourney.map_url = data_uri
    db.commit()
    return {"filename": data_uri}


@app.post("/tournaments/{tid}/challenges/{num}/location/")
def update_location(tid: int, num: int, x: float = Form(...), y: float = Form(...), db: Session = Depends(get_db), role: str = Depends(require_admin)):
    ch = db.query(models.Challenge).filter(models.Challenge.tournament_id == tid, models.Challenge.number == num).first()
    if not ch: raise HTTPException(status_code=404)
    ch.x_pos, ch.y_pos = x, y
    db.commit()
    return {"status": "OK"}


@app.get("/tournaments/{tid}/challenges/")
def get_challenges(tid: int, db: Session = Depends(get_db), session: dict = Depends(get_session)):
    check_team_tournament(session, tid)
    return db.query(models.Challenge).filter(models.Challenge.tournament_id == tid).all()


@app.post("/score/")
def add_score(group_id: int = Form(...), challenge_id: int = Form(...), points: int = Form(...), db: Session = Depends(get_db), role: str = Depends(require_scorer)):
    score = db.query(models.Score).filter(models.Score.group_id == group_id, models.Score.challenge_id == challenge_id).first()
    if points == 0:
        if score:
            db.delete(score)
            db.commit()
        return {"status": "DELETED"}

    if score: score.points = points
    else: db.add(models.Score(group_id=group_id, challenge_id=challenge_id, points=points))
    db.commit()
    return {"status": "OK"}


@app.post("/reset-all/")
def reset_all(db: Session = Depends(get_db), role: str = Depends(require_admin)):
    models.Base.metadata.drop_all(bind=engine)
    models.Base.metadata.create_all(bind=engine)
    return {"message": "Reset"}
