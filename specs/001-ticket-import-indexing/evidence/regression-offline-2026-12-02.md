# Regresión offline: feature 001

- **Fecha de ejecución:** 2026-12-02
- **Inicio:** 2026-12-02 08:59:54 +01:00
- **Fin:** 2026-12-02 09:00:39 +01:00
- **Commit de referencia:** `23dc877`
- **Comando:** `docker compose --profile test run --rm test pytest -m "not provider" -q`
- **Resultado:** **PASS (suite offline)**
- **Código de salida:** `0`
- **JUnit (tests / failures / errors / skipped):** 839 / 0 / 0 / 0
- **Log bruto:** `reports/offline-regression-2026-12-02_085946.log` (no versionado)
- **JUnit bruto:** `reports/offline-regression-2026-12-02_085946-junit.xml` (no versionado)
- **Trazabilidad:** `reports/offline-regression-2026-12-02_085946-traceability.json` (no versionada)

## Interpretación

Esta ejecución comprueba los tests no marcados como `provider`, incluidos los unitarios, de integración y de aceptación existentes. Utiliza PostgreSQL/pgvector del entorno Compose para las pruebas que lo requieren y no solicita llamadas reales al proveedor OpenAI. La calidad semántica con embeddings reales se documenta por separado en `provider-baseline-2026-12-01.md`.

Este registro no certifica que las tareas pendientes de G y H están implementadas, ni que se haya completado la evaluación acadámica RA-05.

## Incidencias / observaciones

Completar manualmente si hubo fallos, skips inesperados o advertencias relevantes. No copiar aquÃ­ claves ni datos personales de logs.
