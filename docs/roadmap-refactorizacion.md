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

## Validación final

Comando: `.venv\Scripts\python.exe -m pytest -q`

Resultado final: **211 passed, 9 failed, 8 warnings**. Ocho fallos ya existían en
baseline. El noveno valida texto anterior del aviso de inscripción; se conserva el
texto actual del worktree por decisión del usuario, aunque no coincide con esa
expectativa de prueba.

- `testparse_duracion_rejects_invalid_format`
- `test_finalized_activity_panel_shows_inscriptions_attendance_and_duplicate_action`
- `test_activity_without_career_cannot_be_published`
- `test_missing_activity_endpoints_redirect_with_not_found`
- `test_inscription_confirmation_shows_cancellation_policy_below_banner` (texto actual preservado por decisión del usuario)
- `test_student_contact_is_delivered_to_each_coordinator_and_displayed`
- `test_coordinator_can_filter_unread_unanswered_messages_and_sort_dates`
- `test_clasificar_cambio_fecha_aplica_limites_inclusivos`
- `test_resolver_carreras_ignora_valores_no_numericos`

Las pruebas focalizadas de los cambios nuevos pasan. Un comando de regresión más
amplio dio 57 passes y dos fallos conocidos: filtro/orden de mensajería y valores no
numéricos del dropdown de carreras. `git diff --check` también pasa. Quedan warnings
SQLAlchemy en fixtures de actividades de prueba.

## Seguimiento posterior

**Fuera de Fase 2:** acordar comportamiento esperado para los nueve tests fallidos y
resolverlos como cambios funcionales separados. Revisar luego los avisos Pylance de
parámetros FastAPI inyectados que el handler conserva intencionalmente por auth o
contrato.
