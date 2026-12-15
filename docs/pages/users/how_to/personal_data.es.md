# Datos personales (PII): ocultar las respuestas sensibles a algunos usuarios

Algunos formularios recogen **datos personales**, por ejemplo el nombre o el número de teléfono de un paciente. IASO puede ocultar estas respuestas a los usuarios que no las necesitan, y dejarles trabajar con las demás respuestas de los mismos envíos.

El principio es sencillo: en el formulario, usted lista las preguntas que **no contienen** datos personales. Todas las demás preguntas se tratan como datos personales y se ocultan a los usuarios que no tienen el permiso específico.

## Cómo funciona

| Quién | Qué ve en los envíos del formulario |
|---|---|
| Usuarios con el permiso **Ver datos personales (PII) de los envíos** | Todas las preguntas. |
| Los demás usuarios | Solo las preguntas listadas como **sin datos personales** en el formulario. |

Un formulario sin ajuste de datos personales no tiene restricciones: todo el mundo ve todas sus preguntas. Los formularios existentes no se ven afectados hasta que los configure.

## 1. Indicar que el formulario contiene datos personales

1. Vaya a **Menú > Formularios** y abra el formulario.
2. Marque **Este formulario contiene datos personales (PII): ocultar las preguntas no listadas abajo a los usuarios sin el permiso PII**.
3. En **Preguntas sin datos personales (no PII)**, seleccione las preguntas que se pueden mostrar a todos (por ejemplo, el grupo de edad, la fecha o el diagnóstico).
4. Guarde el formulario.

![Ajustes de datos personales en el formulario](./personal_data_attachments/personal_data_form_settings.png)

!!! warning "Una pregunta no listada se oculta"
    Solo las preguntas que usted selecciona son visibles para los usuarios sin el permiso. Cualquier otra pregunta se trata como un dato personal, **incluidas las preguntas que se añadan en una versión posterior del formulario**. Después de subir una nueva versión, revise la lista.

Para dejar de restringir el formulario, desmarque la casilla y guarde: todos los usuarios vuelven a ver todas las preguntas.

## 2. Dar el permiso a los usuarios que lo necesitan

Los usuarios que deben ver los datos personales (por ejemplo, el gestor de datos o el supervisor clínico) necesitan el permiso **Ver datos personales (PII) de los envíos**.

1. Vaya a **Menú > Admin > Users** y abra el usuario.
2. En **Permissions**, marque **Ver datos personales (PII) de los envíos**.
3. Guarde.

![El permiso de datos personales en los permisos del usuario](./personal_data_attachments/personal_data_user_permission.png)

Sin este permiso, un usuario sigue pudiendo ver, filtrar y exportar las preguntas listadas como sin datos personales.

## 3. Qué ven los demás usuarios

En las páginas que muestran envíos o entidades, los usuarios sin el permiso ven un aviso **Some information is hidden** (el texto aún se muestra en inglés en la interfaz en español). Explica que las preguntas que contienen datos personales no se muestran y se excluyen de las exportaciones, y que pueden pedir el permiso a un administrador. Así se evita confundir una pregunta oculta con una pregunta sin responder.

La restricción se aplica en todos los lugares donde aparecen las respuestas:

- la lista de **Envíos** y el detalle de un envío, incluida la comparación de envíos, la página de validación y el historial de cambios;
- las páginas de **Entidades**, para las respuestas del formulario de referencia, y los duplicados;
- la revisión de las **solicitudes de cambio de unidades organizativas**;
- las exportaciones de envíos (CSV, Excel y [Parquet](./export_data_as_parquet.md)): las preguntas ocultas se excluyen, incluso cuando se piden explícitamente.

## Conviene saber

- Los **filtros, la búsqueda y la ordenación** sobre una pregunta oculta se rechazan. De lo contrario, un usuario podría descubrir el valor por ensayo y error.
- Las **fotos y otros archivos** solo se muestran cuando pertenecen a una pregunta que no es un dato personal. El enlace al archivo XML original de un envío se elimina, porque contiene todas las respuestas.
- La **información técnica** (el identificador del envío, la versión del formulario…) siempre se muestra.
- El **nombre del envío** (`meta/instanceName`) está oculto salvo que lo liste, porque a menudo se construye a partir de nombres.
- El servidor aplica la restricción, por lo que también se aplica cuando los datos se leen mediante la API.
