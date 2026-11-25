# Hoja de ruta de refactorización

## Objetivo y límites

Reducir acoplamiento, duplicación y responsabilidades fuera de lugar, preservando
contratos HTTP/HTML, reglas de negocio, orden de operaciones y límites transaccionales.
No cambiar esquema, migraciones aplicadas ni comportamiento funcional como parte de
una refactorización estructural.

## Fase 1 — Diagnóstico

**Estado: completada.**

- Revisados imports, re-exports, consultas SQLAlchemy, capas y endpoints.
- Revisados ciclos de vida de sesiones, tareas en segundo plano, secretos,
  excepciones, código inalcanzable y cobertura de pruebas.
- Identificados desacoples entre routers y servicios, responsabilidades mezcladas
  en mailing/identidad y errores de notificación ocultos.
- Confirmado que `app.models` re-exporta enums usados por callers y que
  `app.services` funciona como fachada intencional; no se eliminaron esos exports.

## Fase 2 — Refactorización por lotes

**Estado: completada.** Cambios aplicados en lotes acotados, sin migraciones ni
cambios de nombres de tablas o columnas.

| Lote | Resultado |
|---|---|
| Limpieza y modelos | Quitados imports/código comentado sin uso confirmado; ordenadas referencias de modelos y tipos. |
| Consultas y parsing | Centralizadas consultas compartidas de carreras e inscripción; reutilizada normalización UTC. |
| FAQ y mensajería | Casos de uso y persistencia trasladados a servicios; routers conservan validación HTTP y respuestas. |
| Identidad y correo | Recuperación de contraseña separada de mailing; sesiones de tareas se abren y cierran en el worker; logs no exponen credenciales. |
| Actualización de actividades | Orquestación trasladada a `services.activity_updates`; créditos y reset de recordatorios delegados a sus dominios. |
| Notificaciones | Lecturas y cambios de estado movidos a `services.notifications`; fallos best-effort ahora registran contexto y hacen rollback local. |
| Asistencia y encuestas | Consultas de formularios, ventanas y actividades docentes movidas fuera del router; reglas de acceso permanecen en servicios. |
| Carreras y usuarios | Lookup de tipos de carrera movido a servicio; lookup por clave primaria usa `Session.get`. |
| Errores y sesiones | Scheduler y fallos de integridad tienen logging explícito; sesiones manuales conservan cierre con `finally`. |

### Criterios de salida verificados

- Los routers ya no contienen llamadas `db.query()`; las consultas de dominio
  permanecen en sus servicios y las realmente compartidas en `consultas_comunes`.
- Los catches best-effort de notificaciones no quedan silenciosos y no revierten
  commits previos del caso de uso.
- No se comparten sesiones SQLAlchemy entre request y worker.
- Configuración de secretos sigue externalizada; `SECRET_KEY` débil usa clave
  aleatoria efímera y emite advertencia.
- No se encontraron errores Pylance de severidad alta ni nombres indefinidos.
- Sin cambios en contratos HTTP/HTML ni esquema de base de datos.

## Validación de Fase 2 (línea base)

Comando: `.venv\Scripts\python.exe -m pytest -q`

Resultado al cierre de Fase 2: **211 passed, 9 failed, 8 warnings**. Los nueve
fallos se trataron como discrepancias de tests/contratos para la Fase 3; no se
consideran el estado actual.

- `testparse_duracion_rejects_invalid_format`
- `test_finalized_activity_panel_shows_inscriptions_attendance_and_duplicate_action`
- `test_activity_without_career_cannot_be_published`
- `test_missing_activity_endpoints_redirect_with_not_found`
- `test_inscription_confirmation_shows_cancellation_policy_below_banner` (texto actual preservado por decisión del usuario)
- `test_student_contact_is_delivered_to_each_coordinator_and_displayed`
- `test_coordinator_can_filter_unread_unanswered_messages_and_sort_dates`
- `test_clasificar_cambio_fecha_aplica_limites_inclusivos`
- `test_resolver_carreras_ignora_valores_no_numericos`

## Fase 3 — Alineación de tests y contratos

**Estado: completada.**

- `parse_duracion` conserva `H:MM` como formato válido; el test usa `2:1` como
  formato inválido.
- La validación de fechas compara días calendario de Argentina; se cubre también
  el caso de fecha pasada a las 23:00, que antes podía pasar por conversión UTC.
- Se preservó el texto vigente del aviso de inscripción y se alineó su test.
- `clasificar_cambio_fecha` normaliza ambas fechas a UTC; pasan límites inclusivos.
- La creación sin carreras se rechaza; el formulario identifica carreras como
  obligatorias. No se crea una actividad borrador sin asignación.
- Las rutas de actividades inexistentes responden 404: edición, publicación,
  asistencia, encuestas, inscripciones, analytics, exportaciones y rutas docentes.
  Se mantienen los flujos existentes para actividades no publicadas y accesos no
  autorizados.
- El panel conserva «Asistencia» como acceso al listado de actividades finalizadas.
- La bandeja de coordinación y sus pruebas usan `/notificaciones?tab=mensajes`.
- Los IDs de carrera no numéricos se rechazan con un mensaje de validación claro.

### Pruebas focalizadas por lote

| Lote | Módulos ejecutados | Resultado |
|---|---|---:|
| Limpieza y modelos | `test_database_crud`, `test_database_defaults`, `test_schema_constraints` | 16 passed |
| Consultas y dominio | `test_services_actividades`, `test_services_inscripcion`, `test_services_analytics` | 48 passed |
| FAQ y mensajería | `test_faq_contact`, `test_internal_messaging` | 11 passed |
| Identidad y correo | `test_auth_endpoints`, `test_services_identity`, `test_services_mailing`, `test_admin_user_creation_integration` | 25 passed |
| Actualización de actividades | `test_admin_actividades_endpoints`, `test_services_credits` | 34 passed |
| Notificaciones | `test_services_notifications`, `test_history_retention` | 10 passed |
| Asistencia y encuestas | `test_services_asistencia`, `test_survey_credit_gate`, `test_discovery_endpoints` | 44 passed |
| Carreras y usuarios | `test_services_carreras`, `test_admin_usuarios_endpoints` | 30 passed |
| Errores y sesiones | `test_database_connection`, `test_seed`, `test_templating` | 5 passed |

Suite completa: `.venv\Scripts\python.exe -m pytest -q` — **223 passed, 8
warnings**. `git diff --check` pasa. Los warnings restantes son `SAWarning` de
relaciones de actividades en fixtures de prueba.

## Seguimiento posterior

**Fuera de Fase 3:** retirar por completo el estado `borrador`. Requiere revisar
registros existentes y definir migración de datos antes de quitar el estado del
modelo y simplificar la UI; se conserva mientras tanto para no dejar registros
legados sin manejo. Revisar también los avisos Pylance de parámetros FastAPI
inyectados que algunos handlers conservan intencionalmente por auth o contrato.
