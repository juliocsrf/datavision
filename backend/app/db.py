import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from .config import DATABASE_URL, ensure_dirs


class Base(DeclarativeBase):
    pass


ensure_dirs()
_is_sqlite = DATABASE_URL.startswith("sqlite")

if _is_sqlite:
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False, "timeout": 15},
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _rec):
        """WAL + busy_timeout: leitores não bloqueiam o escritor e as escritas
        concorrentes esperam em vez de estourar 'database is locked'. Reduz muito a
        latência de ack sob carga (o SQLite é só de dev; produção usa PostgreSQL)."""
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()
else:
    # PostgreSQL (produção): pool dimensionável + reciclagem de conexões.
    engine = create_engine(
        DATABASE_URL, pool_pre_ping=True,
        pool_size=int(os.getenv("DV_DB_POOL", "10")),
        max_overflow=int(os.getenv("DV_DB_MAX_OVERFLOW", "20")),
        pool_recycle=1800,
    )

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    from . import models  # noqa: F401 — registra as tabelas
    Base.metadata.create_all(engine)
    _garantir_colunas()


def _garantir_colunas() -> None:
    """Migração leve para o SQLite de dev: adiciona colunas novas (integração
    segura) sem recriar o banco. Tabelas novas já vêm do create_all acima."""
    from sqlalchemy import inspect, text
    insp = inspect(engine)
    novas = {
        "casos": {
            "device_check": "JSON",
        },
        "tenants": {
            "yuv_push_token": "VARCHAR(200)",
            "webhook_secret": "VARCHAR(200)",
            "result_callback_url": "TEXT",
            "result_callback_secret": "VARCHAR(200)",
            "result_callback_policy": "VARCHAR(24) DEFAULT 'confirmado'",
        },
    }
    with engine.begin() as conn:
        for tabela, cols in novas.items():
            if not insp.has_table(tabela):
                continue
            existentes = {c["name"] for c in insp.get_columns(tabela)}
            for nome, tipo in cols.items():
                if nome not in existentes:
                    conn.execute(text(f"ALTER TABLE {tabela} ADD COLUMN {nome} {tipo}"))
