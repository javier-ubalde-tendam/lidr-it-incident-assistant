r"""Medición del coste de un login con scrypt (T007, riesgo R12). Se ejecuta en el contenedor de test:

    Get-Content .\specs\002-incident-assistant-mvp\evidence\inc1-b\scrypt-cost-measure.py |
        docker compose --profile test run --rm -T test python -

Crea una base de datos temporal (sin tocar la de desarrollo), da de alta un usuario ficticio en un
proceso aparte (para que el pico de memoria base no incluya ningún scrypt) y mide en el proceso
principal la latencia y el pico de memoria (VmHWM) de logins correctos, incorrectos y de usuario
inexistente. No imprime credenciales, hashes ni URLs de conexión.
"""

import os
import platform
import statistics
import subprocess
import sys
import time
import uuid
from collections.abc import Callable

from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from incident_assistant.auth.service import InvalidCredentials, NotAuthenticated
from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings
from incident_assistant.db.migrations import alembic_config

USERNAME = "medicion.scrypt"
PASSWORD = "clave-ficticia-de-medicion-01"
WRONG_PASSWORD = "otra-clave-ficticia"
LOGINS = 12
FAILED_LOGINS = 3
CREATE_USER = (
    "import os\n"
    "from incident_assistant.config import Settings\n"
    "from incident_assistant.bootstrap import build_dependencies\n"
    "deps = build_dependencies(Settings(database_url=os.environ['MEASURE_URL'], "
    "embedding_provider='none'))\n"
    f"deps.user_admin.create_user('{USERNAME}', 'Medicion', '{PASSWORD}')\n"
    "deps.close()\n"
)


def status_kib(key: str) -> int:
    with open("/proc/self/status") as status:
        return next(int(line.split()[1]) for line in status if line.startswith(key))


def timed_ms(action: Callable[[], object]) -> float:
    started = time.perf_counter()
    try:
        action()
    except InvalidCredentials, NotAuthenticated:
        pass
    return (time.perf_counter() - started) * 1000


settings = Settings()  # type: ignore[call-arg]
admin = create_engine(
    settings.test_database_admin_url.get_secret_value(), isolation_level="AUTOCOMMIT"
)
database = f"ia_measure_{uuid.uuid4().hex}"
with admin.connect() as connection:
    connection.execute(text(f'CREATE DATABASE "{database}"'))
url = (
    make_url(settings.database_url.get_secret_value())
    .set(database=database)
    .render_as_string(hide_password=False)
)
try:
    command.upgrade(alembic_config(url), "head")
    subprocess.run(
        [sys.executable, "-c", CREATE_USER], check=True, env={**os.environ, "MEASURE_URL": url}
    )
    deps = build_dependencies(Settings(database_url=url, embedding_provider="none"))  # type: ignore[call-arg]
    timed_ms(lambda: deps.auth_service.authenticate("calentamiento"))  # abre la conexión
    baseline_peak, baseline_rss = status_kib("VmHWM:"), status_kib("VmRSS:")
    logins = [
        timed_ms(lambda: deps.auth_service.login(USERNAME, PASSWORD)) for _ in range(LOGINS)
    ]
    peak_after = status_kib("VmHWM:")
    wrong = [
        timed_ms(lambda: deps.auth_service.login(USERNAME, WRONG_PASSWORD))
        for _ in range(FAILED_LOGINS)
    ]
    unknown = [
        timed_ms(lambda: deps.auth_service.login("usuario.inexistente", WRONG_PASSWORD))
        for _ in range(FAILED_LOGINS)
    ]
    print("python", sys.version.split()[0], platform.platform(), "cpus", os.cpu_count())
    print(f"params N={settings.auth_scrypt_n} r={settings.auth_scrypt_r} p={settings.auth_scrypt_p}")
    print(f"baseline_rss_mib {baseline_rss / 1024:.1f} baseline_peak_mib {baseline_peak / 1024:.1f}")
    print(
        f"peak_after_{LOGINS}_logins_mib {peak_after / 1024:.1f} "
        f"delta_peak_mib {(peak_after - baseline_peak) / 1024:.1f}"
    )
    print(
        f"login_ms min {min(logins):.0f} median {statistics.median(logins):.0f} "
        f"max {max(logins):.0f} mean {statistics.mean(logins):.0f}"
    )
    print(
        f"wrong_password_ms median {statistics.median(wrong):.0f} ; "
        f"unknown_user_ms median {statistics.median(unknown):.0f}"
    )
    deps.close()
finally:
    with admin.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
