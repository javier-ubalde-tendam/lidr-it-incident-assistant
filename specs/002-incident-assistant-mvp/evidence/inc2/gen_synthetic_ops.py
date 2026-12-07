"""Generador determinista del dataset operativo SINTÉTICO `synthetic-ops-v1` (T032, I2-D2).

Datos totalmente ficticios (sin datos reales, sin Mendeley, sin PII). Salida: lote canónico
`schema_version 1.0`, `source_system = synthetic-ops-v1`. Uso:
    python gen_synthetic_ops.py <salida.json> [n_tickets=2000] [seed=20261207]
Las resoluciones se marcan `source_validation_status = ops_llm_authored` (no `synthetic_unreviewed`):
solo deben cargarse en bases aisladas de demostración/exploración.
"""

import json
import random
import sys
from datetime import UTC, datetime, timedelta

FAMILIES = {
    "Stock": ("Inventory Apps", ["High", "Medium", "Medium", "Low"], dict(
        sym=["El stock visible en tienda no coincide con el del almacén central",
             "Los artículos devueltos no se reflejan en el inventario de la tienda {s}",
             "Aparecen unidades negativas en el inventario de la sección {z}",
             "La sincronización de inventario de {s} termina con retraso de varias horas",
             "Las reservas de recogida en tienda descuentan stock dos veces"],
        ctx=["El proceso nocturno de sincronización finalizó con un aviso pero sin error.",
             "Ocurre tras la carga masiva de movimientos del día anterior.",
             "El problema se concentra en artículos con devoluciones recientes.",
             "Comenzó después de la última actualización del servicio de inventario ({v})."],
        imp=["Afecta a la preparación de pedidos de recogida.", "Los vendedores no pueden confiar en la disponibilidad.",
             "Se generan roturas de stock falsas en la web."],
        cause=["Un lote de movimientos quedó retenido por un bloqueo en la tabla intermedia.",
               "El proceso no es idempotente y duplicó ajustes de inventario.",
               "Un desfase de zona horaria dejó movimientos fuera de la ventana de sincronización.",
               "La cola de eventos acumuló mensajes sin consumir."],
        act=["Consultar en el planificador el estado de la tarea de sincronización y localizar el lote retenido.",
             "Comprobar que el procesamiento sea idempotente por identificador de movimiento antes de reprocesar.",
             "Detener el servicio de sincronización y confirmar que no hay sesiones bloqueando la tabla intermedia.",
             "Relanzar únicamente el lote afectado y no el proceso completo.",
             "Ejecutar el informe de conciliación almacén-tienda y confirmar que no hay duplicados.",
             "Añadir una alerta cuando un lote permanezca en proceso más de una hora."])),
    "Pedidos": ("Order Management", ["High", "Highest", "Medium", "Blocker"], dict(
        sym=["Los pedidos web quedan en estado «pendiente» y no llegan al sistema de pedidos",
             "Pedidos duplicados tras el pago en la tienda online ({s})",
             "No se generan las etiquetas de envío de los pedidos del canal {c}",
             "Los cambios de dirección no se propagan al almacén",
             "Las cancelaciones de pedido no liberan el stock reservado"],
        ctx=["Se observa desde el despliegue de la versión {v} del orquestador de pedidos.",
             "La cola de pedidos muestra mensajes en reintento.",
             "Solo afecta a pedidos con más de cinco líneas.",
             "Coincide con picos de campaña."],
        imp=["Retrasa los envíos prometidos al cliente.", "Hay clientes contactando por el estado del pedido.",
             "Riesgo de cobros duplicados."],
        cause=["El conector de pedidos agotó su pool de conexiones.",
               "Un mensaje malformado bloqueó la cola de reintentos.",
               "El servicio de etiquetado devolvía timeouts intermitentes.",
               "Una regla de validación nueva rechazaba direcciones con caracteres especiales."],
        act=["Revisar la cola de reintentos e identificar el mensaje que bloquea el consumo.",
             "Mover el mensaje problemático a la cola de errores tras guardar su identificador.",
             "Reiniciar el consumidor del orquestador y verificar que la cola se vacía.",
             "Reprocesar los pedidos afectados de forma controlada, en lotes pequeños.",
             "Comprobar que no se han generado cobros duplicados cruzando con el registro de pagos.",
             "Ajustar el tamaño del pool de conexiones y documentar el cambio."])),
    "TPV": ("Store Systems", ["High", "Medium", "Medium", "Low", "High"], dict(
        sym=["El TPV de la caja {k} se bloquea al cobrar con tarjeta",
             "La impresora de tickets de la caja {k} imprime caracteres extraños",
             "El lector de código de barras de la caja {k} deja de responder",
             "Los TPV de {s} rechazan operaciones por fecha incorrecta",
             "El cajón portamonedas no abre al finalizar la venta"],
        ctx=["Ocurre desde primera hora del turno.", "Comenzó tras un corte breve de corriente.",
             "El resto de funciones del TPV son normales.", "Se reinició el equipo sin efecto."],
        imp=["La tienda opera con cajas reducidas.", "Se forman colas en horas punta.",
             "Los clientes deben pagar en otra caja."],
        cause=["El perfil de configuración quedó corrupto tras el corte de corriente.",
               "El driver del periférico perdió el registro tras la actualización.",
               "El reloj del equipo estaba desincronizado respecto al servidor.",
               "El puerto USB se quedó en suspensión por una política de energía."],
        act=["Apagar el periférico y restablecerlo siguiendo el procedimiento del fabricante.",
             "Cargar el perfil de configuración estándar de TPV de tienda.",
             "Reinstalar el driver del periférico con la versión certificada.",
             "Sincronizar la hora del equipo con el servidor corporativo.",
             "Realizar una venta de prueba y confirmar el funcionamiento.",
             "Recomendar protección con sistema de alimentación ininterrumpida."])),
    "Pagos": ("Payments Platform", ["Highest", "High", "Blocker", "Medium"], dict(
        sym=["Aumentan los rechazos de pago con código {e} en la pasarela",
             "Las devoluciones de pago tardan más de 48 horas en reflejarse",
             "La conciliación diaria de cobros muestra diferencias en el canal {c}",
             "Los pagos con tarjeta en {s} fallan de forma intermitente"],
        ctx=["Empezó tras el cambio de certificado con el proveedor de pagos.",
             "El proveedor no reporta incidencias.", "Afecta a un subconjunto de tarjetas.",
             "Coincide con el cierre de lote nocturno."],
        imp=["Pérdida de ventas en caja y web.", "El equipo de finanzas no puede cerrar el día.",
             "Reclamaciones de clientes por cobros pendientes."],
        cause=["El certificado intermedio no estaba instalado en uno de los nodos.",
               "El timeout del cliente de pagos era inferior a la latencia del proveedor.",
               "Un proceso de cierre de lote solapaba con la ventana de autorización.",
               "La tabla de reintentos de devoluciones acumuló registros bloqueados."],
        act=["Verificar la cadena de certificados en todos los nodos de la pasarela.",
             "Comparar los tiempos de respuesta del proveedor con el timeout configurado.",
             "Ajustar la ventana del cierre de lote para evitar solapes con autorizaciones.",
             "Liberar los registros bloqueados de la tabla de reintentos tras revisarlos.",
             "Lanzar de nuevo la conciliación del día y confirmar que las diferencias desaparecen.",
             "Documentar el procedimiento en el runbook de pagos."])),
    "Red y VPN": ("Infrastructure & Network", ["Highest", "High", "Medium", "Blocker"], dict(
        sym=["La tienda {s} pierde conectividad con el centro de datos de forma intermitente",
             "El túnel VPN de {s} cae cada pocos minutos",
             "Latencia elevada en las aplicaciones corporativas desde la tienda {s}",
             "El router principal de {s} se reinicia solo",
             "No resuelven los nombres internos desde la red de tienda"],
        ctx=["Se observa en horario comercial.", "El enlace de respaldo no toma el relevo.",
             "Empezó tras el cambio de operador.", "Los parámetros del túnel no se han modificado."],
        imp=["Las ventas se registran en modo degradado.", "Los TPV trabajan sin validar en línea.",
             "No se puede acceder al correo corporativo desde la tienda."],
        cause=["La negociación de claves del túnel expiraba antes de renovarse.",
               "El enlace principal sufría pérdidas de paquetes por un cable defectuoso.",
               "El servidor DNS secundario no estaba accesible desde la red de tienda.",
               "El firmware del router tenía un defecto conocido con la carga actual."],
        act=["Comprobar el estado del túnel y registrar los eventos de caída.",
             "Revisar las métricas de pérdida de paquetes del enlace principal.",
             "Verificar la resolución DNS contra los servidores primario y secundario.",
             "Abrir incidencia con el operador adjuntando las mediciones.",
             "Aplicar el firmware recomendado en ventana de mantenimiento.",
             "Confirmar el failover al enlace de respaldo con una prueba controlada."])),
    "Correo y colaboración": ("Workplace Services", ["Medium", "Low", "Medium", "High"], dict(
        sym=["Outlook se cierra al abrir adjuntos grandes", "Teams no detecta la cámara en el equipo {d}",
             "Los correos tardan horas en llegar a los buzones compartidos",
             "No se pueden programar reuniones con el calendario de {s}",
             "El almacenamiento del buzón se llena en pocos días"],
        ctx=["Ocurre tras actualizar la suite de ofimática ({v}).", "Solo afecta a un grupo de usuarios.",
             "Se probó en modo seguro con el mismo resultado.", "La cuenta funciona en el acceso web."],
        imp=["El usuario no puede trabajar con normalidad.", "Se pierden reuniones programadas.",
             "Bloquea la gestión de pedidos de proveedores."],
        cause=["Un complemento incompatible provocaba el cierre de la aplicación.",
               "El perfil de usuario estaba dañado.", "El controlador de la cámara no se cargaba tras la actualización.",
               "Una regla de transporte retenía mensajes con adjuntos grandes."],
        act=["Iniciar la aplicación en modo seguro y deshabilitar complementos uno a uno.",
             "Reparar la instalación de ofimática desde el panel de control.",
             "Recrear el perfil de usuario preservando los datos locales.",
             "Actualizar el controlador del dispositivo a la versión certificada.",
             "Revisar las reglas de transporte de correo y ajustar el límite de adjuntos.",
             "Confirmar con el usuario que el problema no se repite."])),
    "Identidad y accesos": ("Identity & Access", ["Medium", "High", "Low", "Medium"], dict(
        sym=["Cuenta bloqueada de forma repetida para el usuario del turno {z}",
             "No se puede restablecer la contraseña desde el portal de autoservicio",
             "El acceso a la carpeta compartida de {z} devuelve acceso denegado",
             "Alta de nuevo empleado sin acceso a las aplicaciones de tienda",
             "El segundo factor no llega por mensaje al móvil"],
        ctx=["El usuario pertenece al grupo correcto.", "Ocurre desde el lunes.",
             "La cuenta no aparece como deshabilitada.", "Otros compañeros del turno funcionan bien."],
        imp=["El empleado no puede iniciar sesión.", "Se retrasa la incorporación del nuevo personal.",
             "Hay que atender las ventas con una cuenta compartida."],
        cause=["Un dispositivo móvil con credenciales antiguas generaba intentos fallidos.",
               "La replicación del directorio estaba retrasada entre controladores.",
               "El grupo de seguridad no se había aplicado a la unidad organizativa.",
               "El proveedor de mensajería SMS rechazaba el prefijo del número."],
        act=["Revisar en el registro de seguridad el origen de los intentos fallidos.",
             "Forzar la replicación del directorio y comprobar el estado de los controladores.",
             "Verificar la pertenencia a grupos y su aplicación en la unidad organizativa.",
             "Desbloquear la cuenta y restablecer las credenciales de forma segura.",
             "Registrar de nuevo el segundo factor con un método alternativo.",
             "Comunicar al usuario las medidas para evitar el bloqueo."])),
    "Despliegue": ("Integration Platform", ["High", "Medium", "High", "Highest"], dict(
        sym=["El despliegue de la versión {v} falla en el entorno de preproducción",
             "La pipeline de entrega queda bloqueada en la fase de pruebas de {c}",
             "Tras el despliegue, el servicio de {c} no arranca",
             "El rollback de la versión {v} no restaura la configuración anterior"],
        ctx=["El mismo artefacto funcionó la semana pasada.", "Falla solo en uno de los nodos.",
             "Los logs muestran errores de configuración.", "No hubo cambios de código relevantes."],
        imp=["Se retrasa la publicación prevista.", "El equipo de producto no puede validar la funcionalidad.",
             "Queda un entorno inestable."],
        cause=["Una variable de entorno nueva no estaba definida en el entorno destino.",
               "La migración de base de datos se ejecutó en orden incorrecto.",
               "El caché de dependencias de la pipeline estaba corrupto.",
               "El nodo tenía un volumen sin espacio libre."],
        act=["Comparar la configuración del entorno destino con la del entorno de referencia.",
             "Revisar el orden y el estado de las migraciones de base de datos.",
             "Invalidar el caché de dependencias y relanzar la pipeline.",
             "Liberar espacio en el volumen del nodo afectado y comprobar la monitorización.",
             "Ejecutar las pruebas de humo tras el despliegue y registrar el resultado.",
             "Actualizar la lista de comprobación previa al despliegue."])),
    "Integración": ("Integration Platform", ["Medium", "High", "Medium", "Low"], dict(
        sym=["La interfaz con el proveedor {c} rechaza los ficheros de pedidos",
             "Los mensajes de la cola de integración con {c} quedan sin procesar",
             "El intercambio nocturno de catálogo con {c} termina con errores",
             "Datos de precios desactualizados en el canal {c}"],
        ctx=["El formato del fichero no ha cambiado según el proveedor.",
             "Los errores comenzaron a las 02:00.", "El volumen del lote creció respecto al habitual.",
             "No hay alertas en la plataforma de mensajería."],
        imp=["Los precios publicados no son los vigentes.", "Se acumulan pedidos pendientes de enviar al proveedor.",
             "El equipo comercial detecta discrepancias."],
        cause=["Un campo obligatorio nuevo del esquema del proveedor no se informaba.",
               "El proceso de importación agotó el tiempo máximo de ejecución.",
               "Credenciales de integración caducadas en el servidor SFTP.",
               "La codificación de caracteres del fichero era distinta a la esperada."],
        act=["Validar el fichero contra el esquema vigente del proveedor.",
             "Revisar los tiempos de ejecución y dividir el lote en bloques menores.",
             "Comprobar la vigencia de las credenciales del canal de intercambio y renovarlas.",
             "Verificar la codificación de caracteres y normalizar a UTF-8.",
             "Reenviar el lote afectado y confirmar la recepción con el proveedor.",
             "Añadir monitorización de volumen y duración al proceso."])),
    "Logística y almacén": ("Warehouse Systems", ["High", "Medium", "Low", "High"], dict(
        sym=["Las pistolas de radiofrecuencia del almacén pierden la conexión en el pasillo {z}",
             "Las ubicaciones de picking no coinciden con el sistema de gestión de almacén",
             "Las olas de preparación no se liberan para el turno de {z}",
             "Etiquetas de palé con código incorrecto"],
        ctx=["Ocurre en una zona concreta del almacén.", "El problema se repite cada día a la misma hora.",
             "El sistema no muestra errores.", "Hubo una reubicación de estanterías reciente."],
        imp=["Se retrasa la salida de camiones.", "Los operarios deben preparar pedidos de forma manual.",
             "Aumentan los errores de picking."],
        cause=["Un punto de acceso inalámbrico estaba saturado en esa zona.",
               "Las ubicaciones no se actualizaron tras la reubicación de estanterías.",
               "La tarea de liberación de olas estaba suspendida por un trabajo de mantenimiento.",
               "La plantilla de etiqueta apuntaba a un campo equivocado."],
        act=["Comprobar la cobertura y la carga de los puntos de acceso de la zona.",
             "Revisar el maestro de ubicaciones frente al plano físico y corregir las diferencias.",
             "Reactivar la tarea de liberación de olas y verificar su ejecución.",
             "Corregir la plantilla de etiqueta y reimprimir las afectadas.",
             "Hacer una prueba completa de picking con un pedido de control.",
             "Informar al turno de las medidas aplicadas."])),
    "Equipos y endpoint": ("Workplace Services", ["Low", "Medium", "Medium", "High"], dict(
        sym=["El portátil {d} tarda más de diez minutos en arrancar",
             "Pantallas azules recurrentes en el equipo {d}",
             "La actualización de seguridad falla en los equipos del grupo {z}",
             "La impresora multifunción de planta {z} solo imprime en blanco y negro"],
        ctx=["El disco aparece al cien por cien de uso.", "Empezó tras instalar la última actualización.",
             "El usuario no ha instalado software nuevo.", "Otros equipos del mismo modelo funcionan bien."],
        imp=["El usuario pierde horas de trabajo.", "Hay que prestar un equipo de sustitución.",
             "Se acumulan equipos sin parchear."],
        cause=["Un servicio de indexación consumía el disco continuamente.",
               "El controlador de almacenamiento tenía una versión incompatible.",
               "El agente de actualización estaba corrupto.",
               "El perfil de impresión forzaba escala de grises."],
        act=["Revisar el consumo de disco y los procesos más activos.",
             "Actualizar el controlador de almacenamiento a la versión certificada.",
             "Reinstalar el agente de actualización y forzar un nuevo ciclo.",
             "Restablecer el perfil de impresión por defecto.",
             "Verificar el estado de salud del disco con la herramienta de diagnóstico.",
             "Confirmar con el usuario el resultado tras reiniciar."])),
    "Datos e informes": ("Data & Reporting", ["Medium", "Low", "Medium", "High"], dict(
        sym=["El informe de ventas diario no se genera para la región {z}",
             "Las cifras del cuadro de mando no coinciden con las del sistema de origen",
             "La carga nocturna del almacén de datos termina con retraso",
             "Los permisos del informe de márgenes no se aplican a los nuevos usuarios"],
        ctx=["Ocurre desde el cambio de trimestre.", "El proceso no devuelve error.",
             "Solo faltan datos de algunas tiendas.", "El volumen de datos creció un veinte por ciento."],
        imp=["Dirección no dispone de datos a primera hora.", "Se toman decisiones con cifras desactualizadas.",
             "El cierre semanal se retrasa."],
        cause=["Una carga previa terminó tarde y bloqueó la siguiente.",
               "Un filtro de fechas no contemplaba el nuevo trimestre.",
               "La tabla de hechos no se había particionado para el nuevo periodo.",
               "El rol de seguridad no incluía el nuevo grupo."],
        act=["Comprobar el estado de las cargas del almacén de datos y su duración.",
             "Revisar los filtros de fecha del informe y adaptarlos al nuevo periodo.",
             "Crear la partición correspondiente al nuevo periodo y reprocesar.",
             "Asignar el rol de seguridad al grupo correcto y validar con un usuario.",
             "Contrastar las cifras con el sistema de origen para una muestra de tiendas.",
             "Programar una alerta de retraso de la carga nocturna."])),
}
CHANNELS = ["web", "app móvil", "marketplace", "tienda física", "mayorista", "atención telefónica"]
PROVIDERS = ["Proveedor Norte", "Proveedor Sur", "Operador Logístico A", "Pasarela Global", "Marketplace Alfa"]
ZONES = ["A", "B", "C", "D", "textil", "calzado", "hogar", "mañana", "tarde", "noche", "norte", "sur"]
AUTHORS = ["Agente SD", "Técnico N1", "Técnico N2", "Coordinador"]
COMMENTS = ["Se confirma el síntoma con el usuario.", "Se solicita información adicional.",
            "Se descarta un problema local en el puesto.", "Se escala al equipo responsable.",
            "El usuario indica que el problema persiste.", "Se reproduce el fallo en otro equipo."]


def slots(rng: random.Random) -> dict[str, str]:
    return {"s": f"TDA-{rng.randint(1, 180):04d}", "k": str(rng.randint(1, 8)), "z": rng.choice(ZONES),
            "d": f"EQ-{rng.randint(1000, 9999)}", "v": f"{rng.randint(2, 9)}.{rng.randint(0, 9)}.{rng.randint(0, 20)}",
            "e": str(rng.choice([51, 54, 91, 96, 5, 14])), "c": rng.choice(CHANNELS + PROVIDERS)}


def build(n: int, seed: int) -> dict[str, object]:
    rng = random.Random(seed)
    names = list(FAMILIES)
    base = datetime(2024, 1, 8, 8, 0, tzinfo=UTC)
    tickets = []
    for i in range(1, n + 1):
        family = names[(i - 1) % len(names)]
        team, priorities, f = FAMILIES[family]
        sl = slots(rng)
        short = rng.choice(f["sym"]).format(**sl)
        desc = " ".join([short + ".", rng.choice(f["ctx"]).format(**sl), rng.choice(f["imp"])])
        opened = base + timedelta(minutes=rng.randint(0, 60 * 24 * 700))
        roll = rng.random()
        kind = "closed_res" if roll < 0.60 else "closed_nores" if roll < 0.70 else "open"
        ticket: dict[str, object] = {
            "external_id": f"SYN-{i:05d}", "short_description": short, "description": desc,
            "opened_at": opened.isoformat().replace("+00:00", "Z"), "history": [], "resolutions": [],
        }
        for j in range(rng.randint(0, 3)):
            ticket["history"].append({  # type: ignore[union-attr]
                "external_id": f"SYN-J-{i:05d}-{j + 1}",
                "entry_at": (opened + timedelta(hours=j + 1)).isoformat().replace("+00:00", "Z"),
                "author": rng.choice(AUTHORS), "entry_type": "comment", "content": rng.choice(COMMENTS)})
        if kind == "open":
            ticket["status"] = rng.choice(["New", "New", "In Progress", "On Hold"])
        else:
            resolved = opened + timedelta(hours=rng.randint(4, 120))
            ticket.update(status="Closed", category=family, priority=rng.choice(priorities), assignment_group=team,
                          resolved_at=resolved.isoformat().replace("+00:00", "Z"),
                          closed_at=(resolved + timedelta(hours=20)).isoformat().replace("+00:00", "Z"))
            if kind == "closed_res":
                steps = sorted(rng.sample(range(len(f["act"])), rng.randint(4, 6)))
                ticket["resolutions"] = [{
                    "external_id": f"syn-res-{i:05d}",
                    "solution": "\n".join(f"{k + 1}) {f['act'][s]}" for k, s in enumerate(steps)),
                    "diagnosis": rng.choice(f["cause"]),
                    # Sin aviso en el texto visible para el modelo (el modelo lo trataba como evidencia no utilizable e
                    # impedía explorar recomendaciones). El carácter ficticio consta en `source_system`, en el
                    # prefijo SYN-/syn-res- y en este generador; nunca es `technician_confirmed`.
                    "notes": None,
                    "resolved_at": ticket["resolved_at"], "resolved_by": None,
                    "source_validation_status": "ops_llm_authored"}]
        tickets.append(ticket)
    return {"schema_version": "1.0", "source_system": "synthetic-ops-v1", "tickets": tickets}


if __name__ == "__main__":
    out = sys.argv[1]
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 20261207
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(build(count, seed), handle, ensure_ascii=False, indent=1)
