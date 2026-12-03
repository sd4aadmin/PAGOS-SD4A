import sys
import asyncio  # noqa

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

from core.config import settings
from api.v1.router import api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Migraciones inline (idempotentes)
    from db.session import engine
    from sqlalchemy import text
    async with engine.begin() as conn:
        await conn.execute(text(
            "ALTER TABLE project_files ADD COLUMN IF NOT EXISTS version_label VARCHAR(50)"
        ))
        await conn.execute(text(
            "ALTER TABLE project_files ADD COLUMN IF NOT EXISTS description VARCHAR(500)"
        ))
        # Permitir emails duplicados (varios ingenieros con el mismo correo)
        await conn.execute(text(
            "DROP INDEX IF EXISTS ix_users_email"
        ))
        await conn.execute(text(
            "ALTER TABLE users DROP CONSTRAINT IF EXISTS users_email_key"
        ))
        # Tabla de perfiles de ingenieros (sin cuenta de login)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS engineer_profiles (
                id VARCHAR PRIMARY KEY,
                name VARCHAR NOT NULL,
                email VARCHAR,
                created_at TIMESTAMP DEFAULT NOW()
            )
        """))
        # FK desde proyectos hacia perfiles (SET NULL al eliminar perfil)
        await conn.execute(text("""
            ALTER TABLE projects
            ADD COLUMN IF NOT EXISTS engineer_profile_id VARCHAR
            REFERENCES engineer_profiles(id) ON DELETE SET NULL
        """))
        # Ingeniero responsable del proyecto → usuario con rol ENGINEER
        await conn.execute(text("""
            ALTER TABLE projects
            ADD COLUMN IF NOT EXISTS assigned_engineer_id VARCHAR
            REFERENCES users(id) ON DELETE SET NULL
        """))
        # Datos de facturación electrónica del cliente
        await conn.execute(text(
            "ALTER TABLE payments ADD COLUMN IF NOT EXISTS billing_company VARCHAR(255)"
        ))
        await conn.execute(text(
            "ALTER TABLE payments ADD COLUMN IF NOT EXISTS billing_nit VARCHAR(50)"
        ))
        await conn.execute(text(
            "ALTER TABLE payments ADD COLUMN IF NOT EXISTS billing_email VARCHAR(255)"
        ))
        await conn.execute(text(
            "ALTER TABLE payments ADD COLUMN IF NOT EXISTS billing_phone VARCHAR(30)"
        ))
        # Estados: de 7 a 4 (Revisión → En curso, Saldo → Terminado, Pagado → Entregado). Idempotente.
        await conn.execute(text("UPDATE projects SET status = 'IN_PROGRESS' WHERE status::text = 'IN_REVIEW'"))
        await conn.execute(text("UPDATE projects SET status = 'FINISHED' WHERE status::text = 'PENDING_FINAL'"))
        await conn.execute(text("UPDATE projects SET status = 'DELIVERED' WHERE status::text = 'PAID'"))
        # Solicitudes de cambio de un proyecto (suman al valor si las paga el cliente)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS project_changes (
                id VARCHAR PRIMARY KEY,
                project_id VARCHAR NOT NULL REFERENCES projects(id),
                description VARCHAR(1000) NOT NULL,
                responsible VARCHAR(10) NOT NULL,
                amount NUMERIC(18,2) NOT NULL DEFAULT 0,
                created_by VARCHAR REFERENCES users(id) ON DELETE SET NULL,
                created_at TIMESTAMP DEFAULT NOW()
            )
        """))
        await conn.execute(text(
            "CREATE INDEX IF NOT EXISTS ix_project_changes_project_id ON project_changes(project_id)"
        ))
        # Avance ponderado: plantilla, checklist por proyecto, historial y capacidad por ingeniero
        await conn.execute(text("ALTER TABLE projects ADD COLUMN IF NOT EXISTS progress_checklist NUMERIC(5,2)"))
        await conn.execute(text("ALTER TABLE projects ADD COLUMN IF NOT EXISTS completion_notified_at TIMESTAMP"))
        await conn.execute(text("ALTER TABLE projects ADD COLUMN IF NOT EXISTS finished_at TIMESTAMP"))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS progress_template_items (
                id VARCHAR PRIMARY KEY,
                parent_id VARCHAR REFERENCES progress_template_items(id),
                name VARCHAR(120) NOT NULL,
                weight NUMERIC(5,2) NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                active BOOLEAN NOT NULL DEFAULT TRUE
            )
        """))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS project_progress_items (
                id VARCHAR PRIMARY KEY,
                project_id VARCHAR NOT NULL REFERENCES projects(id),
                template_item_id VARCHAR REFERENCES progress_template_items(id) ON DELETE SET NULL,
                parent_id VARCHAR REFERENCES project_progress_items(id),
                name VARCHAR(120) NOT NULL,
                weight NUMERIC(5,2) NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL DEFAULT 0,
                active BOOLEAN NOT NULL DEFAULT TRUE,
                responsible_id VARCHAR REFERENCES users(id) ON DELETE SET NULL,
                estimated_hours NUMERIC(6,1),
                target_date DATE,
                percent INTEGER NOT NULL DEFAULT 0,
                created_at TIMESTAMP DEFAULT NOW(),
                updated_at TIMESTAMP DEFAULT NOW()
            )
        """))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS project_progress_history (
                id VARCHAR PRIMARY KEY,
                project_id VARCHAR NOT NULL REFERENCES projects(id),
                item_id VARCHAR NOT NULL REFERENCES project_progress_items(id),
                user_id VARCHAR REFERENCES users(id) ON DELETE SET NULL,
                field VARCHAR(30) NOT NULL,
                old_value VARCHAR,
                new_value VARCHAR,
                created_at TIMESTAMP DEFAULT NOW()
            )
        """))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS engineer_capacity (
                user_id VARCHAR PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                weekly_hours NUMERIC(4,1) NOT NULL DEFAULT 40
            )
        """))
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS workload_overrides (
                user_id VARCHAR NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                project_id VARCHAR NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                day DATE NOT NULL,
                hours NUMERIC(4,1) NOT NULL,
                PRIMARY KEY (user_id, project_id, day)
            )
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_progress_items_project ON project_progress_items(project_id)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_progress_items_responsible ON project_progress_items(responsible_id)"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_progress_history_item ON project_progress_history(project_id, item_id)"))
    # Plantilla base (solo si la tabla está vacía)
    from db.session import SessionLocal
    from core.progress_service import ensure_template_seeded
    async with SessionLocal() as seed_session:
        await ensure_template_seeded(seed_session)
        await seed_session.commit()
    # Proyectos cuyo ingeniero era solo un perfil: se enlazan por correo a la cuenta de ingeniero
    from core.engineer_link import link_projects_to_engineers
    async with SessionLocal() as link_session:
        await link_projects_to_engineers(link_session)
        await link_session.commit()
    yield


app = FastAPI(
    title="SD4A Portal API",
    version="1.0.0",
    docs_url="/docs" if settings.ENV != "production" else None,
    redoc_url=None,
    lifespan=lifespan,
    debug=settings.ENV != "production",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response: Response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.ENV == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(api_router, prefix="/api/v1")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "sd4a-api"}
