"""Base para pruebas de integración contra un Postgres real.

Se salta si no existe PORTAL_TEST_DATABASE_URL, y se NIEGA a tocar cualquier base cuyo nombre
no termine en `_test` (recrea el esquema completo: nunca apuntarlo a la base de desarrollo).

Ejecutar solo las de integración (en su propio proceso, para que el motor use la base de prueba):

    PORTAL_TEST_DATABASE_URL=postgresql://sd4a_user:sd4a_password@127.0.0.1:5433/sd4a_avance_test \
    venv/Scripts/python.exe -m unittest tests.test_progress_integration -v
"""
import asyncio
import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DB_URL = os.environ.get("PORTAL_TEST_DATABASE_URL")
PASSWORD = "Prueba-12345"

if DB_URL:
    # Antes de importar la app: la configuración toma la base de esta variable.
    os.environ["DATABASE_URL"] = DB_URL
    os.environ.setdefault("API_SECRET_KEY", "clave-de-prueba-" + "x" * 40)
    os.environ["ENV"] = "production"  # sin eco de SQL
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


class PgCase(unittest.TestCase):
    client = None

    @classmethod
    def setUpClass(cls):
        if not DB_URL:
            raise unittest.SkipTest("PORTAL_TEST_DATABASE_URL no está definida")

        from sqlalchemy import text
        from db.session import Base, engine, SessionLocal
        db_name = engine.url.database or ""
        if not db_name.endswith("_test"):
            raise unittest.SkipTest(
                f"El motor apunta a '{db_name}', no a una base *_test: ejecuta esta prueba en su propio proceso"
            )
        import models.user, models.project, models.payment, models.project_file  # noqa: F401
        import models.activity_log, models.deliverable, models.engineer_profile, models.project_change  # noqa: F401
        try:
            import models.progress  # noqa: F401
        except ImportError:
            pass  # todavía no existe en las primeras tareas
        from models.user import User
        from models.project import Project
        from core.security import hash_password
        from fastapi.testclient import TestClient
        from main import app

        cls.engine, cls.SessionLocal, cls.text = engine, SessionLocal, text
        from unittest import mock
        import core.email
        silencio = mock.patch.object(core.email, "send_email", new=mock.AsyncMock())  # nunca enviar correo real
        silencio.start()
        cls.addClassCleanup(silencio.stop)
        cls._tokens = {}
        from core import rate_limit
        rate_limit._ip_attempts.clear()
        rate_limit._account_attempts.clear()

        async def prepare():
            async with engine.begin() as c:
                await c.execute(text("DROP SCHEMA public CASCADE"))
                await c.execute(text("CREATE SCHEMA public"))
                await c.run_sync(Base.metadata.create_all)
            async with SessionLocal() as s:
                for uid, email, role in (("adm", "admin@example.com", "ADMIN"),
                                         ("ing", "ing@example.com", "ENGINEER"),
                                         ("cli", "cliente@example.com", "CLIENT")):
                    s.add(User(id=uid, email=email, name=role.title(), password_hash=hash_password(PASSWORD), role=role))
                await s.flush()
                s.add(Project(id="p1", code="SD4A-2026-001", name="Proyecto de prueba", client_id="cli",
                              total_value=Decimal("1000000"), advance_percent=30, status="IN_PROGRESS"))
                await s.commit()
            await engine.dispose()

        asyncio.run(prepare())
        cls._client_cm = TestClient(app)
        cls.client = cls._client_cm.__enter__()  # ejecuta el lifespan (migración + siembra)

    @classmethod
    def tearDownClass(cls):
        if cls.client is not None:
            cls._client_cm.__exit__(None, None, None)
            asyncio.run(cls.engine.dispose())

    @classmethod
    def login(cls, email: str) -> dict:
        """Inicia sesión una sola vez por usuario y clase (cada login invalida el token anterior)."""
        if email not in cls._tokens:
            r = cls.client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
            assert r.status_code == 200, r.text
            cls._tokens[email] = r.json()["access_token"]
        return {"Authorization": "Bearer " + cls._tokens[email]}

    @classmethod
    def sql(cls, query: str, **params):
        """Ejecuta SQL de apoyo (lectura o escritura) y devuelve las filas, si las hay."""
        async def run():
            async with cls.engine.begin() as c:
                res = await c.execute(cls.text(query), params)
                return [tuple(r) for r in res.fetchall()] if res.returns_rows else []
        rows = asyncio.run(run())
        asyncio.run(cls.engine.dispose())
        return rows

    @classmethod
    def make_project(cls, project_id: str, code: str, status: str = "IN_PROGRESS", total: str = "1000000"):
        """Crea un proyecto del cliente `cli` usando el modelo (respeta los valores por defecto)."""
        from models.project import Project

        async def go(s):
            s.add(Project(id=project_id, code=code, name="Proyecto " + project_id, client_id="cli",
                          total_value=Decimal(total), advance_percent=30, status=status))
        cls.with_session(go)

    @classmethod
    def with_session(cls, fn):
        """Ejecuta `async fn(session)` en una sesión nueva, hace commit y devuelve su resultado."""
        async def run():
            async with cls.SessionLocal() as s:
                out = await fn(s)
                await s.commit()
                return out
        out = asyncio.run(run())
        asyncio.run(cls.engine.dispose())
        return out
