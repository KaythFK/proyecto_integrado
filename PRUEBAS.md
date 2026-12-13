# Informe de pruebas del SGR

Ejecutadas el 09-12-2026 sobre la versión de `main` (PR #108) en el servidor https://34-238-129-191.sslip.io (EC2, 2 vCPU, 1 GB RAM, gunicorn con 3 workers).

## 1. Pruebas funcionales automatizadas (`protocolo/`)

27 casos de prueba (CP-02 a CP-31) escritos con el framework de pruebas de Django. Cada caso crea sus propios datos en una base temporal.

```
python manage.py test protocolo
```

| Ejecución | Resultado |
|---|---|
| Antes de las correcciones | 25 de 27 correctos: fallaban CP-10 y CP-30 |
| Después de las correcciones | **27 de 27 correctos** |

Defectos encontrados y corregidos:

| Caso | Defecto | Corrección |
|---|---|---|
| CP-10 Evidencias | El caso creaba las actividades en un período vencido, y el sistema ya bloquea las evidencias en esos períodos (comportamiento correcto). | El caso ahora usa un período vigente. |
| CP-30 Panel del Profesional | El caso buscaba el selector de período antiguo (`<select>`), reemplazado por un menú con el estado de cada período. | El caso revisa el nuevo menú. |
| CP-30 Panel del Profesional | **Defecto del sistema:** con `?periodo=abc` el panel conservaba el período guardado en la sesión, pero con `?periodo=99999` volvía al vigente. | `periodo_elegido` (actividadApp/views.py) trata igual cualquier período inválido: vuelve al vigente. |

## 2. Pruebas de seguridad (OWASP Top 10:2025)

### 2.1 Controles externos (`pruebas_seguridad/revisar_seguridad.py`)

Se ejecutan desde fuera del servidor, sin credenciales reales, y solo leen.

```
python pruebas_seguridad/revisar_seguridad.py https://34-238-129-191.sslip.io
```

Resultado: **36 de 36 controles correctos**.

| OWASP | Controles |
|---|---|
| A01 Control de acceso | 11 pantallas protegidas redirigen al login sin sesión; los archivos subidos no se sirven sin sesión; la API responde 401 sin token y con token falso. |
| A02 Configuración incorrecta | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`; DEBUG desactivado; no expone `.env`, `.git`, `manage.py`, `requirements.txt` ni `phpMyAdmin/setup`; puertos 3306 y 8080 cerrados desde internet. |
| A04 Fallas criptográficas | HTTP redirige a HTTPS; HSTS de un año; cookie CSRF `Secure`; TLS 1.3 con certificado válido; rechaza TLS 1.0 y 1.1. |
| A05 Inyección | El login de la API resiste entradas de inyección SQL y XSS (responde 401, nunca 500); el login web no refleja scripts. |
| A07 Autenticación | Usuario inexistente rechazado; límite de 5 intentos por minuto en la emisión de tokens y de 30 solicitudes por minuto para anónimos (comprobado en la prueba de carga: HTTP 429). |

Además, `python manage.py check --deploy` en el servidor no reporta advertencias. Los controles internos (roles, contraseñas, archivos, bloqueo de registros) están cubiertos por CP-02 a CP-05, CP-11, CP-12 y CP-29.

### 2.2 Cadena de suministro de software: componentes con vulnerabilidades conocidas (A03)

```
pip-audit -r requirements.txt
```

| Ejecución | Resultado |
|---|---|
| Antes | Django 5.2.1 con 67 vulnerabilidades conocidas publicadas. |
| Después | Django actualizado a 5.2.20 (misma versión LTS): **sin vulnerabilidades conocidas**. Las 27 pruebas funcionales siguen correctas. |

### 2.3 Endurecimiento del servidor (ISO 27001, control de accesos y configuración segura)

| Hallazgo | Corrección |
|---|---|
| MariaDB escuchaba en todas las interfaces (bloqueado solo por el Security Group). | `bind-address=127.0.0.1`. |
| Apache (phpMyAdmin) escuchaba en todas las interfaces en el puerto 8080. | `Listen 127.0.0.1:8080`; solo se accede a través de nginx con HTTPS. |
| phpMyAdmin sin `config.inc.php`: avisos de `blowfish_secret` y carpeta temporal. | Configuración con clave aleatoria generada en el servidor, carpeta temporal propia, sin acceso de `root` ni usuarios sin contraseña. |
| Carpeta `phpMyAdmin/setup` publicada. | Eliminada (respaldo en `/home/ec2-user/respaldos_config`). |

## 3. Pruebas de infraestructura (`pruebas_infraestructura/revisar_servidor.sh`)

Se ejecuta en el servidor y solo lee.

```
bash pruebas_infraestructura/revisar_servidor.sh
```

Resultado: 27 de 29 verificaciones correctas en la primera ejecución; **29 de 29** después de las correcciones.

| Área | Verificaciones |
|---|---|
| Servicios | nginx, gunicorn, MariaDB, Apache y php-fpm activos y habilitados al arranque. |
| Base de datos | Conexión de Django a MariaDB 10.5.29; todas las migraciones aplicadas; todas las tablas InnoDB; MariaDB solo en localhost; `check --deploy` sin advertencias. |
| Conectividad y disponibilidad | Login, archivos estáticos y API responden 200 (entre 0,02 y 0,13 s desde el servidor); socket de gunicorn; redirección a HTTPS; certificado vigente (73 días). |
| Recursos | Disco al 38 %; 337 MB de memoria disponible. |
| Servicios externos y respaldos | Script de correo PHPMailer presente y sin errores; respaldos de la base de datos; carpeta de archivos subidos. |

Fallas encontradas:

| Falla | Estado |
|---|---|
| php-fpm no estaba habilitado al arranque: tras un reinicio, phpMyAdmin quedaba caído. | Corregido (`systemctl enable php-fpm`). |
| La renovación automática del certificado HTTPS (`certbot-renew.timer`) estaba deshabilitada: el certificado vencería sin renovarse. | Corregido (`systemctl enable --now certbot-renew.timer`); se ejecuta dos veces al día. |

## 4. Pruebas de carga y estrés (`pruebas_carga/locustfile.py`)

Herramienta: Locust 2.48. Cada usuario simulado espera entre 1 y 3 segundos entre acciones.

### 4.1 Escenario sin sesión (login, archivos estáticos y documentación de la API)

```
locust -f pruebas_carga/locustfile.py Visitante --host https://34-238-129-191.sslip.io --headless -u 200 -r 20 -t 60s --csv pruebas_carga/resultados/visitante_200
```

| Usuarios simultáneos | Solicitudes | Fallas | Mediana | p95 | Máximo | Solicitudes/s |
|---|---|---|---|---|---|---|
| 25 | 609 | 0 | 330 ms | 1.100 ms | 3.394 ms | 10,2 |
| 50 | 1.035 | 0 | 610 ms | 1.700 ms | 9.573 ms | 17,6 |
| 100 | 2.106 | 0 | 590 ms | 1.600 ms | 7.520 ms | 35,8 |
| 200 | 4.127 | 0 | 580 ms | 1.500 ms | 8.123 ms | 70,1 |

Comportamiento observado:
- Sin errores hasta 200 usuarios simultáneos; el rendimiento creció de forma lineal con la carga.
- Al terminar, el servidor tenía una carga promedio de 0,12 y 308 MB de memoria libre: no llegó a su límite.
- Los tiempos de respuesta los domina la red y el equipo que genera la carga: el CSS, que nginx sirve directamente, tarda lo mismo que el login. Desde el propio servidor las mismas páginas responden en 0,02 a 0,13 s.
- La documentación de la API respondió HTTP 429 a parte de las solicitudes: es el límite de 30 por minuto para anónimos, que funciona como protección (todas las solicitudes salían de la misma IP).

### 4.2 Escenario con sesión por rol

Recorre las pantallas principales de cada rol (6 Profesionales, 2 Delegados y 2 Coordinadores por cada 10 usuarios): panel, actividades y alertas del Profesional; panel y Tubo del equipo del Delegado; panel, tableros de metas e indicadores y actividades globales del Coordinador. Cada usuario simulado inicia sesión al comenzar. Requiere un usuario de prueba por rol, con las credenciales en variables de entorno:

```
$env:SGR_USUARIO_PROFESIONAL = "..."; $env:SGR_CLAVE_PROFESIONAL = "..."
$env:SGR_USUARIO_DELEGADO = "...";    $env:SGR_CLAVE_DELEGADO = "..."
$env:SGR_USUARIO_COORDINADOR = "..."; $env:SGR_CLAVE_COORDINADOR = "..."
locust -f pruebas_carga/locustfile.py Profesional Delegado Coordinador --host https://34-238-129-191.sslip.io --headless -u 50 -r 5 -t 2m --csv pruebas_carga/resultados/roles_50 --html pruebas_carga/resultados/roles_50.html
```

Resultado con 50 usuarios simultáneos durante 2 minutos (incorporados a razón de 5 por segundo): **1.635 solicitudes, 0 fallas**.

| Pantalla | Solicitudes | Mediana | p95 | Máximo |
|---|---|---|---|---|
| Login (envío de credenciales) | 50 | 16.000 ms | 24.000 ms | 27.200 ms |
| Profesional: panel | 523 | 360 ms | 690 ms | 23.805 ms |
| Profesional: mis actividades | 258 | 720 ms | 1.500 ms | 14.604 ms |
| Profesional: alertas | 140 | 400 ms | 740 ms | 14.080 ms |
| Delegado: panel | 187 | 370 ms | 730 ms | 9.015 ms |
| Delegado: Tubo de compromisos | 124 | 530 ms | 2.000 ms | 13.437 ms |
| Coordinador: panel | 101 | 330 ms | 570 ms | 5.297 ms |
| Coordinador: tablero de metas | 101 | 330 ms | 550 ms | 11.764 ms |
| Coordinador: tablero de indicadores | 47 | 400 ms | 3.300 ms | 4.456 ms |
| Coordinador: actividades globales | 54 | 740 ms | 3.700 ms | 14.493 ms |
| **Total** | **1.635** | **430 ms** | **5.300 ms** | **27.200 ms** |

Comportamiento observado:
- **Fase de ingreso (primeros 35 segundos):** los 50 usuarios inician sesión casi al mismo tiempo y el login llega a tardar entre 16 y 27 segundos. La causa es el cálculo seguro de la contraseña (PBKDF2, diseñado para ser lento contra ataques de fuerza bruta): con 2 vCPU y 3 workers de gunicorn, los inicios de sesión simultáneos hacen fila. Las pantallas que se piden en ese momento también esperan, y de ahí vienen los máximos altos.
- **Fase estable (desde el segundo 40):** el sistema atiende unas 17 solicitudes por segundo con una mediana de 450 ms, sin errores.
- Ninguna solicitud falló ni hubo errores del servidor (HTTP 500).

Recomendaciones:
- Para una jornada real (los funcionarios no inician sesión todos en el mismo segundo), la capacidad actual es suficiente.
- Si se espera un ingreso masivo simultáneo, subir la instancia a más vCPU y aumentar los workers de gunicorn (2 × vCPU + 1). Con 1 GB de RAM no conviene aumentar los workers sin aumentar también la memoria.
- La pantalla "mis actividades" del Profesional y "actividades globales" del Coordinador son las más lentas en régimen estable: son candidatas a optimizar consultas o paginación.

## 5. Ejecución final

Después de desplegar las correcciones en el servidor (PR #109):

| Prueba | Resultado |
|---|---|
| Funcionales (`protocolo/`) | 27 de 27 |
| Seguridad externa (OWASP) | 36 de 36 |
| Componentes vulnerables (`pip-audit`) | Sin vulnerabilidades conocidas (Django 5.2.20 en el servidor) |
| Infraestructura | 29 de 29 |
| Carga sin sesión | 0 fallas con 200 usuarios |
| Carga con sesión por rol | 0 fallas con 50 usuarios |
| Selenium en Chrome, escritorio (`pruebas_selenium/`) | 14 de 14 ([reporte](pruebas_selenium/resultados/reporte.md)) |
| Selenium en Chrome, vista móvil | 14 de 14 ([reporte](pruebas_selenium/resultados/movil/reporte.md)) |
| Selenium en Edge, escritorio | 14 de 14 ([reporte](pruebas_selenium/resultados/edge/reporte.md)) |
| Selenium en Edge, vista móvil | 14 de 14 ([reporte](pruebas_selenium/resultados/edge/movil/reporte.md)) |

Selenium se ejecuta por defecto en Chrome con una ventana de 1366 × 900. Las variables se pueden combinar:

```powershell
python manage.py test pruebas_selenium
$env:SELENIUM_NAVEGADOR = 'edge'; python manage.py test pruebas_selenium
$env:SELENIUM_MOVIL = '1'; python manage.py test pruebas_selenium
```

`SELENIUM_MOVIL=1` emula un celular de 390 × 844. Cada combinación guarda su reporte y sus capturas en una carpeta propia dentro de `pruebas_selenium/resultados/`. Con esto se verifica el RNF-013 (flujos críticos en Chrome y Edge, en escritorio y móvil).

## 6. Relación con ISO/IEC 27001:2022 e ISO/IEC 27002:2022

Los controles se citan con la numeración del Anexo A de ISO/IEC 27001:2022, que se detalla en ISO/IEC 27002:2022.

### 6.1 Correcciones derivadas de las pruebas

| N° | Hallazgo | Prueba que lo detectó | Corrección aplicada | Control ISO/IEC 27002:2022 | Estado |
|---|---|---|---|---|---|
| 1 | Django 5.2.1 con 67 vulnerabilidades conocidas publicadas | Auditoría de dependencias (`pip-audit`) | Actualización a Django 5.2.20; regresión con las 27 pruebas funcionales | 8.8 Gestión de vulnerabilidades técnicas · 8.32 Gestión de cambios | Corregido y desplegado |
| 2 | Un período inválido en el panel (`?periodo=abc`) conservaba el período de la sesión, mientras uno inexistente volvía al vigente | Prueba funcional CP-30 | `periodo_elegido` trata igual toda entrada inválida | 8.28 Codificación segura (validación de entradas) | Corregido y desplegado |
| 3 | MariaDB escuchaba en todas las interfaces de red | Revisión de infraestructura | `bind-address=127.0.0.1` | 8.20 Seguridad de redes · 8.9 Gestión de la configuración | Corregido |
| 4 | Apache (phpMyAdmin) escuchaba en todas las interfaces en el puerto 8080 | Revisión de infraestructura | `Listen 127.0.0.1:8080`; acceso solo a través de nginx con HTTPS | 8.20 Seguridad de redes · 8.21 Seguridad de los servicios de red | Corregido |
| 5 | phpMyAdmin sin configuración propia: permitía `root` y usuarios sin contraseña, sin clave de cifrado de cookies; carpeta `setup` publicada | Revisión de infraestructura y prueba de seguridad A02 | `config.inc.php` con clave aleatoria, `AllowRoot=false`, `AllowNoPassword=false`, carpeta temporal propia; `setup` eliminada | 8.2 Derechos de acceso privilegiado · 8.5 Autenticación segura · 8.9 Gestión de la configuración | Corregido |
| 6 | php-fpm no arrancaba con el sistema: tras un reinicio, phpMyAdmin quedaba fuera de servicio | Prueba de infraestructura | Servicio habilitado al arranque | 5.30 Preparación de las TIC para la continuidad del negocio | Corregido |
| 7 | Renovación automática del certificado HTTPS deshabilitada: el certificado vencería y el sitio perdería el cifrado | Prueba de infraestructura | `certbot-renew.timer` habilitado (dos ejecuciones diarias) | 8.24 Uso de criptografía | Corregido |
| 8 | El inicio de sesión tarda entre 16 y 27 s cuando 50 usuarios entran a la vez | Prueba de carga y estrés | Documentado: aumentar vCPU y workers de gunicorn antes de un ingreso masivo | 8.6 Gestión de la capacidad | Recomendación |
| 9 | En pantallas de menos de 768 px el menú lateral ocupaba toda la primera pantalla y el contenido aparecía recién al desplazarse | Selenium en vista móvil | El menú queda contraído detrás de un botón (`templates/base.html`, `static/css/estilos.css`) | No aplica (usabilidad) | Corregido y desplegado |

### 6.2 Controles verificados sin defectos

| Control ISO/IEC 27002:2022 | Implementación en el SGR | Prueba que lo verifica |
|---|---|---|
| 5.15 Control de acceso · 8.3 Restricción del acceso a la información | Cada pantalla exige un rol; si otro rol intenta entrar, se cierra su sesión. Cada Delegado ve solo su delegación | SEL-03, CP-05, CP-20, 11 controles A01 de seguridad externa |
| 5.17 Información de autenticación | Contraseña temporal enviada por correo y cambio obligatorio en el primer ingreso; validadores de contraseña de Django | CP-02, CP-03, CP-04, CP-29 |
| 8.5 Autenticación segura | Contraseñas con PBKDF2; mensaje genérico ante credenciales inválidas; tokens JWT con renovación; límite de 5 intentos por minuto en la API | SEL-01, SEL-02, A07, prueba de carga (HTTP 429) |
| 8.24 Uso de criptografía | HTTPS con TLS 1.3, rechazo de TLS 1.0/1.1, HSTS de un año y cookies `Secure` | Controles A04 de seguridad externa |
| 8.28 Codificación segura | Validación del tipo real, contenido y tamaño (10 MB) de los archivos; ORM de Django contra inyección SQL; escape de plantillas contra XSS; protección CSRF | SEL-08, CP-10, CP-11, controles A05 |
| 8.3 Restricción del acceso a la información | Los archivos subidos solo se entregan con sesión y permiso sobre la actividad | CP-11, control A01 de archivos |
| 5.33 Protección de registros | Actividades y evidencias aprobadas no se pueden modificar; no se registran actividades ni evidencias en períodos vencidos o cerrados | SEL-06, CP-12, CP-10 |
| 8.15 Registro de eventos | Auditoría de creaciones, modificaciones, cambios de estado y de avance, con usuario, fecha y datos anteriores | CP-19, CP-24 |
| 8.9 Gestión de la configuración | DEBUG desactivado; `SECRET_KEY` y credenciales en `.env`, fuera del repositorio; `.env` y `.git` no se publican; `check --deploy` sin advertencias | Controles A02, prueba de infraestructura |
| 8.13 Respaldo de la información | Respaldos de la base de datos en el servidor y procedimiento de recuperación en el README | Prueba de infraestructura |
| 8.31 Separación de los entornos de desarrollo, prueba y producción | Las pruebas funcionales y Selenium usan una base de datos temporal que se crea y destruye en cada ejecución | `protocolo/`, `pruebas_selenium/` |
| 8.29 Pruebas de seguridad en desarrollo y aceptación | Plan de pruebas con regresión tras cada corrección | Este informe |

## 7. Pendientes

- Programar respaldos automáticos de la base de datos (hoy se generan manualmente).
- Restringir phpMyAdmin por dirección IP antes de la entrega al cliente.
- Evaluar el aumento de capacidad del servidor ante ingresos masivos (hallazgo 8).
