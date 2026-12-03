import asyncio
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import core.email as email


class CorreoDeActualizacionTest(unittest.TestCase):
    def test_las_fechas_llegan_al_cliente_con_nombre_y_formato_legibles(self):
        with mock.patch.object(email, "send_email", new=mock.AsyncMock()) as enviar:
            asyncio.run(email.send_project_updated(
                to="c@example.com", client_name="Cliente", project_name="Obra", project_code="SD4A-2026-001",
                changes={"start_date": datetime(2026, 12, 1, tzinfo=timezone.utc),
                         "estimated_date": datetime(2026, 12, 31, tzinfo=timezone.utc)},
                app_url="https://x.test", project_id="p1",
            ))
        html = enviar.await_args.args[2]
        self.assertIn("Fecha de inicio", html)
        self.assertIn("01/12/2026", html)
        self.assertIn("31/12/2026", html)
        self.assertNotIn("start_date", html)
        self.assertNotIn("00:00:00", html)


if __name__ == "__main__":
    unittest.main()
