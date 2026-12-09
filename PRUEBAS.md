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

## 2. Pruebas de seguridad (OWASP Top 10)

### 2.1 Controles externos (`pruebas_seguridad/revisar_seguridad.py`)

Se ejecutan desde fuera del servidor, sin credenciales reales, y solo leen.

```
python pruebas_seguridad/revisar_seguridad.py https://34-238-129-191.sslip.io
```

Resultado: **36 de 36 controles correctos**.

| OWASP | Controles |
|---|---|
| A01 Control de acceso | 11 pantallas protegidas redirigen al login sin sesión; los archivos subidos no se sirven sin sesión; la API responde 401 sin token y con token falso. |
| A02 Fallas criptográficas | HTTP redirige a HTTPS; HSTS de un año; cookie CSRF `Secure`; TLS 1.3 con certificado válido; rechaza TLS 1.0 y 1.1. |
| A03 Inyección | El login de la API resiste entradas de inyección SQL y XSS (responde 401, nunca 500); el login web no refleja scripts. |
| A05 Configuración | `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`; DEBUG desactivado; no expone `.env`, `.git`, `manage.py`, `requirements.txt` ni `phpMyAdmin/setup`; puertos 3306 y 8080 cerrados desde internet. |
| A07 Autenticación | Usuario inexistente rechazado; límite de 5 intentos por minuto en la emisión de tokens y de 30 solicitudes por minuto para anónimos (comprobado en la prueba de carga: HTTP 429). |

Además, `python manage.py check --deploy` en el servidor no reporta advertencias. Los controles internos (roles, contraseñas, archivos, bloqueo de registros) están cubiertos por CP-02 a CP-05, CP-11, CP-12 y CP-29.

### 2.2 Componentes con vulnerabilidades conocidas (A06)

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

## 6. Pendientes

- Pruebas funcionales de interfaz con Selenium.
