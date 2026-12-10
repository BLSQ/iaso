# Prontitud: ¿se envían los formularios a tiempo?

La **prontitud** indica cuántos de los envíos esperados de un formulario se recibieron **a tiempo**, **con retraso**, o siguen **faltantes**, a partir de un plazo que usted define en los ajustes del formulario.

Por ejemplo, para un informe mensual, puede decidir que el envío se espera 10 días después del final del mes. Un informe enviado el día 8 del mes siguiente llega a tiempo, uno enviado el día 15 llega con retraso, y la ausencia de informe es un envío faltante.

## Cómo funciona

Para un formulario y un período (por ejemplo, noviembre de 2026), IASO comprueba cada unidad organizativa que debe enviar el formulario:

| Estado | Significado |
|---|---|
| **A tiempo** | El primer envío se recibió como máximo el día del plazo (el día del plazo está incluido). |
| **Con retraso** | El primer envío se recibió después del plazo. |
| **Faltante** | No se recibió ningún envío para este período. |

El **plazo** es el último día del período más el **período de gracia** que defina en el formulario. Con un formulario mensual y un período de gracia de 10 días, el plazo para noviembre de 2026 es el 10 de diciembre de 2026.

Las unidades organizativas que deben enviar el formulario son las de los **tipos de unidades organizativas** (o los **grupos de unidades organizativas**) seleccionados en los ajustes del formulario.

## 1. Definir el plazo en el formulario

1. Vaya a **Menú > Formularios** y abra el formulario.
2. Compruebe que la **Periodicidad** esté definida (mes, trimestre…): la prontitud solo funciona con formularios que se envían una vez por período.
3. Rellene **Período de gracia de puntualidad (días)**: el número de días después del final del período durante los cuales los envíos todavía se consideran a tiempo. `0` significa que el plazo es el último día del período.
4. Guarde el formulario.

![Período de gracia en los ajustes del formulario](./promptness_attachments/promptness_form_settings.png)

Un formulario sin período de gracia no tiene prontitud: la página le pide que lo defina en los ajustes del formulario.

## 2. Abrir la página de prontitud

Hay dos formas:

- Desde el menú: **Formularios > Estadísticas > Prontitud**.
- Desde el formulario: haga clic en el enlace **Prontitud** al final de la página del formulario.

![Enlace Prontitud en la página del formulario](./promptness_attachments/promptness_form_link.png)

La página le pide que **defina 3 filtros**, porque la prontitud se calcula para un formulario, en un período, bajo una unidad organizativa padre. Haga clic en **Añadir filtros**, o en **Ver formularios** si prefiere empezar desde un formulario.

![Filtros de prontitud](./promptness_attachments/promptness_filters.png)

| Filtro | Qué elegir |
|---|---|
| **Formulario** (obligatorio) | El formulario que se va a analizar. Solo se listan los formularios con periodicidad. |
| **Período** (obligatorio) | El período que se va a analizar, por ejemplo un mes. Sigue la periodicidad del formulario. |
| **Unidad organizativa padre** (obligatorio) | La tabla lista sus hijos, por ejemplo las provincias de un país. |
| **Prontitud** | Los estados que se muestran: a tiempo, con retraso, faltantes. Quite un estado para ocultarlo de los totales y de la tabla. |
| **Tipos de unidades organizativas** | Déjelo vacío para listar los hijos directos de la unidad organizativa padre, o seleccione tipos para listar todas las unidades organizativas de esos tipos por debajo. |

Haga clic en **Aplicar**.

## 3. Leer los resultados

![Totales de prontitud](./promptness_attachments/promptness_results_top.png)

- **Plazo**: el plazo del período, con el período de gracia utilizado y un enlace a los **ajustes del formulario**. Mientras el plazo no haya terminado, la página indica **Período en curso · cifras provisionales**.
- **Totales** de la unidad organizativa padre:
    - **Envíos esperados**: el número de unidades organizativas que deben enviar.
    - **Completitud**: la proporción de envíos esperados recibidos, a tiempo o con retraso.
    - **A tiempo**, **Con retraso** y **Faltantes**: el número de envíos en cada estado y su proporción de los envíos esperados.

![Tabla de prontitud](./promptness_attachments/promptness_results_table.png)

La tabla lista las unidades organizativas bajo la unidad organizativa padre, con las mismas cifras para cada una: **Esperados**, **A tiempo**, **Con retraso**, **Faltantes** (con sus porcentajes), **Recibidos** y **Completitud**. La barra **Reparto** muestra los tres estados de un vistazo. Haga clic en la flecha al inicio de una fila para ver los hijos de una unidad organizativa, o en **Abrir envíos** para ver los envíos detrás de las cifras.

En el ejemplo anterior, se esperan 521 envíos en la República Democrática del Congo para noviembre de 2026: 312 se recibieron a tiempo (60 %), ninguno con retraso y 209 siguen faltantes (40 %).

## Conviene saber

- Un envío está **a tiempo o con retraso según la fecha en que lo recibe el servidor**, no la fecha en que se creó en el teléfono. Un envío creado a tiempo pero enviado después del plazo (por ejemplo, desde un teléfono sin conexión) está con retraso.
- Si una unidad organizativa envió varios formularios para el período, solo cuenta el **primero**.
- Solo se cuentan las unidades organizativas con el estado **Válido**.
- Se necesitan los mismos permisos que para las estadísticas de completitud.
- Para desarrolladores: vea la [API PromptnessStats](../../dev/reference/API/promptness_stats.md).
