# Proyecto Gymkana Hub

Gymkana interactiva con backend en Python (FastAPI + SQLAlchemy) y frontend web (HTML/CSS/JS).
Los torneos, grupos, pruebas y puntuaciones se guardan en PostgreSQL (Supabase) o en SQLite local.

## Estructura
- `backend/`: app FastAPI (`main.py`), modelos (`models.py`) y conexión a base de datos (`database.py`).
- `frontend/`: `index.html`, `app.js` y `styles.css` (servidos en `/static`).
- `run.py`: arranque del servidor (modo local y Alwaysdata).
- `start.sh`: script de arranque para Alwaysdata.
- `download_gymkana_data.py`: copia los datos de Supabase a un SQLite local.

## Ejecutar en local
```bash
pip install -r requirements.txt
python run.py
```
Abrir http://127.0.0.1:8000

### Variables de entorno
- `DATABASE_URL`: URL de PostgreSQL. Si no está definida, se usa SQLite local `gymkana.db`.
- `ADMIN_PIN`: PIN de administrador (por defecto `2412`). **Cámbialo en producción.**
- `COLAB_PIN`: PIN de colaborador (por defecto `3333`). **Cámbialo en producción.**
- `PARTICIPANT_PIN`: PIN de participante (solo lectura, por defecto `4444`). **Cámbialo en producción.**
- `HOST` / `PORT`: host y puerto en local (por defecto `127.0.0.1:8000`).

## Despliegue en Alwaysdata
1. Crea una aplicación Python en Alwaysdata y sube este repositorio (o conéctalo por Git).
2. Instala las dependencias con `requirements.txt`.
3. Configura las variables de entorno en el panel de Alwaysdata:
   - `ADMIN_PIN` y `COLAB_PIN` con valores propios.
   - `DATABASE_URL` si quieres usar Supabase/PostgreSQL. Si no la defines, se usará SQLite local.
4. Como archivo de arranque usa `start.sh` (o `run.py`).

> `start.sh` por defecto fuerza SQLite (`unset DATABASE_URL`). Si quieres usar Supabase en Alwaysdata, comenta esa línea y define `DATABASE_URL` en el panel.

## Seguridad
- El login se valida en el backend (`POST /auth/login`) y devuelve un token que el frontend envía en la cabecera `X-Auth-Token`.
- Las rutas de administración (crear/borrar torneos, subir CSV/mapas, `/reset-all/`) requieren rol ADMIN; el resto requiere un token válido.
- El CORS abierto se ha eliminado: frontend y backend se sirven desde el mismo origen.
- No hay túneles ni exposición pública desde el código: el acceso público se hace mediante el hosting (Alwaysdata).
- `download_gymkana_data.py` lee la credencial de `SUPABASE_URL`/`DATABASE_URL`, nunca en el código.

## Copia de datos Supabase → SQLite
```bash
export SUPABASE_URL="postgresql://..."
python download_gymkana_data.py
```

## Roles y permisos
- **ADMIN**: control total (torneos, subida de CSV/mapas, puntuaciones, `/reset-all/`) y el botón para mostrar/ocultar la clasificación.
- **COLAB**: puede puntuar y consultar datos, pero no administrar.
- **PARTICIPANT**: solo lectura. Ve el mapa con las pruebas, las puntuaciones de su equipo (página por equipo) y la lista de equipos. No ve los QR de árbitros ni los paneles de puntuaciones, y no puede escribir nada.
- **Clasificación**: por defecto está **oculta**. El admin la muestra/oculta con el botón de la vista de administración. Con la clasificación oculta, el participante solo ve la lista de equipos (sin puntos); con ella visible, ve el ranking con puntuaciones.
