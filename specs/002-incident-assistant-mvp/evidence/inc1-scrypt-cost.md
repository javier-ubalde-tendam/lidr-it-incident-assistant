# Coste de un login con scrypt (T007 · riesgo R12)

**Fecha**: 2026-12-02 · **Parámetros**: `AUTH_SCRYPT_N=131072` (2¹⁷), `r=8`, `p=1`, sal de 16 bytes,
clave de 32 bytes, `maxmem` = 256 MiB (`256·N·r`, margen ×2 sobre los ≈ 128 MiB que necesita el
cálculo; con el límite por defecto de 32 MiB de OpenSSL el cálculo fallaría).

## Método

`evidence/inc1-b/scrypt-cost-measure.py` (ejecutado en el contenedor `test`, Python 3.14, WSL2,
12 CPU) crea una base de datos temporal migrada, da de alta un usuario ficticio **en un proceso
aparte** (así el pico de memoria base no incluye ningún `scrypt`) y, en el proceso principal, mide
12 logins correctos, 3 con contraseña incorrecta y 3 de usuario inexistente a través de
`AuthService.login` (consulta del usuario, verificación `scrypt` e inserción de la sesión). La memoria
es el pico de RSS del proceso (`VmHWM` de `/proc/self/status`).

```powershell
Get-Content .\specs\002-incident-assistant-mvp\evidence\inc1-b\scrypt-cost-measure.py |
    docker compose --profile test run --rm -T test python -
```

## Resultados

| Magnitud | Resultado |
|---|---|
| Pico de memoria base del proceso (sin ningún `scrypt`) | 114,5 MiB |
| Pico tras 12 logins | 242,6 MiB |
| **Memoria adicional por login (pico)** | **≈ 128 MiB** (coincide con el cálculo teórico `128·N·r`) |
| **Latencia de un login correcto** | mediana **323 ms** (mín. 302, máx. 420, media 338) |
| Login con contraseña incorrecta (mediana) | 325 ms |
| Login de usuario inexistente (*hash* ficticio, mediana) | 338 ms |
| Alta de usuario con la CLI (proceso nuevo incluido) | ≈ 1,4 s |

Las tres rutas de login cuestan lo mismo dentro del ruido de la medición (≈ 0,3 s): el *hash*
ficticio iguala el coste de un usuario inexistente al de uno existente y no se observa una diferencia
de tiempo que permita enumerar usuarios. Cada login valida el *hash* **sin conexión ni transacción de
base de datos abiertas**, de modo que el coste de CPU y memoria no retiene el pool de conexiones.

## Valoración del riesgo R12

- Un login aislado es aceptable para la demostración (≈ 0,3 s y ≈ 128 MiB transitorios).
- La memoria crece de forma lineal con los logins **simultáneos** (≈ 128 MiB cada uno): 10 logins
  concurrentes requerirían ≈ 1,3 GiB de pico. Con el volumen de demostración (pocos usuarios,
  sesiones de 8 h, `127.0.0.1`) no se considera un problema; el contenedor `api` no tiene límite de
  memoria en `docker-compose.yml`.
- Si hiciera falta, la mitigación es bajar `AUTH_SCRYPT_N` (no por debajo de 2¹⁷, mínimo aprobado y
  validado por `Settings`) o limitar la concurrencia de logins; no se aplica en este incremento. Los
  *hashes* existentes seguirían verificándose con sus propios parámetros.
- Los tests automáticos siembran usuarios con N=2¹² (verificación con los parámetros del propio
  *hash*) y solo ejecutan el coste aprobado en `test_hashing.py` y `test_manage_users.py`.
