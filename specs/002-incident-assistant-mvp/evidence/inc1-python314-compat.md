# Evidencia T001 — Compatibilidad de Streamlit con Python 3.14

**Fecha**: 2026-12-02 · **Grupo**: I1-A · **Referencias**: research R-22, riesgo R7, Principio X

**Resultado: COMPATIBLE.** No hay bloqueo; la versión de Python no se ha modificado
(`requires-python = ">=3.14,<3.15"` en backend y frontend).

## Comprobaciones (imagen `python:3.14-slim-trixie`, uv 0.12.5)

| Comprobación | Resultado |
|---|---|
| `uv lock` de `frontend/` (Python `>=3.14,<3.15`) | Resuelto: 48 paquetes |
| `uv sync --frozen` en la imagen (incluye grupo `dev`) | Correcto; todas las ruedas instaladas sin compilar |
| `python --version` en la imagen | `Python 3.14.10` |
| `import streamlit, httpx` | Correcto (`streamlit 1.68.0`, `httpx 0.29.0`) |
| `from streamlit.testing.v1 import AppTest` | Correcto |
| `streamlit run` (aplicación mínima, `--server.headless true`) | Arranca; `GET /_stcore/health` → `200 ok` |
| `streamlit run` de la aplicación real del frontend en Compose (servicio `ui`) | Arranca y responde en `/_stcore/health` → `ok` |
| `uv lock` de `backend/` con `httpx` en el grupo `dev` | Resuelto: 47 paquetes; imagen `test` construida y suite offline en verde |

La comprobación de arranque se hizo primero con una imagen y una aplicación desechables (eliminadas
después) y se repitió con los servicios reales de Compose en un proyecto aislado
(`-p ia-i1a-check`, puertos y volumen propios, eliminado con `down -v`).

## Versiones resueltas

### Frontend (`frontend/uv.lock`, proyecto `incident-ui` 0.2.0)

Dependencias directas:

| Paquete | Versión | Grupo |
|---|---|---|
| `streamlit` | 1.68.0 | runtime |
| `httpx` | 0.29.0 | runtime |
| `pytest` | 9.2.0 | dev |
| `ruff` | 0.17.6 | dev |
| `mypy` | 2.4.1 | dev |

Principales transitivas de `streamlit`: `numpy 2.5.5`, `pandas 3.1.2`, `pyarrow 26.0.1`,
`pillow 13.0.0`, `protobuf 7.36.2`, `pydeck 0.9.3`, `altair 6.3.0`, `starlette 1.10.0`,
`uvicorn 0.55.0`, `websockets 17.4`, `watchdog 7.1.1`, `requests 2.34.2`, `httpcore 1.0.9`,
`certifi 2026.11.20`.

### Backend (`backend/uv.lock`, proyecto `incident-assistant` 0.2.0)

Sin dependencias de ejecución nuevas. Solo grupo `dev` (`httpx` explícito, para `TestClient`):
`httpx 0.29.0`, con sus transitivas `httpcore 1.0.9` y `certifi 2026.11.20`. El resto del lock no
cambia (la versión del proyecto pasa de 0.1.0 a 0.2.0). `openai 3.61.0` usa `httpx2`, por lo que
`httpx` no era transitiva en este lock.
