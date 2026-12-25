#!/bin/bash
cd "$(dirname "$0")"
# Por defecto fuerza SQLite local en Alwaysdata.
# Si quieres usar Supabase/PostgreSQL, comenta la linea siguiente y define DATABASE_URL en el panel de Alwaysdata.
unset DATABASE_URL
python3 run.py
