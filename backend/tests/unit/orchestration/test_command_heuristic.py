"""Heurística de comandos y código (R-09, FR-025): qué detecta y qué documenta que no detecta."""

import pytest

from incident_assistant.orchestration.commands import command_like_fragments

pytestmark = pytest.mark.req("002:FR-025", "002:R-09", "SC-006", "MVP-11")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ejecute `ipconfig /flushdns` ahora", ["ipconfig /flushdns"]),
        ("Pruebe:\n```bash\nsudo reboot\n```", ["sudo reboot"]),
        ("$ systemctl restart vpn", ["systemctl restart vpn"]),
        ("PS> Get-Service -Name Spooler", ["Get-Service -Name Spooler"]),
        ("Use Restart-Service -Name Spooler luego", ["Restart-Service -Name Spooler"]),
        ("Lance docker ps -a para ver", ["docker ps -a"]),
        ("Añada la opción --force al final", ["--force"]),
    ],
)
def test_command_like_text_is_detected(text: str, expected: list[str]) -> None:
    assert command_like_fragments(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Reinicie el servicio de VPN desde el panel de control.",
        "Compruebe que el cable de red está conectado (wi-fi o Ethernet).",
        "El usuario indica que y/o el equipo no arranca.",
    ],
)
def test_ordinary_prose_is_not_flagged(text: str) -> None:
    assert command_like_fragments(text) == []


def test_repeated_fragments_are_reported_once() -> None:
    assert command_like_fragments("`ls -l` y de nuevo `ls -l`") == ["ls -l"]


@pytest.mark.parametrize(
    "text",
    [
        "Reiniciar docker y comprobar los logs",
        "Revisar el net use mapeado",
        "Comprobar ssh o apt en el servidor",
    ],
)
def test_a_command_name_in_prose_does_not_swallow_the_following_words(text: str) -> None:
    assert command_like_fragments(text) == []


def test_the_documented_limitation_a_command_written_in_prose_is_not_detected() -> None:
    # La heurística no garantiza cobertura universal (R-09): no se afirma lo contrario.
    assert command_like_fragments("Abra el símbolo del sistema y escriba format c dos puntos") == []
