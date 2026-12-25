import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
import sys

# Añadir ruta para que Python encuentre 'backend'
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from backend import models

POSTGRES_URL = os.getenv("SUPABASE_URL") or os.getenv("DATABASE_URL")
if not POSTGRES_URL:
    print("ERROR: define la variable de entorno SUPABASE_URL (o DATABASE_URL) con la URL de Supabase.")
    sys.exit(1)
SQLITE_DB_PATH = "gymkana.db"

# 1. Conectar a PostgreSQL (Supabase)
print("Conectando a PostgreSQL (Supabase)...")
pg_engine = create_engine(POSTGRES_URL)
PgSession = sessionmaker(bind=pg_engine)
pg_session = PgSession()

# 2. Conectar a SQLite local
print(f"Conectando a SQLite local ({SQLITE_DB_PATH})...")
if os.path.exists(SQLITE_DB_PATH):
    print("El archivo local gymkana.db ya existe. Se reemplazará con los datos de Supabase.")
    try:
        os.remove(SQLITE_DB_PATH)
    except Exception as e:
        print(f"No se pudo eliminar el archivo existente: {e}")

sqlite_engine = create_engine(f"sqlite:///{SQLITE_DB_PATH}")
models.Base.metadata.create_all(bind=sqlite_engine)
SqliteSession = sessionmaker(bind=sqlite_engine)
sqlite_session = SqliteSession()

try:
    # 3. Leer datos de Postgres e insertar en SQLite
    # El orden es importante por las claves foráneas
    print("Descargando torneos...")
    tournaments = pg_session.query(models.Tournament).all()
    for t in tournaments:
        new_t = models.Tournament(
            id=t.id,
            name=t.name,
            num_groups=t.num_groups,
            num_challenges=t.num_challenges,
            map_url=t.map_url
        )
        sqlite_session.add(new_t)
    sqlite_session.commit()
    print(f"-> {len(tournaments)} torneos descargados.")

    print("Descargando grupos...")
    groups = pg_session.query(models.Group).all()
    for g in groups:
        new_g = models.Group(
            id=g.id,
            name=g.name,
            is_active=g.is_active,
            total_score=g.total_score,
            tournament_id=g.tournament_id
        )
        sqlite_session.add(new_g)
    sqlite_session.commit()
    print(f"-> {len(groups)} grupos descargados.")

    print("Descargando pruebas (challenges)...")
    challenges = pg_session.query(models.Challenge).all()
    for c in challenges:
        new_c = models.Challenge(
            id=c.id,
            number=c.number,
            x_pos=c.x_pos,
            y_pos=c.y_pos,
            tournament_id=c.tournament_id
        )
        sqlite_session.add(new_c)
    sqlite_session.commit()
    print(f"-> {len(challenges)} pruebas descargadas.")

    print("Descargando puntuaciones (scores)...")
    scores = pg_session.query(models.Score).all()
    for s in scores:
        new_s = models.Score(
            id=s.id,
            group_id=s.group_id,
            challenge_id=s.challenge_id,
            points=s.points
        )
        sqlite_session.add(new_s)
    sqlite_session.commit()
    print(f"-> {len(scores)} puntuaciones descargadas.")

    print("\n¡DESCARGA COMPLETADA CON ÉXITO!")
    print(f"Se ha creado el archivo {SQLITE_DB_PATH} con todos los datos de Supabase.")

except Exception as e:
    sqlite_session.rollback()
    print(f"\nERROR DURANTE LA COPIA: {e}")
finally:
    pg_session.close()
    sqlite_session.close()
