"""Comprueba T023 sobre la COPIA de la BD de desarrollo (solo lectura, sin imprimir datos).

Para cada resolución importada recupera su versión exacta con `ResolutionService` y cuenta cuántas
conservan su procedencia sintética (`imported` + `not_validated_by_technician` +
`source_validation_status = synthetic_unreviewed`) y los campos futuros en su valor por defecto.
"""

import json
import os

from sqlalchemy import text
from sqlalchemy.engine import make_url

from incident_assistant.bootstrap import build_dependencies
from incident_assistant.config import Settings


def main() -> int:
    url = make_url(os.environ["DATABASE_URL"]).set(database=os.environ["COPY_DATABASE"])
    settings = Settings(
        database_url=url.render_as_string(hide_password=False),  # type: ignore[arg-type]
        embedding_provider="none",
        llm_provider="none",
    )
    deps = build_dependencies(settings)
    stats = {"resolutions": 0, "exact_found": 0, "synthetic_traceable": 0, "defaults_ok": 0}
    with deps.engine.connect() as connection:
        pairs = connection.execute(
            text(
                "SELECT r.ticket_id, r.id, v.version_no, v.id FROM ticket_resolutions r "
                "JOIN ticket_resolution_versions v ON v.resolution_id = r.id AND v.is_current "
                "ORDER BY r.id"
            )
        ).all()
    for ticket_id, resolution_id, version_no, version_id in pairs:
        stats["resolutions"] += 1
        exact = deps.resolution_service.get_resolution_version(resolution_id, version_no)
        current = next(
            view
            for view in deps.resolution_service.get_ticket_resolutions(ticket_id).resolutions
            if view.resolution_id == resolution_id
        )
        if exact is not None and exact.version_id == version_id == current.version_id:
            stats["exact_found"] += 1
        if (
            current.provenance == "imported"
            and current.validation_status == "not_validated_by_technician"
            and exact is not None
            and exact.source_validation_status == "synthetic_unreviewed"
        ):
            stats["synthetic_traceable"] += 1
        if exact is not None and (
            exact.steps_text,
            exact.references_text,
            exact.created_by_user_id,
            exact.change_reason,
        ) == (None, None, None, None):
            stats["defaults_ok"] += 1
    deps.close()
    print(json.dumps(stats, indent=2))
    return 0 if len(set(stats.values())) == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
