# Contract — CLIs administrativas de 002

**Requisitos**: FR-001, FR-003, FR-036, FR-048 · MVP-15, KB-04, IMP-05 · Constitution III, V

Operaciones administrativas **no expuestas** por la API ni como herramientas de agente. Se ejecutan
en el contenedor `api`, igual que las CLIs de 001, y aceptan
`main(argv, deps: AppDependencies | None = None)` para inyección en tests.

## 1. `scripts/manage_users.py` — usuarios de demostración (FR-003)

```powershell
docker compose run --rm -it api python scripts/manage_users.py create --username ana.tecnica --display-name "Ana Técnica"
# solicita la contraseña de forma oculta (dos veces); alternativa no interactiva:
Get-Content .\secret.txt | docker compose run --rm -T api python scripts/manage_users.py create --username ana.tecnica --display-name "Ana Técnica" --password-stdin
docker compose run --rm api python scripts/manage_users.py list
docker compose run --rm -it api python scripts/manage_users.py set-password --username ana.tecnica
docker compose run --rm api python scripts/manage_users.py deactivate --username ana.tecnica
docker compose run --rm api python scripts/manage_users.py activate --username ana.tecnica
```

| Subcomando | Efecto | Salida |
|---|---|---|
| `create` | Alta activa; `username` `^[a-z0-9._-]{3,64}$`; contraseña ≥ 12 caracteres | `created user id=<n>` |
| `set-password` | Sustituye el *hash*; **revoca** todas las sesiones del usuario | `password updated` |
| `deactivate` | `is_active=false`, `deactivated_at=now()`; revoca sesiones | `deactivated` |
| `activate` | Reactiva | `activated` |
| `list` | `id`, `username`, `display_name`, `is_active`, `created_at` (nunca el *hash*) | tabla / `--format json` |

- La contraseña **nunca** se acepta como argumento (evita historial de comandos y `ps`).
- Códigos de salida: `0` éxito; `1` error de validación (usuario existente, formato, contraseña
  corta o no coincidente); `2` uso incorrecto; `3` BD no disponible.
- Logs sin contraseñas ni *hashes*.

## 2. `scripts/sync_index.py` — recuperación de indexaciones pendientes (FR-036)

```powershell
docker compose run --rm api python scripts/sync_index.py --pending [--limit N]
```

Reutiliza `EmbeddingService.sync_pending` de 001 (descubre unidades pendientes, fallidas o
inexistentes de tickets elegibles; 0 llamadas si no hay nada que indexar). Informa
`tickets_indexed`, `units_indexed`, `failures`, `pending_remaining`. Códigos: `0` sin pendientes
restantes; `3` quedan pendientes o hubo fallos del proveedor; `2` uso incorrecto. No crea
`ingestion_jobs` (no es una importación).
